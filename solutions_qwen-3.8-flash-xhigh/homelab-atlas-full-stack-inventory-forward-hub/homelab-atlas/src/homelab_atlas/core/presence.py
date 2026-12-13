"""Presence engine.

A device is online when its newest interface last_seen is at least
now - 300s (now includes the demo clock offset). Devices without any
interfaces are unknown. Exactly one events row is written per state
transition. Deriving `intermittent` is a read-time concern.
"""

from __future__ import annotations

import json
from datetime import timedelta

from homelab_atlas.core.time import iso, parse_iso, utc_now_ms
from homelab_atlas.store.db import transaction

ONLINE_THRESHOLD_S = 300


def _parse(value: str | None):
    return parse_iso(value)


def demo_now(conn) -> object:
    row = conn.execute("SELECT value FROM settings WHERE key = 'demo_clock_offset_s'").fetchone()
    offset = int(row[0]) if row and row[0] else 0
    return utc_now_ms() + timedelta(seconds=offset)


def threshold_seconds(conn) -> int:
    row = conn.execute("SELECT value FROM settings WHERE key = 'online_threshold_s'").fetchone()
    try:
        return int(row[0]) if row else ONLINE_THRESHOLD_S
    except (TypeError, ValueError):
        return ONLINE_THRESHOLD_S


def compute_device_state(interfaces: list[dict], now, threshold_s: int = ONLINE_THRESHOLD_S) -> str:
    latest = None
    for iface in interfaces:
        seen = _parse(iface.get("last_seen"))
        if seen is not None and (latest is None or seen > latest):
            latest = seen
    if latest is None:
        return "unknown"
    return "online" if (now - latest) <= timedelta(seconds=threshold_s) else "offline"


def is_intermittent(online: bool, interfaces: list[dict], now, threshold_s: int = ONLINE_THRESHOLD_S) -> bool:
    if not online:
        return False
    fresh = []
    for iface in interfaces:
        seen = _parse(iface.get("last_seen"))
        if seen is not None and (now - seen) <= timedelta(seconds=threshold_s):
            fresh.append(iface)
    if not fresh:
        return False
    return all(iface.get("network_type") in ("cellular", "ssh") for iface in fresh)


def recompute_presence(conn, *, touched: list[str] | None = None) -> list[dict]:
    """Recompute every device's state and write only real transitions.

    Returns the list of transitions written.
    """
    now = demo_now(conn)
    threshold = threshold_seconds(conn)
    rows = conn.execute(
        "SELECT id, name, state FROM devices ORDER BY id"
    ).fetchall()
    ifaces = conn.execute(
        "SELECT device_id, id, ip, mac, network_type, segment, source, confidence,"
        " first_seen, last_seen FROM interfaces"
    ).fetchall()
    by_device: dict[str, list[dict]] = {}
    for iface in ifaces:
        by_device.setdefault(iface["device_id"], []).append(dict(iface))

    transitions: list[dict] = []
    for device in rows:
        ifaces_for = by_device.get(device["id"], [])
        desired = compute_device_state(ifaces_for, now, threshold)
        if desired == device["state"]:
            continue
        detail = {
            "from": device["state"],
            "to": desired,
            "reason": "presence_recompute",
            "interfaces": [i["ip"] for i in ifaces_for],
        }
        with transaction(conn):
            conn.execute(
                "UPDATE devices SET state = ?, updated_at = ? WHERE id = ?",
                (desired, iso(now), device["id"]),
            )
            if desired in ("online", "offline"):
                conn.execute(
                    "INSERT INTO events(device_id, event_type, at, detail) VALUES(?, ?, ?, ?)",
                    (device["id"], desired, iso(now), json.dumps(detail)),
                )
        transitions.append({"deviceId": device["id"], "from": device["state"], "to": desired})
    return transitions
