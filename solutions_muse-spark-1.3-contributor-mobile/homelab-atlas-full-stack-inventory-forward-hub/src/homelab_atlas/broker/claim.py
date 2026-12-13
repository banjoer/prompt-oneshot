"""Leases, acknowledgement, requeue, reject, renew and dead-lettering."""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import timedelta

from homelab_atlas.broker.topology import EXCHANGE_ID, QUEUE_DLQ
from homelab_atlas.core.ids import ulid
from homelab_atlas.core.time import iso, parse_iso, utc_now

LEASE_SECONDS = 30


@dataclass(slots=True)
class Claim:
    message_id: str
    queue_id: str
    queue_name: str
    routing_key: str
    payload: dict
    headers: dict
    claim_token: str
    attempts: int
    lease_seconds: int


def _now_iso() -> str:
    return iso(utc_now())


def _queue_row(conn: sqlite3.Connection, queue_name: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM queues WHERE name = ?", (queue_name,)).fetchone()


def _dead_letter(conn: sqlite3.Connection, message: sqlite3.Row, queue_id: str, lease_id: str | None) -> None:
    now = _now_iso()
    dlq = _queue_row(conn, QUEUE_DLQ)
    conn.execute("UPDATE messages SET state = 'dead' WHERE id = ?", (message["id"],))
    if lease_id:
        conn.execute(
            "UPDATE leases SET dead_lettered_at = ? WHERE id = ?", (now, lease_id)
        )
    if dlq:
        headers = json.loads(message["headers"] or "{}")
        headers["queueId"] = dlq["id"]
        headers["queueName"] = dlq["name"]
        headers["deadLetteredFrom"] = message["id"]
        conn.execute(
            "INSERT INTO messages(id, exchange_id, routing_key, payload, headers, "
            "published_at, available_at, attempts, state) "
            "VALUES (?, ?, 'dead', ?, ?, ?, ?, 0, 'ready')",
            (
                ulid(),
                EXCHANGE_ID,
                message["payload"],
                json.dumps(headers, separators=(",", ":"), sort_keys=True),
                now,
                now,
            ),
        )


def claim(
    conn: sqlite3.Connection,
    queue_name: str,
    *,
    lease_seconds: int = LEASE_SECONDS,
) -> Claim | None:
    queue = _queue_row(conn, queue_name)
    if queue is None:
        return None
    now_dt = utc_now()
    now = iso(now_dt)
    conn.execute("BEGIN IMMEDIATE")
    try:
        for _ in range(25):
            message = conn.execute(
                "SELECT * FROM messages WHERE json_extract(headers, '$.queueId') = ? "
                "AND state = 'ready' AND available_at <= ? "
                "ORDER BY available_at ASC, published_at ASC, id ASC LIMIT 1",
                (queue["id"], now),
            ).fetchone()
            if message is None:
                conn.commit()
                return None
            attempts = int(message["attempts"]) + 1
            if attempts > int(queue["max_attempts"]):
                _dead_letter(conn, message, queue["id"], None)
                conn.commit()
                continue
            claim_token = secrets.token_urlsafe(24)
            lease_id = ulid()
            leased_until = iso(now_dt + timedelta(seconds=lease_seconds))
            conn.execute(
                "UPDATE messages SET state = 'leased', attempts = ? WHERE id = ?",
                (attempts, message["id"]),
            )
            conn.execute(
                "INSERT INTO leases(id, message_id, queue_id, claim_token, leased_until, "
                "acked_at, requeued_at, dead_lettered_at, attempts, created_at) "
                "VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)",
                (lease_id, message["id"], queue["id"], claim_token, leased_until, attempts, now),
            )
            conn.execute(
                "UPDATE queue_offsets SET next_offset = next_offset + 1 WHERE queue_id = ?",
                (queue["id"],),
            )
            conn.commit()
            return Claim(
                message_id=message["id"],
                queue_id=queue["id"],
                queue_name=queue_name,
                routing_key=message["routing_key"],
                payload=json.loads(message["payload"]),
                headers=json.loads(message["headers"] or "{}"),
                claim_token=claim_token,
                attempts=attempts,
                lease_seconds=lease_seconds,
            )
        conn.commit()
        return None
    except Exception:
        conn.rollback()
        raise


def _lease(conn: sqlite3.Connection, claim_token: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM leases WHERE claim_token = ? AND acked_at IS NULL "
        "AND requeued_at IS NULL AND dead_lettered_at IS NULL",
        (claim_token,),
    ).fetchone()


def ack(conn: sqlite3.Connection, claim_token: str) -> bool:
    lease = _lease(conn, claim_token)
    if lease is None:
        return False
    now = _now_iso()
    conn.execute("UPDATE leases SET acked_at = ? WHERE id = ?", (now, lease["id"]))
    conn.execute("UPDATE messages SET state = 'acked' WHERE id = ?", (lease["message_id"],))
    conn.commit()
    return True


def renew(conn: sqlite3.Connection, claim_token: str, lease_seconds: int) -> bool:
    lease = _lease(conn, claim_token)
    if lease is None:
        return False
    conn.execute(
        "UPDATE leases SET leased_until = ? WHERE id = ?",
        (iso(utc_now() + timedelta(seconds=lease_seconds)), lease["id"]),
    )
    conn.commit()
    return True


def requeue(conn: sqlite3.Connection, claim_token: str, *, delay_seconds: int = 0) -> bool:
    lease = _lease(conn, claim_token)
    if lease is None:
        return False
    now = _now_iso()
    available = iso(utc_now() + timedelta(seconds=max(0, delay_seconds)))
    conn.execute("UPDATE leases SET requeued_at = ? WHERE id = ?", (now, lease["id"]))
    conn.execute(
        "UPDATE messages SET state = 'ready', available_at = ? WHERE id = ?",
        (available, lease["message_id"]),
    )
    conn.commit()
    return True


def reject(conn: sqlite3.Connection, claim_token: str) -> str:
    """Reject a delivery. Exhausted messages move to atlas.dlq."""
    lease = _lease(conn, claim_token)
    if lease is None:
        return "missing"
    queue = conn.execute("SELECT * FROM queues WHERE id = ?", (lease["queue_id"],)).fetchone()
    if queue is None or int(lease["attempts"]) >= int(queue["max_attempts"]):
        message = conn.execute(
            "SELECT * FROM messages WHERE id = ?", (lease["message_id"],)
        ).fetchone()
        if message is not None:
            _dead_letter(conn, message, lease["queue_id"], lease["id"])
            conn.commit()
        return "dead"
    requeue(conn, claim_token, delay_seconds=5)
    return "requeued"


def release_expired(conn: sqlite3.Connection) -> int:
    now = _now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        rows = conn.execute(
            "SELECT * FROM leases WHERE leased_until < ? AND acked_at IS NULL "
            "AND requeued_at IS NULL AND dead_lettered_at IS NULL",
            (now,),
        ).fetchall()
        for lease in rows:
            conn.execute(
                "UPDATE leases SET requeued_at = ? WHERE id = ?", (now, lease["id"])
            )
            conn.execute(
                "UPDATE messages SET state = 'ready', available_at = ? "
                "WHERE id = ? AND state = 'leased'",
                (now, lease["message_id"]),
            )
        conn.commit()
        return len(rows)
    except Exception:
        conn.rollback()
        raise


def queue_stats(conn: sqlite3.Connection) -> dict[str, dict[str, int]]:
    stats: dict[str, dict[str, int]] = {}
    for row in conn.execute("SELECT id, name FROM queues ORDER BY name"):
        stats[row["name"]] = {"ready": 0, "leased": 0, "dead": 0}
    for row in conn.execute(
        "SELECT json_extract(headers, '$.queueName') AS q, state, COUNT(*) AS n "
        "FROM messages GROUP BY q, state"
    ):
        if row["q"] in stats and row["state"] in ("ready", "leased", "dead"):
            stats[row["q"]][row["state"]] = int(row["n"])
    return stats


def lease_expiry_seconds(leased_until: str | None) -> float:
    dt = parse_iso(leased_until)
    if dt is None:
        return 0.0
    return max(0.0, (dt - utc_now()).total_seconds())
