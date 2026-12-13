"""Leased claiming, ack, requeue, reject, renew."""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import timedelta

from ..core.ids import new_ulid
from ..core.time import iso, now_iso, utc_now

from . import topology

DEFAULT_LEASE_SECONDS = 30


class LeaseLost(RuntimeError):
    pass


def _expire_stale(conn: sqlite3.Connection, now: str) -> None:
    rows = conn.execute(
        "SELECT l.id AS lease_id, l.message_id AS message_id FROM leases l "
        "JOIN messages m ON m.id = l.message_id "
        "WHERE m.state = 'leased' AND l.acked_at IS NULL "
        "AND l.dead_lettered_at IS NULL AND l.leased_until < ?",
        (now,),
    ).fetchall()
    for row in rows:
        conn.execute(
            "UPDATE messages SET state = 'ready', available_at = ? WHERE id = ?",
            (now, row["message_id"]),
        )
        conn.execute(
            "UPDATE leases SET requeued_at = ? WHERE id = ?", (now, row["lease_id"])
        )


def claim(
    conn: sqlite3.Connection,
    queue_name: str,
    *,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> dict | None:
    now = now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        _expire_stale(conn, now)
        queue = conn.execute(
            "SELECT * FROM queues WHERE name = ?", (queue_name,)
        ).fetchone()
        if queue is None:
            raise RuntimeError(f"unknown queue {queue_name}")
        row = conn.execute(
            "SELECT * FROM messages WHERE queue_id = ? AND state = 'ready' "
            "AND available_at <= ? ORDER BY published_at ASC, queue_offset ASC LIMIT 1",
            (queue["id"], now),
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        attempts = row["attempts"] + 1
        token = secrets.token_hex(24)
        conn.execute(
            "UPDATE messages SET state = 'leased', attempts = ? WHERE id = ?",
            (attempts, row["id"]),
        )
        lease_id = new_ulid()
        leased_until = iso(utc_now() + timedelta(seconds=lease_seconds))
        conn.execute(
            "INSERT INTO leases (id, message_id, queue_id, claim_token, leased_until, "
            "attempts, created_at) VALUES (?,?,?,?,?,?,?)",
            (lease_id, row["id"], queue["id"], token, leased_until, attempts, now),
        )
        conn.execute("COMMIT")
        message = dict(row)
        message["attempts"] = attempts
        message["state"] = "leased"
        message["payload"] = json.loads(row["payload"])
        message["headers"] = json.loads(row["headers"] or "{}")
        return {
            "message": message,
            "leaseId": lease_id,
            "claimToken": token,
            "leasedUntil": leased_until,
            "attempts": attempts,
            "queue": queue_name,
            "maxAttempts": queue["max_attempts"],
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _active_lease(conn: sqlite3.Connection, token: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT l.*, m.payload AS payload, m.attempts AS message_attempts, "
        "m.routing_key AS routing_key, q.max_attempts AS max_attempts "
        "FROM leases l JOIN messages m ON m.id = l.message_id "
        "JOIN queues q ON q.id = l.queue_id "
        "WHERE l.claim_token = ? AND m.state = 'leased' AND l.acked_at IS NULL "
        "AND l.dead_lettered_at IS NULL",
        (token,),
    ).fetchone()
    if row is None:
        raise LeaseLost("lease is no longer active")
    return row


def ack(conn: sqlite3.Connection, token: str) -> None:
    now = now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        lease = _active_lease(conn, token)
        conn.execute("UPDATE messages SET state = 'acked' WHERE id = ?", (lease["message_id"],))
        conn.execute("UPDATE leases SET acked_at = ? WHERE id = ?", (now, lease["id"]))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def renew(conn: sqlite3.Connection, token: str, lease_seconds: int = DEFAULT_LEASE_SECONDS) -> str:
    until = iso(utc_now() + timedelta(seconds=lease_seconds))
    conn.execute("BEGIN IMMEDIATE")
    try:
        _active_lease(conn, token)
        conn.execute(
            "UPDATE leases SET leased_until = ? WHERE claim_token = ?", (until, token)
        )
        conn.execute("COMMIT")
        return until
    except Exception:
        conn.execute("ROLLBACK")
        raise


def requeue(conn: sqlite3.Connection, token: str, *, delay_seconds: int = 0,
            reason: str = "") -> None:
    now = now_iso()
    available = iso(utc_now() + timedelta(seconds=delay_seconds))
    conn.execute("BEGIN IMMEDIATE")
    try:
        lease = _active_lease(conn, token)
        conn.execute(
            "UPDATE messages SET state = 'ready', available_at = ? WHERE id = ?",
            (available, lease["message_id"]),
        )
        conn.execute(
            "UPDATE leases SET requeued_at = ? WHERE id = ?", (now, lease["id"])
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def reject(conn: sqlite3.Connection, token: str, reason: str = "") -> str:
    """Dead-letter the message when attempts are exhausted, else requeue."""
    from . import publish as publisher

    now = now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        lease = _active_lease(conn, token)
        message = conn.execute(
            "SELECT * FROM messages WHERE id = ?", (lease["message_id"],)
        ).fetchone()
        attempts = lease["message_attempts"]
        if attempts >= lease["max_attempts"]:
            conn.execute("UPDATE messages SET state = 'dead' WHERE id = ?", (message["id"],))
            conn.execute(
                "UPDATE leases SET dead_lettered_at = ? WHERE id = ?", (now, lease["id"])
            )
            publisher.dead_letter(conn, message, reason or "attempts exhausted")
            conn.execute("COMMIT")
            return "dead"
        publisher_available = iso(utc_now())
        conn.execute(
            "UPDATE messages SET state = 'ready', available_at = ? WHERE id = ?",
            (publisher_available, message["id"]),
        )
        conn.execute("UPDATE leases SET requeued_at = ? WHERE id = ?", (now, lease["id"]))
        conn.execute("COMMIT")
        return "requeued"
    except Exception:
        conn.execute("ROLLBACK")
        raise
