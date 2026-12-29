"""Structured logging configuration with request-ID correlation and secret redaction."""

from __future__ import annotations

import logging
import re
import sys

from app.core.observability import request_id_var

_REDACT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Scrub Bearer tokens BEFORE generic key=value pattern so "Authorization: Bearer <jwt>"
    # never leaves the JWT exposed after redacting only the word "Bearer".
    (re.compile(r"(?i)(bearer\s+)([A-Za-z0-9._\-+/=]+)"), r"\1[REDACTED]"),
    # Scrub database connection strings with embedded credentials.
    (
        re.compile(r"(?i)((?:postgresql(?:\+[a-z0-9]+)?|postgres|redis)://)([^@\s]+@)"),
        r"\1[REDACTED]@",
    ),
    # Scrub common API-key prefixes (Groq / OpenAI style) even outside key=value pairs.
    (re.compile(r"\b((?:gsk|sk)_[A-Za-z0-9_\-]{12,}|sk-[A-Za-z0-9_\-]{16,})\b"), "[REDACTED]"),
    # Scrub raw JWT triplets (header.payload.signature).
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED]"),
    (
        re.compile(
            r"(?i)\b(authorization|api[_-]?key|password|secret|"
            r"(?:access[_-]?|refresh[_-]?)?token)\b"
            r"(\s*[:=]\s*['\"]?)([^\s,'\";}]+)"
        ),
        r"\1\2[REDACTED]",
    ),
)


def redact_sensitive_text(message: str) -> str:
    """Scrub likely credentials, bearer tokens, DB URLs, and secrets from log text."""
    result = message
    for pattern, replacement in _REDACT_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class CorrelationAndRedactionFilter(logging.Filter):
    """Attaches active request_id and redacts secrets before log emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        try:
            rendered = record.getMessage()
        except Exception:
            return True
        sanitized = redact_sensitive_text(rendered)
        if sanitized != rendered:
            record.msg = sanitized
            record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    """Configure root application logging consistently."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(CorrelationAndRedactionFilter())
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | req=%(request_id)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S%z",
        )
    )
    root = logging.getLogger()
    root.setLevel(numeric_level)
    root.handlers.clear()
    root.addHandler(handler)
    logging.getLogger("uvicorn.access").setLevel(logging.INFO)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
