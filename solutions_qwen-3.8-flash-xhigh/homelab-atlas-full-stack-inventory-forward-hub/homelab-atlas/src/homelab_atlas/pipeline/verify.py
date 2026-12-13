"""Forward verification: status always comes from observed listeners."""

from __future__ import annotations

import json

from homelab_atlas.core.forwards import compute_status
from homelab_atlas.core.time import iso
from homelab_atlas.store import repository


class CommandProblem(RuntimeError):
    def __init__(self, code: str, detail: str, status: int = 400):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status = status


def get_forward(conn, forward_id: str):
    row = conn.execute("SELECT * FROM forwards WHERE id = ?", (forward_id,)).fetchone()
    if row is None:
        raise CommandProblem("not_found", f"forward {forward_id} does not exist", 404)
    return row


def verify_forward(conn, forward_id: str, *, actor: str = "system", reason: str = "verify") -> dict:
    row = get_forward(conn, forward_id)
    now = repository.demo_now(conn)
    listener = conn.execute(
        "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?",
        (row["bind_addr"], row["bind_port"]),
    ).fetchone()
    status = compute_status(
        desired_state=row["desired_state"],
        last_verified_at=row["last_verified_at"],
        created_at=row["created_at"],
        has_listener=listener is not None,
        enabled=bool(row["enabled"]),
        now=now,
    )
    now_iso = iso(now)
    conn.execute(
        "UPDATE forwards SET last_verified_at = ?, updated_at = ? WHERE id = ?",
        (now_iso, now_iso, forward_id),
    )
    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES(?, 'forward_verified', ?, ?)",
        (
            row["device_id"],
            now_iso,
            json.dumps(
                {
                    "forwardId": forward_id,
                    "status": status,
                    "bindAddr": row["bind_addr"],
                    "bindPort": row["bind_port"],
                    "listener": bool(listener),
                    "reason": reason,
                    "actor": actor,
                }
            ),
        ),
    )
    return {
        "forwardId": forward_id,
        "status": status,
        "hasListener": listener is not None,
        "lastVerifiedAt": now_iso,
    }


def revalidate_port(conn, bind_addr: str, port: int, *, actor: str = "system", reason: str = "listener") -> list[str]:
    rows = conn.execute(
        "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?", (bind_addr, port)
    ).fetchall()
    return [verify_forward(conn, row["id"], actor=actor, reason=reason)["status"] for row in rows]
