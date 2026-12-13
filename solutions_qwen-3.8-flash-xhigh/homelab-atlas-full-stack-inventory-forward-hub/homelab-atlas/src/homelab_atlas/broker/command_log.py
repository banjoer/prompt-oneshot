"""Idempotency log for API mutations."""

from __future__ import annotations

import json
import sqlite3

from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import iso_now


class IdempotencyConflict(RuntimeError):
    pass


def lookup(conn: sqlite3.Connection, endpoint: str, key: str, request_hash: str):
    """Return (found, stored_response). Raises IdempotencyConflict on body mismatch."""
    row = conn.execute(
        "SELECT request_hash, response_json FROM command_log WHERE endpoint = ? AND idempotency_key = ?",
        (endpoint, key),
    ).fetchone()
    if row is None:
        return False, None
    if row["request_hash"] != request_hash:
        raise IdempotencyConflict("Idempotency-Key was reused with a different request body")
    return True, json.loads(row["response_json"])


def store(
    conn: sqlite3.Connection,
    endpoint: str,
    key: str,
    request_hash: str,
    status_code: int,
    body: dict,
) -> None:
    record = json.dumps({"status": status_code, "body": body}, separators=(",", ":"))
    conn.execute(
        "INSERT OR IGNORE INTO command_log(id, endpoint, idempotency_key, request_hash,"
        " response_json, created_at) VALUES(?, ?, ?, ?, ?, ?)",
        (new_ulid(), endpoint, key, request_hash, record, iso_now()),
    )
