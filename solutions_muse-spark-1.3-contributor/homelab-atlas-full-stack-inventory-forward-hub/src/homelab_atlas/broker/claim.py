"""Lease-based claiming with fenced claim tokens."""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from ..core.ids import new_ulid
from ..core.time import iso_now, parse_iso, to_iso
from .topology import DEAD_EXCHANGE, QUEUE_DLQ


class LeaseConflict(RuntimeError):
    pass


@dataclass
class Claim:
    message_id: str
    queue_name: str
    queue_id: str
    lease_id: str
    claim_token: str
    payload: Any
    headers: dict[str, Any]
    attempts: int
    max_attempts: int
    leased_until: str


def _queue(conn: sqlite3.Connection, queue_name: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM queues WHERE name=?", (queue_name,)).fetchone()
    if row is None:
        raise KeyError(f"unknown queue {queue_name}")
    return row


def claim(conn: sqlite3.Connection, queue_name: str, lease_seconds: int = 60) -> Claim | None:
    now = iso_now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        queue = _queue(conn, queue_name)
        row = conn.execute(
            "SELECT * FROM messages WHERE state='ready' AND available_at <= ? "
            "AND json_extract(headers, '$._queue')=? ORDER BY published_at ASC, id ASC LIMIT 1",
            (now, queue_name),
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        token = secrets.token_urlsafe(24)
        until = to_iso(parse_iso(now) + timedelta(seconds=lease_seconds))
        attempts = int(row["attempts"]) + 1
        conn.execute(
            "UPDATE messages SET state='leased', attempts=? WHERE id=? AND state='ready'",
            (attempts, row["id"]),
        )
        lease_id = new_ulid()
        conn.execute(
            "INSERT INTO leases(id, message_id, queue_id, claim_token, leased_until, attempts, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (lease_id, row["id"], queue["id"], token, until, attempts, now),
        )
        conn.execute(
            "INSERT INTO queue_offsets(queue_id, next_offset) VALUES (?, 1) "
            "ON CONFLICT(queue_id) DO UPDATE SET next_offset = next_offset + 1",
            (queue["id"],),
        )
        conn.execute("COMMIT")
        return Claim(
            message_id=row["id"],
            queue_name=queue_name,
            queue_id=queue["id"],
            lease_id=lease_id,
            claim_token=token,
            payload=json.loads(row["payload"]),
            headers=json.loads(row["headers"] or "{}"),
            attempts=attempts,
            max_attempts=int(queue["max_attempts"]),
            leased_until=until,
        )
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def _owned_lease(conn: sqlite3.Connection, lease_id: str, claim_token: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM leases WHERE id=?", (lease_id,)).fetchone()
    if row is None:
        raise LeaseConflict("lease not found")
    if not secrets.compare_digest(str(row["claim_token"]), str(claim_token)):
        raise LeaseConflict("stale claim token")
    if row["acked_at"] or row["requeued_at"] or row["dead_lettered_at"]:
        raise LeaseConflict("lease already finished")
    return row


def renew(conn: sqlite3.Connection, lease_id: str, claim_token: str, lease_seconds: int = 60) -> str:
    now = iso_now()
    until = to_iso(parse_iso(now) + timedelta(seconds=lease_seconds))
    conn.execute("BEGIN IMMEDIATE")
    try:
        _owned_lease(conn, lease_id, claim_token)
        conn.execute("UPDATE leases SET leased_until=? WHERE id=?", (until, lease_id))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return until


def ack(conn: sqlite3.Connection, lease_id: str, claim_token: str) -> None:
    now = iso_now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        lease = _owned_lease(conn, lease_id, claim_token)
        conn.execute("UPDATE leases SET acked_at=? WHERE id=?", (now, lease_id))
        conn.execute("UPDATE messages SET state='acked' WHERE id=?", (lease["message_id"],))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def requeue(
    conn: sqlite3.Connection, lease_id: str, claim_token: str, delay_seconds: int = 0
) -> None:
    now = iso_now()
    available = to_iso(parse_iso(now) + timedelta(seconds=max(0, delay_seconds)))
    conn.execute("BEGIN IMMEDIATE")
    try:
        lease = _owned_lease(conn, lease_id, claim_token)
        conn.execute("UPDATE leases SET requeued_at=? WHERE id=?", (now, lease_id))
        conn.execute(
            "UPDATE messages SET state='ready', available_at=? WHERE id=?",
            (available, lease["message_id"]),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def reject(
    conn: sqlite3.Connection,
    lease_id: str,
    claim_token: str,
    reason: str = "rejected",
    delay_seconds: int = 0,
) -> str:
    """Reject a message. Exhausted messages hop one hop to ``atlas.dlq``."""
    now = iso_now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        lease = _owned_lease(conn, lease_id, claim_token)
        queue = conn.execute("SELECT * FROM queues WHERE id=?", (lease["queue_id"],)).fetchone()
        message = conn.execute("SELECT * FROM messages WHERE id=?", (lease["message_id"],)).fetchone()
        exhausted = int(lease["attempts"]) >= int(queue["max_attempts"])
        if exhausted and queue["name"] != QUEUE_DLQ:
            headers = json.loads(message["headers"] or "{}")
            headers["_dead"] = {
                "fromQueue": queue["name"],
                "reason": reason,
                "attempts": int(lease["attempts"]),
                "deadLetteredAt": now,
            }
            conn.execute(
                "UPDATE messages SET state='dead' WHERE id=?", (lease["message_id"],)
            )
            conn.execute(
                "UPDATE leases SET dead_lettered_at=? WHERE id=?", (now, lease_id)
            )
            _dead_letter(conn, message["payload"], headers)
            conn.execute("COMMIT")
            return "dead"
        if exhausted:
            conn.execute("UPDATE messages SET state='dead' WHERE id=?", (lease["message_id"],))
            conn.execute("UPDATE leases SET dead_lettered_at=? WHERE id=?", (now, lease_id))
            conn.execute("COMMIT")
            return "dead"
        available = to_iso(parse_iso(now) + timedelta(seconds=max(0, delay_seconds)))
        conn.execute("UPDATE leases SET requeued_at=? WHERE id=?", (now, lease_id))
        conn.execute(
            "UPDATE messages SET state='ready', available_at=? WHERE id=?",
            (available, lease["message_id"]),
        )
        conn.execute("COMMIT")
        return "requeued"
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _dead_letter(conn: sqlite3.Connection, payload: str, headers: dict[str, Any]) -> None:
    exchange = conn.execute("SELECT * FROM exchanges WHERE name=?", (DEAD_EXCHANGE,)).fetchone()
    queue = conn.execute("SELECT * FROM queues WHERE name=?", (QUEUE_DLQ,)).fetchone()
    if exchange is None or queue is None:
        return
    message_id = new_ulid()
    queue_headers = dict(headers)
    queue_headers["_queue"] = QUEUE_DLQ
    queue_headers["_queueId"] = queue["id"]
    queue_headers["_routingKey"] = headers.get("_queue", "unknown")
    conn.execute(
        "INSERT INTO messages(id, exchange_id, routing_key, payload, headers, published_at, "
        "available_at, attempts, state) VALUES (?,?,?,?,?,?,?,0,'ready')",
        (
            message_id,
            exchange["id"],
            headers.get("_queue", "unknown"),
            payload,
            json.dumps(queue_headers, sort_keys=True, separators=(",", ":")),
            iso_now(),
            iso_now(),
        ),
    )


def release_expired(conn: sqlite3.Connection) -> int:
    now = iso_now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        rows = conn.execute(
            "SELECT l.*, q.max_attempts AS max_attempts, q.name AS queue_name "
            "FROM leases l JOIN queues q ON q.id=l.queue_id "
            "WHERE l.acked_at IS NULL AND l.requeued_at IS NULL AND l.dead_lettered_at IS NULL "
            "AND l.leased_until < ?",
            (now,),
        ).fetchall()
        for row in rows:
            message = conn.execute(
                "SELECT * FROM messages WHERE id=? AND state='leased'", (row["message_id"],)
            ).fetchone()
            if message is None:
                continue
            if int(row["attempts"]) >= int(row["max_attempts"]):
                conn.execute("UPDATE messages SET state='dead' WHERE id=?", (row["message_id"],))
                conn.execute(
                    "UPDATE leases SET dead_lettered_at=? WHERE id=?", (now, row["id"])
                )
                headers = json.loads(message["headers"] or "{}")
                headers["_dead"] = {
                    "fromQueue": row["queue_name"],
                    "reason": "lease expired",
                    "attempts": int(row["attempts"]),
                    "deadLetteredAt": now,
                }
                _dead_letter(conn, message["payload"], headers)
            else:
                conn.execute("UPDATE leases SET requeued_at=? WHERE id=?", (now, row["id"]))
                conn.execute(
                    "UPDATE messages SET state='ready', available_at=? WHERE id=?",
                    (now, row["message_id"]),
                )
        conn.execute("COMMIT")
        return len(rows)
    except Exception:
        conn.execute("ROLLBACK")
        raise


def queue_counts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT q.name AS name, q.max_attempts AS max_attempts, o.next_offset AS next_offset, "
        "SUM(CASE WHEN m.state='ready' AND json_extract(m.headers,'$._queue')=q.name THEN 1 ELSE 0 END) AS ready, "
        "SUM(CASE WHEN m.state='leased' AND json_extract(m.headers,'$._queue')=q.name THEN 1 ELSE 0 END) AS leased, "
        "SUM(CASE WHEN m.state='dead' AND json_extract(m.headers,'$._queue')=q.name THEN 1 ELSE 0 END) AS dead "
        "FROM queues q LEFT JOIN messages m ON json_extract(m.headers,'$._queue')=q.name "
        "LEFT JOIN queue_offsets o ON o.queue_id=q.id GROUP BY q.id ORDER BY q.rowid",
    ).fetchall()
    result = []
    for row in rows:
        result.append(
            {
                "name": row["name"],
                "ready": int(row["ready"] or 0),
                "leased": int(row["leased"] or 0),
                "dead": int(row["dead"] or 0),
                "maxAttempts": int(row["max_attempts"]),
                "offset": int(row["next_offset"] or 0),
            }
        )
    return result
