"""JSON logs, one object per line on stdout."""

import logging
import re
import sys
from typing import Any

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

SENSITIVE = re.compile(r"password|token|secret|key|auth|cookie|address", re.IGNORECASE)
REDACTED = "[redacted]"


def clean(value: Any) -> Any:
    """Hide the values of sensitive fields, at any depth."""
    if isinstance(value, dict):
        return {k: REDACTED if SENSITIVE.search(str(k)) else clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [clean(v) for v in value]
    return value


def redact(_: WrappedLogger, __: str, event: EventDict) -> EventDict:
    """Hide values by field name. Text inside a message cannot be checked, so keep it out."""
    return {k: REDACTED if SENSITIVE.search(k) else clean(v) for k, v in event.items()}


def configure_logging(level: str) -> None:
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        # Plain tracebacks: the structured kind also records local variables, secrets included.
        structlog.processors.format_exc_info,
    ]
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                redact,
                structlog.processors.JSONRenderer(),
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # It logs full URLs, and a group invite URL contains the share token.
    logging.getLogger("uvicorn.access").disabled = True
    # It logs a malformed exporter header in full, and that header holds an API key.
    logging.getLogger("opentelemetry.util.re").disabled = True
