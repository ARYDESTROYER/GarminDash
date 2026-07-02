"""GDPR export ZIP importer (ARCHITECTURE §5.2).

The user manually requests a Garmin data export and drops the nested ZIP (root
folder ``DI_CONNECT``). This module:

* iterates ALL ``DI-Connect-*`` dirs (the folder set is account/device-dependent
  — never hard-coded),
* dispatches each JSON file on its **filename suffix** (``*_sleepData.json`` etc.),
* buckets each record by ``record.calendarDate`` (verbatim — never the filename
  epoch),
* logs any unknown suffix so schema drift surfaces loudly instead of dropping data.

The dispatch + per-file parse functions are pure (bytes/JSON in, NormalizedPoints
out) and unit-tested against fixtures; only :func:`import_zip` touches the
filesystem/ZIP, and it uses stdlib ``zipfile`` (no heavy deps).
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable, Iterable, Iterator
from typing import Any

import structlog

from garmindash.ingest.garmin import mappers
from garmindash.normalize.normalizer import NormalizedPoint

log = structlog.get_logger(__name__)

_SOURCE = "gdpr_export"

# Mapper for a list of per-day records sharing one shape.
_ListMapper = Callable[[list[dict[str, Any]]], list[NormalizedPoint]]


def _map_records(records: Iterable[dict[str, Any]], mapper: Any) -> list[NormalizedPoint]:
    """Apply a single-record mapper to each record, concatenating results."""
    out: list[NormalizedPoint] = []
    for rec in records:
        if isinstance(rec, dict):
            out.extend(mapper(rec, source=_SOURCE))
    return out


def parse_sleep_data(records: list[dict[str, Any]]) -> list[NormalizedPoint]:
    """``*_sleepData.json`` -> sleep NormalizedPoints (list of nightly records)."""
    return _map_records(records, mappers.map_sleep)


def parse_uds_aggregator(records: list[dict[str, Any]]) -> list[NormalizedPoint]:
    """``UDSFile_*.json`` daily rollups -> user-summary NormalizedPoints."""
    return _map_records(records, mappers.map_user_summary)


def parse_max_met(records: list[dict[str, Any]]) -> list[NormalizedPoint]:
    """``MetricsMaxMetData_*.json`` -> VO2max / fitness-age NormalizedPoints."""
    out: list[NormalizedPoint] = []
    for rec in records:
        if isinstance(rec, dict):
            out.extend(mappers.map_max_metrics(rec, source=_SOURCE))
    return out


def parse_biometrics(records: list[dict[str, Any]]) -> list[NormalizedPoint]:
    """``*_userBioMetrics.json`` -> body-composition NormalizedPoints."""
    return _map_records(records, mappers.map_body_composition)


def parse_hydration(records: list[dict[str, Any]]) -> list[NormalizedPoint]:
    """``*_hydration*.json`` (DI-Connect-Wellness) -> hydration NormalizedPoints."""
    return _map_records(records, mappers.map_hydration)


# Filename-suffix -> (list-of-records) parser. Suffix match is case-insensitive
# on the trailing token so account/device variance in casing is tolerated.
SUFFIX_DISPATCH: dict[str, _ListMapper] = {
    "_sleepdata.json": parse_sleep_data,
    "_userbiometrics.json": parse_biometrics,
    "_hydration.json": parse_hydration,
    "_hydrationlogfile.json": parse_hydration,
}

# Filename-PREFIX dispatch for the Aggregator/Metrics files that are named by a
# leading token rather than a trailing "_type.json" suffix.
PREFIX_DISPATCH: dict[str, _ListMapper] = {
    "udsfile_": parse_uds_aggregator,
    "metricsmaxmetdata_": parse_max_met,
}


def dispatch_for(filename: str) -> _ListMapper | None:
    """Resolve a GDPR JSON filename to its record-list parser, or ``None``.

    Matches the longest known suffix first, then a known prefix. Logs and returns
    ``None`` for an unrecognized filename so the caller can record schema drift.
    """
    base = filename.rsplit("/", 1)[-1].lower()
    for suffix, parser in SUFFIX_DISPATCH.items():
        if base.endswith(suffix):
            return parser
    for prefix, parser in PREFIX_DISPATCH.items():
        if base.startswith(prefix):
            return parser
    return None


def _coerce_record_list(payload: Any) -> list[dict[str, Any]]:
    """Normalize a decoded GDPR JSON body into a flat list of record dicts.

    GDPR files are variously a top-level list, or a dict wrapping the list under
    a single key (e.g. ``{"userMetricsWellness": [...]}``). We unwrap a single
    list-valued key; a bare dict is treated as one record.
    """
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict):
        list_values = [v for v in payload.values() if isinstance(v, list)]
        if len(list_values) == 1:
            return [r for r in list_values[0] if isinstance(r, dict)]
        return [payload]
    return []


def parse_json_file(filename: str, data: bytes) -> list[NormalizedPoint]:
    """Dispatch one GDPR JSON file to its parser and return NormalizedPoints.

    Unknown suffix -> logged and skipped (empty list). Malformed JSON -> logged
    and skipped rather than aborting the whole import.
    """
    parser = dispatch_for(filename)
    if parser is None:
        log.info("gdpr_unknown_suffix", filename=filename)
        return []
    try:
        payload = json.loads(data)
    except (ValueError, UnicodeDecodeError) as exc:
        log.warning("gdpr_bad_json", filename=filename, error=str(exc))
        return []
    records = _coerce_record_list(payload)
    return parser(records)


def _iter_json_members(zf: zipfile.ZipFile) -> Iterator[tuple[str, bytes]]:
    """Yield ``(name, bytes)`` for every ``.json`` under a ``DI-Connect-*`` dir.

    Recurses one level into nested ZIPs (GDPR delivers ZIPs inside a ZIP). The
    ``DI-Connect-*`` filter is a substring test on the full path so we never
    hard-code the folder list.
    """
    for info in zf.infolist():
        if info.is_dir():
            continue
        name = info.filename
        lower = name.lower()
        if lower.endswith(".zip"):
            with zf.open(info) as inner:
                inner_bytes = inner.read()
            try:
                with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner_zf:
                    yield from _iter_json_members(inner_zf)
            except zipfile.BadZipFile:
                log.warning("gdpr_bad_inner_zip", filename=name)
            continue
        if "di-connect-" in lower and lower.endswith(".json"):
            with zf.open(info) as fh:
                yield name, fh.read()


def import_zip(data: bytes) -> list[NormalizedPoint]:
    """Import a GDPR export ZIP (bytes) -> all NormalizedPoints.

    Iterates every ``DI-Connect-*`` JSON (recursing into nested ZIPs), dispatches
    on filename suffix/prefix, and concatenates the mapped points. Raw ``.fit``
    files under ``DI-Connect-Fitness-Uploaded-Files/`` are out of scope here
    (handled by :mod:`.fit_parser`).
    """
    out: list[NormalizedPoint] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name, blob in _iter_json_members(zf):
            out.extend(parse_json_file(name, blob))
    log.info("gdpr_import_done", point_count=len(out))
    return out
