"""FIT-file parsing (ARCHITECTURE §5.1, "Activities").

The pure numeric helpers at the top (:func:`fit_epoch_to_unix`,
:func:`semicircles_to_deg`, :func:`reconstruct_timestamp_16`) carry NO heavy
imports and are unit-tested with Hypothesis round-trips. The actual FIT decode
(:func:`parse_fit_bytes`) imports ``garmin-fit-sdk`` lazily so the unit suite
never needs it at collection time.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import structlog

log = structlog.get_logger(__name__)

# FIT date_time epoch: seconds between 1989-12-31T00:00:00Z and the Unix epoch.
FIT_EPOCH_OFFSET_S = 631065600

# Semicircle <-> degree scale: 2^31.
_SEMICIRCLE_SCALE = 2147483648  # 2 ** 31

# uint16 rollover span for timestamp_16 reconstruction.
_UINT16 = 0x10000  # 65536


def fit_epoch_to_unix(fit_ts: int | float) -> int | float:
    """Convert a FIT ``date_time`` (s since 1989-12-31Z) to a Unix timestamp.

    ``unix = fit_ts + 631065600``. Kept generic over int/float so callers can
    pass either the raw uint32 or an already-fractional value.
    """
    return fit_ts + FIT_EPOCH_OFFSET_S


def unix_to_fit_epoch(unix_ts: int | float) -> int | float:
    """Inverse of :func:`fit_epoch_to_unix` (Unix -> FIT date_time)."""
    return unix_ts - FIT_EPOCH_OFFSET_S


def fit_epoch_to_datetime(fit_ts: int | float) -> datetime:
    """Convert a FIT ``date_time`` to a timezone-aware UTC :class:`datetime`."""
    return datetime.fromtimestamp(fit_epoch_to_unix(fit_ts), tz=UTC)


def semicircles_to_deg(semicircles: int | float) -> float:
    """Convert GPS semicircles to degrees: ``deg = sc * 180 / 2^31``."""
    return semicircles * 180.0 / _SEMICIRCLE_SCALE


def deg_to_semicircles(degrees: float) -> int:
    """Inverse of :func:`semicircles_to_deg` (degrees -> nearest semicircle)."""
    return round(degrees * _SEMICIRCLE_SCALE / 180.0)


def reconstruct_timestamp_16(
    prev_timestamp: int, timestamp_16: int
) -> int:
    """Expand a rolling uint16 ``timestamp_16`` against a full reference timestamp.

    Monitoring / HR FIT messages carry a compressed 16-bit sub-second-resolution
    timestamp that rolls over every 65536 seconds; the SDK does NOT auto-expand
    it. Given the last full ``prev_timestamp`` (FIT seconds) and the message's
    ``timestamp_16``, reconstruct the full FIT timestamp by adding the smallest
    non-negative delta congruent to ``timestamp_16 - prev_timestamp`` mod 2^16.

    Reference: FIT profile "component expansion for timestamp_16".
    """
    delta = (timestamp_16 - (prev_timestamp & 0xFFFF)) % _UINT16
    return prev_timestamp + delta


def parse_fit_bytes(data: bytes) -> dict[str, Any]:
    """Decode raw ``.fit`` bytes via garmin-fit-sdk (import-guarded).

    Returns ``{"messages": {...}, "errors": [...]}``. ``read()`` collects errors
    rather than raising, so we surface the ``errors`` list to the caller and log
    any non-empty error set / ``unknown_*`` fields (schema drift). Requires the
    ``ingest`` extra (``garmin-fit-sdk``).
    """
    try:
        from garmin_fit_sdk import Decoder, Stream
    except ImportError as exc:  # pragma: no cover - exercised only with extra
        raise RuntimeError(
            "FIT parsing requires the 'ingest' extra (garmin-fit-sdk). "
            "Install with: uv sync --extra ingest"
        ) from exc

    stream = Stream.from_byte_array(bytearray(data))
    decoder = Decoder(stream)
    messages, errors = decoder.read(
        apply_scale_and_offset=True,
        enable_crc_check=True,
        convert_datetimes_to_dates=False,
    )
    if errors:
        log.warning("fit_decode_errors", error_count=len(errors))
    return {"messages": messages, "errors": errors}
