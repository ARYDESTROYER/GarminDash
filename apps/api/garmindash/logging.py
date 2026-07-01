"""structlog logging pipeline.

One unified processor chain: JSON in prod, colorized console in dev (env-gated).
A redaction processor strips FHIR ``Observation.value`` / PHI keys before render
so values never leak into logs. See docs/ARCHITECTURE.md §3.3 and design/infra.md.
"""

from __future__ import annotations

import logging
from typing import Any

import structlog

from garmindash.config import get_settings

# Keys whose values may carry PHI and must never be logged verbatim.
_REDACT_KEYS = frozenset(
    {
        "value",
        "value_num",
        "value_text",
        "valueQuantity",
        "prompt",
        "completion",
        "messages",
        "password",
        "session_secret",
        "api_key",
    }
)
_REDACTED = "«redacted»"


def _redact_phi(
    _logger: Any, _method: str, event_dict: structlog.types.EventDict
) -> structlog.types.EventDict:
    """Redact known PHI/secret-bearing keys in-place before rendering."""
    for key in list(event_dict.keys()):
        if key in _REDACT_KEYS:
            event_dict[key] = _REDACTED
    return event_dict


def configure_logging(*, force: bool = False) -> None:
    """Configure structlog + stdlib logging once, honoring env (dev vs prod).

    Idempotent unless ``force`` is set.
    """
    if structlog.is_configured() and not force:
        return

    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        _redact_phi,
    ]

    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer()
        if settings.is_prod
        else structlog.dev.ConsoleRenderer(colors=True)
    )

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    logging.basicConfig(format="%(message)s", level=level, force=True)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger (configures logging on first use)."""
    configure_logging()
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
