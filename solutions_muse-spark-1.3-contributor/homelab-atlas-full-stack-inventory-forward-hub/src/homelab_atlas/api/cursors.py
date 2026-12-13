"""Opaque base64url cursors carrying version, kind, scope and last sort key."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from .problems import Problem


def scope_for(*parts: Any) -> str:
    raw = json.dumps(parts, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def encode(kind: str, scope: str, keys: list[Any], row_id: str) -> str:
    payload = {"v": 1, "kind": kind, "scope": scope, "keys": keys, "id": row_id}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def decode(kind: str, scope: str, cursor: str, key_count: int) -> dict[str, Any]:
    try:
        padding = "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(cursor + padding))
    except Exception:
        raise _invalid()
    if not isinstance(payload, dict):
        raise _invalid()
    if payload.get("v") != 1 or payload.get("kind") != kind or payload.get("scope") != scope:
        raise _invalid()
    keys = payload.get("keys")
    row_id = payload.get("id")
    if not isinstance(keys, list) or len(keys) != key_count or not isinstance(row_id, str):
        raise _invalid()
    return payload


def _invalid() -> Problem:
    return Problem(
        422,
        "invalid_cursor",
        "The cursor does not belong to this query. Start from the first page.",
    )
