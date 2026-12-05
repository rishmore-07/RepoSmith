"""Structured logging with automatic secret redaction."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from pathlib import Path

from rich.logging import RichHandler

_TOKEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"sk-[0-9A-Za-z_-]{16,}"),
    re.compile(r"gh[pousr]_[0-9A-Za-z]{20,}"),
    re.compile(r"Bearer\s+[0-9A-Za-z._-]{12,}", re.IGNORECASE),
)

REDACTED = "[REDACTED]"


def redact_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Replace known secret values and common credential token patterns in text."""
    result = text
    for secret in extra_secrets:
        if secret and secret in result:
            result = result.replace(secret, REDACTED)
    for pattern in _TOKEN_PATTERNS:
        result = pattern.sub(REDACTED, result)
    return result


class SecretRedactingFilter(logging.Filter):
    """Logging filter that scrubs credentials from rendered log records."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(s for s in secrets if s)

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        scrubbed = redact_text(message, self._secrets)
        if scrubbed != message:
            record.msg = scrubbed
            record.args = ()
        return True


def configure_logging(
    level: str = "INFO",
    *,
    log_file: Path | None = None,
    secrets: Iterable[str] = (),
) -> logging.Logger:
    """Configure the root `reposmith` logger with Rich console output and optional file sink."""
    logger = logging.getLogger("reposmith")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers.clear()
    logger.propagate = False

    redactor = SecretRedactingFilter(secrets)

    console_handler = RichHandler(rich_tracebacks=True, show_path=False)
    console_handler.addFilter(redactor)
    logger.addHandler(console_handler)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        file_handler.addFilter(redactor)
        logger.addHandler(file_handler)

    return logger
