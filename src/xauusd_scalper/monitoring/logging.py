"""JSON operational logs with structured-context secret redaction."""

import json
import logging
from datetime import UTC, datetime
from typing import Any

SECRET_KEYS = ("password", "secret", "token", "api_key", "credential", "database_url")


def redact(value: Any) -> Any:
    """Recursively redact sensitive structured fields; never log secrets in prose."""
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]"
            if any(s in str(key).lower() for s in SECRET_KEYS)
            else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    """Stable JSON envelope; exception messages are excluded to avoid credential leaks."""

    def format(self, record: logging.LogRecord) -> str:
        body = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "context": redact(getattr(record, "context", {})),
        }
        if record.exc_info and record.exc_info[0]:
            body["error_type"] = record.exc_info[0].__name__
        return json.dumps(body, default=str, allow_nan=False)


def configure_logging(level: str = "INFO") -> None:
    """Configure the application logger without modifying third-party handlers."""
    logger = logging.getLogger("xauusd_scalper")
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(level)
    logger.propagate = False
