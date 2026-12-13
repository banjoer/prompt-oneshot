"""ULID generation — Crockford base32, time-sortable, no third-party library."""

from __future__ import annotations

import os
import time

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _encode(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(CROCKFORD[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid(timestamp_ms: int | None = None) -> str:
    """Return a 26-character ULID."""
    ms = int(time.time() * 1000) if timestamp_ms is None else timestamp_ms
    randomness = int.from_bytes(os.urandom(10), "big")
    return _encode(ms, 10) + _encode(randomness, 16)


def new_id(prefix: str | None = None) -> str:
    value = new_ulid()
    return f"{prefix}-{value}" if prefix else value


def token(nbytes: int = 24) -> str:
    import secrets

    return secrets.token_urlsafe(nbytes)
