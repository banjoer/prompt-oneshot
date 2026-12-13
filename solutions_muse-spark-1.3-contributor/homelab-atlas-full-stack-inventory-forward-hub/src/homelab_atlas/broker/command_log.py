"""Command records and idempotent response replay (jobs.db)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from ..core.ids import new_ulid
from ..core.time import iso_now


class IdempotencyConflict(RuntimeError):
    pass


def create_command(
    conn: sqlite3.Connection,
    kind: str,
    endpoint: str,
    request: Any,
    command_id: str | None = None,
) -> str:
    now = iso_now()
    cid = command_id or new_ulid()
    conn.execute(
        "INSERT INTO commands(id, kind, endpoint, status, request_json, result_json, problem_json, "
        "created_at, updated_at) VALUES (?,?,?,'queued',?,NULL,NULL,?,?)",
        (cid, kind, endpoint, json.dumps(request, sort_keys=True), now, now),
    )
    return cid


def set_status(
    conn: sqlite3.Connection,
    command_id: str,
    status: str,
    result: Any | None = None,
    problem: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        "UPDATE commands SET status=?, result_json=?, problem_json=?, updated_at=? WHERE id=?",
        (
            status,
            json.dumps(result) if result is not None else None,
            json.dumps(problem) if problem is not None else None,
            iso_now(),
            command_id,
        ),
    )


def mark_running(conn: sqlite3.Connection, command_id: str) -> None:
    conn.execute(
        "UPDATE commands SET status=CASE WHEN status='queued' THEN 'running' ELSE status END, "
        "updated_at=? WHERE id=?",
        (iso_now(), command_id),
    )


def get_command(conn: sqlite3.Connection, command_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM commands WHERE id=?", (command_id,)).fetchone()
    if row is None:
        return None
    return command_to_json(row)


def command_to_json(row: sqlite3.Row) -> dict[str, Any]:
    def loads(text: str | None) -> Any:
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    return {
        "id": row["id"],
        "kind": row["kind"],
        "endpoint": row["endpoint"],
        "status": row["status"],
        "result": loads(row["result_json"]),
        "problem": loads(row["problem_json"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def last_command(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM commands ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()
    return command_to_json(row) if row else None


def request_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def replay(
    conn: sqlite3.Connection, endpoint: str, idempotency_key: str, body: bytes
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM command_log WHERE endpoint=? AND idempotency_key=?",
        (endpoint, idempotency_key),
    ).fetchone()
    if row is None:
        return None
    if row["request_hash"] != request_hash(body):
        raise IdempotencyConflict("Idempotency-Key was reused with a different request body")
    return json.loads(row["response_json"])


def remember(
    conn: sqlite3.Connection,
    endpoint: str,
    idempotency_key: str,
    body: bytes,
    status_code: int,
    response: Any,
) -> None:
    conn.execute(
        "INSERT INTO command_log(id, endpoint, idempotency_key, request_hash, response_json, created_at) "
        "VALUES (?,?,?,?,?,?) ON CONFLICT(endpoint, idempotency_key) DO NOTHING",
        (
            new_ulid(),
            endpoint,
            idempotency_key,
            request_hash(body),
            json.dumps({"status": status_code, "body": response}),
            iso_now(),
        ),
    )
