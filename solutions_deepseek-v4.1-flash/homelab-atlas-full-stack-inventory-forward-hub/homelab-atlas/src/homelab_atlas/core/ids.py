"""26-character ULIDs (Crockford base32), implemented without dependencies."""

from __future__ import annotations

import os
import time

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_INDEX = {c: i for i, c in enumerate(_ALPHABET)}


def _encode(value: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(_ALPHABET[value & 0x1F])
        value >>= 5
    return "".join(reversed(out))


def new_ulid() -> str:
    """Return a monotonically reasonable, time-sortable 26-char ULID."""
    ms = int(time.time() * 1000)
    randomness = int.from_bytes(os.urandom(10), "big")
    return _encode(ms, 10) + _encode(randomness, 16)


def is_ulid(value: str) -> bool:
    if not isinstance(value, str) or len(value) != 26:
        return False
    return all(c in _INDEX for c in value)


def ulid_time(value: str) -> int:
    """Return the millisecond timestamp encoded in a ULID."""
    ms = 0
    for c in value[:10]:
        ms = (ms << 5) | _INDEX[c]
    return ms
