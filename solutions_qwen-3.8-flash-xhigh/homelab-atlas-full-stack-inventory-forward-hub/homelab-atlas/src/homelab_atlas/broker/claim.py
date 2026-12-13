"""Claim, renew, ack, requeue and reject broker leases."""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import timedelta

from homelab_atlas.broker.publish import publish_to_queue
from homelab_atlas.broker.topology import queue_max_attempts
from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import iso, parse_iso, utc_now_ms
from homelab_atlas.store.db import transaction

DEFAULT_LEASE_SECONDS = 60


@dataclass
class Claim:
    message_id: str
    queue_id: str
    queue_name: str
    claim_token: str
    payload: dict
    headers: dict
    attempts: int
    routing_key: str


def _now():
    return utc_now_ms()


def claim(conn: sqlite3.Connection, queue_name: str, lease_seconds: int = DEFAULT_LEASE_SECONDS):
    now = _now()
    now_iso = iso(now)
    with transaction(conn):
        queue = conn.execute("SELECT id, name, max_attempts FROM queues WHERE name = ?", (queue_name,)).fetchone()
        if queue is None:
            return None
        row = conn.execute(
            "SELECT * FROM messages WHERE queue_id = ? AND state = 'ready'"
            " AND available_at <= ? ORDER BY offset ASC LIMIT 1",
            (queue["id"], now_iso),
        ).fetchone()
        if row is None:
            return None
        attempts = int(row["attempts"]) + 1
        token = secrets.token_hex(16)
        conn.execute(
            "INSERT INTO leases(id, message_id, queue_id, claim_token, leased_until,"
            " acked_at, requeued_at, dead_lettered_at, attempts, created_at)"
            " VALUES(?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)",
            (
                new_ulid(),
                row["id"],
                queue["id"],
                token,
                iso(now + timedelta(seconds=lease_seconds)),
                attempts,
                now_iso,
            ),
        )
        conn.execute(
            "UPDATE messages SET state = 'leased', attempts = ? WHERE id = ?",
            (attempts, row["id"]),
        )
        return Claim(
            message_id=row["id"],
            queue_id=queue["id"],
            queue_name=queue_name,
            claim_token=token,
            payload=json.loads(row["payload"]),
            headers=json.loads(row["headers"] or "{}"),
            attempts=attempts,
            routing_key=row["routing_key"],
        )


def renew(conn: sqlite3.Connection, claim_obj: Claim, lease_seconds: int = DEFAULT_LEASE_SECONDS) -> bool:
    with transaction(conn):
        cur = conn.execute(
            "UPDATE leases SET leased_until = ? WHERE message_id = ? AND claim_token = ?"
            " AND acked_at IS NULL AND requeued_at IS NULL AND dead_lettered_at IS NULL",
            (iso(_now() + timedelta(seconds=lease_seconds)), claim_obj.message_id, claim_obj.claim_token),
        )
        return cur.rowcount > 0


def ack(conn: sqlite3.Connection, claim_obj: Claim) -> bool:
    with transaction(conn):
        cur = conn.execute(
            "UPDATE leases SET acked_at = ? WHERE message_id = ? AND claim_token = ?"
            " AND acked_at IS NULL AND requeued_at IS NULL AND dead_lettered_at IS NULL",
            (iso(_now()), claim_obj.message_id, claim_obj.claim_token),
        )
        if cur.rowcount == 0:
            return False
        conn.execute(
            "UPDATE messages SET state = 'acked' WHERE id = ? AND state = 'leased'",
            (claim_obj.message_id,),
        )
        return True


def requeue(conn: sqlite3.Connection, claim_obj: Claim) -> bool:
    now = _now()
    with transaction(conn):
        cur = conn.execute(
            "UPDATE leases SET requeued_at = ? WHERE message_id = ? AND claim_token = ?"
            " AND acked_at IS NULL AND requeued_at IS NULL AND dead_lettered_at IS NULL",
            (iso(now), claim_obj.message_id, claim_obj.claim_token),
        )
        if cur.rowcount == 0:
            return False
        conn.execute(
            "UPDATE messages SET state = 'ready', available_at = ? WHERE id = ?",
            (iso(now), claim_obj.message_id),
        )
        return True


def reject(conn: sqlite3.Connection, claim_obj: Claim, reason: str | None = None) -> str:
    """Requeue while attempts remain, otherwise move one hop to atlas.dlq."""
    now = _now()
    max_attempts = queue_max_attempts(conn, claim_obj.queue_id)
    dead = claim_obj.attempts >= max_attempts
    with transaction(conn):
        cur = conn.execute(
            "UPDATE leases SET dead_lettered_at = ? WHERE message_id = ? AND claim_token = ?"
            " AND acked_at IS NULL AND requeued_at IS NULL AND dead_lettered_at IS NULL",
            (iso(now), claim_obj.message_id, claim_obj.claim_token),
        )
        if cur.rowcount == 0:
            return "ignored"
        if dead:
            conn.execute(
                "UPDATE messages SET state = 'dead' WHERE id = ?", (claim_obj.message_id,)
            )
        else:
            conn.execute(
                "UPDATE messages SET state = 'ready', available_at = ? WHERE id = ?",
                (iso(now), claim_obj.message_id),
            )
    if dead:
        payload = {
            "originalMessageId": claim_obj.message_id,
            "queue": claim_obj.queue_name,
            "attempts": claim_obj.attempts,
            "reason": reason or "max_attempts_exhausted",
            "payload": claim_obj.payload,
        }
        publish_to_queue(conn, "atlas.dlq", "dlq", payload)
        return "dead"
    return "requeued"


def queue_depths(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT q.name,"
        " SUM(CASE WHEN m.state = 'ready' THEN 1 ELSE 0 END) AS ready,"
        " SUM(CASE WHEN m.state = 'leased' THEN 1 ELSE 0 END) AS leased,"
        " SUM(CASE WHEN m.state = 'dead' THEN 1 ELSE 0 END) AS dead,"
        " SUM(CASE WHEN m.state = 'acked' THEN 1 ELSE 0 END) AS acked"
        " FROM queues q LEFT JOIN messages m ON m.queue_id = q.id"
        " GROUP BY q.id, q.name ORDER BY q.name"
    ).fetchall()
    return [
        {
            "name": row["name"],
            "ready": int(row["ready"] or 0),
            "leased": int(row["leased"] or 0),
            "dead": int(row["dead"] or 0),
            "acked": int(row["acked"] or 0),
        }
        for row in rows
    ]


def purge_expired_leases(conn: sqlite3.Connection) -> int:
    """Return expired, unacked leases to their queues (crash recovery)."""
    now_iso = iso(_now())
    count = 0
    with transaction(conn):
        expired = conn.execute(
            "SELECT * FROM leases WHERE acked_at IS NULL AND requeued_at IS NULL"
            " AND dead_lettered_at IS NULL AND leased_until < ?",
            (now_iso,),
        ).fetchall()
        for lease in expired:
            conn.execute(
                "UPDATE leases SET requeued_at = ? WHERE id = ?", (now_iso, lease["id"])
            )
            conn.execute(
                "UPDATE messages SET state = 'ready', available_at = ? WHERE id = ? AND state = 'leased'",
                (now_iso, lease["message_id"]),
            )
            count += 1
    return count


def lease_seconds_for(claim_obj: Claim) -> float:
    return DEFAULT_LEASE_SECONDS
