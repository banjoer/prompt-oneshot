"""Presence engine: online / offline / unknown with exactly one event per transition."""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from typing import Any

from .time import parse_iso, to_iso

ONLINE_THRESHOLD_S = 300
INTERMITTENT_TYPES = {"cellular", "ssh"}


def _new_state(newest: str | None, cutoff: str) -> str:
    if not newest:
        return "unknown"
    return "online" if newest >= cutoff else "offline"


def recompute(
    writer: sqlite3.Connection,
    now: str,
    threshold_s: int = ONLINE_THRESHOLD_S,
    device_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    cutoff = to_iso(parse_iso(now) - timedelta(seconds=threshold_s))
    params: list[Any] = []
    where = ""
    if device_ids:
        placeholders = ",".join("?" for _ in device_ids)
        where = f"WHERE d.id IN ({placeholders})"
        params.extend(device_ids)
    rows = writer.execute(
        "SELECT d.id, d.state, MAX(i.last_seen) AS newest FROM devices d "
        "LEFT JOIN interfaces i ON i.device_id = d.id "
        f"{where} GROUP BY d.id",
        params,
    ).fetchall()
    transitions: list[dict[str, Any]] = []
    for row in rows:
        newest = row["newest"]
        new_state = _new_state(newest, cutoff)
        old_state = row["state"]
        if new_state != old_state:
            writer.execute(
                "UPDATE devices SET state=?, updated_at=? WHERE id=?",
                (new_state, now, row["id"]),
            )
            if new_state in ("online", "offline"):
                writer.execute(
                    "INSERT INTO events(device_id, event_type, at, detail) VALUES (?,?,?,?)",
                    (
                        row["id"],
                        new_state,
                        now,
                        json.dumps(
                            {"from": old_state, "to": new_state, "newestInterfaceSeen": newest},
                            separators=(",", ":"),
                        ),
                    ),
                )
                transitions.append(
                    {"deviceId": row["id"], "from": old_state, "to": new_state, "at": now}
                )
    return transitions


def is_intermittent(device_state: str, interfaces: list[sqlite3.Row], cutoff: str) -> bool:
    if device_state != "online":
        return False
    fresh = [row for row in interfaces if row["last_seen"] >= cutoff]
    if not fresh:
        return False
    return all(row["network_type"] in INTERMITTENT_TYPES for row in fresh)
