"""Deterministic-when-seeded identifier and hash helpers."""
from __future__ import annotations

import hashlib
import os
import secrets
import threading

_lock = threading.Lock()
_counter = 0


def reset_ids() -> None:
    """Reset the optional deterministic counter (used by tests/demo)."""
    global _counter
    with _lock:
        _counter = 0


def _seeded() -> str | None:
    seed = os.environ.get("SWITCHYARD_DETERMINISTIC_SEED")
    return seed if seed else None


def token(hexchars: int = 16) -> str:
    """Return lowercase hex token; deterministic when seed is configured."""
    global _counter
    seed = _seeded()
    if seed is None:
        return secrets.token_hex((hexchars + 1) // 2)[:hexchars]
    with _lock:
        _counter += 1
        n = _counter
    digest = hashlib.sha256(f"{seed}:{n}".encode("utf-8")).hexdigest()
    return digest[:hexchars]


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def sha256_short(data: bytes | str, n: int = 12) -> str:
    return sha256_hex(data)[:n]


def generation_id(now: str) -> str:
    stamp = now.replace("-", "").replace(":", "")
    return f"g-{stamp}-{token(8)}"


def run_id() -> str:
    return "run_" + token(12)


def plan_id() -> str:
    return "plan_" + token(12)


def question_id() -> str:
    return "q_" + token(12)


def gate_id() -> str:
    return "gate_" + token(12)


def delivery_hash(body: str) -> str:
    return sha256_hex(body)


def issue_rev(title: str, body: str) -> str:
    return sha256_hex(f"{title}\n{body}")[:12]


def temp_name(prefix: str = "tmp") -> str:
    return f"{prefix}-{token(12)}"
