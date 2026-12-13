"""Structured stderr logging that never records secrets."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

_SECRET_KEYS = {
    "password",
    "token",
    "csrf",
    "csrfToken",
    "cookie",
    "secret",
    "authorization",
    "x-device-token",
}


def _scrub(value):
    if isinstance(value, dict):
        return {k: ("[redacted]" if k.lower() in _SECRET_KEYS else _scrub(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def log(level: str, message: str, **fields) -> None:
    payload = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "level": level,
        "msg": message,
    }
    if fields:
        payload.update(_scrub(fields))
    sys.stderr.write(json.dumps(payload, default=str) + "\n")
    sys.stderr.flush()


def info(message: str, **fields) -> None:
    log("info", message, **fields)


def warn(message: str, **fields) -> None:
    log("warn", message, **fields)


def error(message: str, **fields) -> None:
    log("error", message, **fields)
