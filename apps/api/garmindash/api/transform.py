"""Pure adapters: repository outputs -> BUILD_CONTRACT API JSON shapes.

The repository returns raw rows/tuples; these functions reshape them into the
exact JSON the frontend expects, enriching with coverage-matrix metadata
(display, unit). They are PURE and unit-tested, so the only untested-in-this-env
part of the DB-backed path is the repository SQL itself — which is covered by the
docker-gated integration suite.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from garmindash.coverage.matrix import MATRIX

# Reverse index: code -> definition. First definition for a code wins (labs and
# vitals codes are unique; local scores are distinct strings).
_BY_CODE: dict[str, Any] = {}
for _d in MATRIX.values():
    _BY_CODE.setdefault(_d.code, _d)


def display_for(code: str | None) -> str | None:
    if code is None:
        return None
    d = _BY_CODE.get(code)
    return d.display if d else code


def unit_for(code: str | None) -> str | None:
    if code is None:
        return None
    d = _BY_CODE.get(code)
    if not d:
        return None
    return d.ucum_display or d.ucum_code


def _epoch_ms(t: datetime | date) -> int:
    if isinstance(t, datetime):
        dt = t if t.tzinfo else t.replace(tzinfo=UTC)
        return int(dt.timestamp() * 1000)
    return int(datetime(t.year, t.month, t.day, tzinfo=UTC).timestamp() * 1000)


def _iso(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return str(v)


def timeseries_points(rows: list[tuple[Any, float | None]], loinc: str) -> dict[str, Any]:
    """``[(time, value), ...]`` -> ``{loinc, unit, points: [[epoch_ms, value], ...]}``.

    Null values are dropped so the frontend plots a clean series.
    """
    points = [[_epoch_ms(t), v] for t, v in rows if v is not None]
    return {"loinc": loinc, "unit": unit_for(loinc), "points": points}


def labs_response(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Repository ``lab_results`` rows -> ``{results: [...]}`` per BUILD_CONTRACT."""
    results: list[dict[str, Any]] = []
    for r in rows:
        code = r.get("analyte_code")
        value = r.get("value_num")
        if value is None:
            value = r.get("value_text")
        results.append(
            {
                "analyte_code": code,
                "display": display_for(code),
                "value": value,
                "unit": r.get("unit"),
                "ref_low": r.get("reference_low"),
                "ref_high": r.get("reference_high"),
                "interpretation": r.get("interpretation_flag"),
                "collected_at": _iso(r.get("collected_at")),
                "verification_status": r.get("verification_status"),
                "confidence": r.get("gd_confidence"),
            }
        )
    return {"results": results}
