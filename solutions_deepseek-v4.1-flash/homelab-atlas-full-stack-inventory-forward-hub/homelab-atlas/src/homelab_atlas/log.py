"""Plain standard-library logging with secret redaction."""

from __future__ import annotations

import logging
import sys

_SECRET_KEYS = (
    "password",
    "cookie",
    "csrf",
    "token",
    "secret",
    "authorization",
    "x-device-token",
    "x-csrf-token",
)


class Redactor(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        lowered = message.lower()
        for key in _SECRET_KEYS:
            if key in lowered:
                # Keep the log useful but never emit values that look secret.
                record.msg = "[redacted: message contained a sensitive key]"
                record.args = ()
                break
        return True


def get_logger(name: str = "homelab_atlas") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        handler.addFilter(Redactor())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
