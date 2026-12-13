"""Command idempotency log."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from homelab_atlas.core.ids import ulid
from homelab_atlas.core.time import iso_now


def request_hash(method: str, path: str, body: dict | None) -> str:
    canonical = json.dumps(
        {"method": method.upper(), "path": path, "body": body},
        separators=(",", ":"),
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def lookup(conn: sqlite3.Connection, endpoint: str, key: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM command_log WHERE endpoint = ? AND idempotency_key = ?",
        (endpoint, key),
    ).fetchone()


def remember(
    conn: sqlite3.Connection,
    endpoint: str,
    key: str,
    body_hash: str,
    response: dict,
) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO command_log(id, endpoint, idempotency_key, request_hash, "
        "response_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (
            ulid(),
            endpoint,
            key,
            body_hash,
            json.dumps(response, separators=(",", ":"), sort_keys=True),
            iso_now(),
        ),
    )
    conn.commit()
