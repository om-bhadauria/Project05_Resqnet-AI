"""Structured JSON logging configuration for RESQNET-AI production deployment."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
import sys
from typing import Any


# Patterns to redact from logs
_SECRET_PATTERNS = [
    re.compile(r"(bearer\s+)[A-Za-z0-9\-_\.]+", re.IGNORECASE),
    re.compile(r"(password[\"']?\s*[:=]\s*[\"'])[^\"']+", re.IGNORECASE),
    re.compile(r"(token[\"']?\s*[:=]\s*[\"'])[^\"']+", re.IGNORECASE),
    re.compile(r"(secret[\"']?\s*[:=]\s*[\"'])[^\"']+", re.IGNORECASE),
    re.compile(r"(\+\d{1,3}\s?)\d{6,14}", re.IGNORECASE),  # Phone numbers
]


def redact_sensitive(text: str) -> str:
    """Mask credentials, tokens, passwords, and phone numbers in log strings."""
    redacted = text
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub(r"\1[REDACTED]", redacted)
    return redacted


class JsonLogFormatter(logging.Formatter):
    """Formats log records as structured single-line JSON objects."""

    def __init__(self, service_name: str = "resqnet-ai-api") -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        now = datetime.now(timezone.utc).isoformat()
        raw_message = record.getMessage()
        safe_message = redact_sensitive(raw_message)

        log_data: dict[str, Any] = {
            "timestamp": now,
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": safe_message,
        }

        # Include request ID if present in record attributes
        request_id = getattr(record, "request_id", None)
        if request_id:
            log_data["request_id"] = str(request_id)

        if record.exc_info:
            log_data["exception"] = redact_sensitive(self.formatException(record.exc_info))

        return json.dumps(log_data)


def configure_logging(environment: str, log_format: str = "auto") -> None:
    """Configure root and application loggers based on operational environment."""
    use_json = (
        log_format.lower() == "json"
        or (log_format.lower() == "auto" and environment.lower() == "production")
    )

    root_logger = logging.getLogger()
    # Remove existing handlers to avoid duplicate log entries
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    stream_handler = logging.StreamHandler(sys.stdout)

    if use_json:
        stream_handler.setFormatter(JsonLogFormatter())
    else:
        text_formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%SZ",
        )
        stream_handler.setFormatter(text_formatter)

    root_logger.addHandler(stream_handler)
    root_logger.setLevel(logging.INFO if environment == "production" else logging.DEBUG)
