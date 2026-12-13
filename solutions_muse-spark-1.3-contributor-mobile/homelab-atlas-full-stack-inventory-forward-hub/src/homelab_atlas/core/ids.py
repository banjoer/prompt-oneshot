"""Time-sortable ULIDs (Crockford base32), no third-party dependency."""

from __future__ import annotations

import os
import time

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _encode(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(_ALPHABET[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def ulid(timestamp_ms: int | None = None) -> str:
    """Return a 26-character, lexicographically sortable ULID."""
    ms = int(time.time() * 1000) if timestamp_ms is None else int(timestamp_ms)
    randomness = int.from_bytes(os.urandom(10), "big")
    return _encode(ms, 10) + _encode(randomness, 16)


def new_id(prefix: str | None = None) -> str:
    value = ulid()
    return f"{prefix}-{value}" if prefix else value


def is_ulid(value: str) -> bool:
    if len(value) != 26:
        return False
    return all(ch in _ALPHABET for ch in value.upper())
