"""Durable command rows and idempotent replay."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from ..core.ids import new_ulid
from ..core.time import now_iso


def request_hash(body: Any) -> str:
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(raw).hexdigest()


def replay(conn: sqlite3.Connection, endpoint: str, key: str, body: Any) -> dict | None:
    """Return {status, body} for an idempotent replay, or raise on hash mismatch."""
    row = conn.execute(
        "SELECT * FROM command_log WHERE endpoint = ? AND idempotency_key = ?",
        (endpoint, key),
    ).fetchone()
    if row is None:
        return None
    if row["request_hash"] != request_hash(body):
        raise ReplayConflict("Idempotency-Key was reused with a different body")
    return {"status": json.loads(row["response_json"]).get("_status", 200),
            "body": json.loads(row["response_json"]).get("body")}


class ReplayConflict(RuntimeError):
    pass


def record_replay(conn: sqlite3.Connection, endpoint: str, key: str, body: Any,
                  status: int, response: dict) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO command_log (id, endpoint, idempotency_key, request_hash, "
        "response_json, created_at) VALUES (?,?,?,?,?,?)",
        (new_ulid(), endpoint, key, request_hash(body),
         json.dumps({"_status": status, "body": response}, sort_keys=True), now_iso()),
    )


def create_command(conn: sqlite3.Connection, kind: str, endpoint: str,
                   request: dict) -> str:
    command_id = new_ulid()
    stamp = now_iso()
    conn.execute(
        "INSERT INTO commands (id, kind, endpoint, status, request_json, created_at, updated_at) "
        "VALUES (?,?,?,'queued',?,?,?)",
        (command_id, kind, endpoint, json.dumps(request, sort_keys=True), stamp, stamp),
    )
    return command_id


def mark_running(conn: sqlite3.Connection, command_id: str) -> None:
    conn.execute(
        "UPDATE commands SET status = 'running', updated_at = ? WHERE id = ? AND status = 'queued'",
        (now_iso(), command_id),
    )
    conn.commit()


def mark_applied(conn: sqlite3.Connection, command_id: str, result: dict | None) -> None:
    conn.execute(
        "UPDATE commands SET status = 'applied', result_json = ?, problem_json = NULL, "
        "updated_at = ? WHERE id = ?",
        (json.dumps(result, sort_keys=True) if result is not None else None, now_iso(), command_id),
    )
    conn.commit()


def mark_failed(conn: sqlite3.Connection, command_id: str, problem: dict) -> None:
    conn.execute(
        "UPDATE commands SET status = 'failed', problem_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(problem, sort_keys=True), now_iso(), command_id),
    )
    conn.commit()


def get_command(conn: sqlite3.Connection, command_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM commands WHERE id = ?", (command_id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "kind": row["kind"],
        "status": row["status"],
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
        "problem": json.loads(row["problem_json"]) if row["problem_json"] else None,
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def recent_commands(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM commands ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [
        {
            "id": r["id"], "kind": r["kind"], "status": r["status"],
            "createdAt": r["created_at"], "updatedAt": r["updated_at"],
            "result": json.loads(r["result_json"]) if r["result_json"] else None,
            "problem": json.loads(r["problem_json"]) if r["problem_json"] else None,
        }
        for r in rows
    ]


def runtime_event(conn: sqlite3.Connection, seat: str, event: str,
                  detail: dict | None = None) -> None:
    conn.execute(
        "INSERT INTO runtime_events (seat, event, at, detail) VALUES (?,?,?,?)",
        (seat, event, now_iso(), json.dumps(detail, sort_keys=True) if detail else None),
    )
    conn.commit()
