"""Presence computation.

A device is online when its newest interface ``last_seen`` is at least
``now - 300s``. Devices without interfaces are ``unknown``. A device is
``intermittent`` when every fresh interface is ``cellular`` or ``ssh``.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from homelab_atlas.core.time import parse_iso

ONLINE_THRESHOLD_SECONDS = 300
FRESH_NETWORK_TYPES = {"cellular", "ssh"}


def newest_last_seen(interfaces: list[dict]) -> str | None:
    values = [i.get("lastSeen") or i.get("last_seen") for i in interfaces]
    values = [v for v in values if v]
    return max(values) if values else None


def compute_state(interfaces: list[dict], now: datetime) -> str:
    newest = newest_last_seen(interfaces)
    if newest is None:
        return "unknown"
    dt = parse_iso(newest)
    if dt is None:
        return "unknown"
    return "online" if (now - dt) <= timedelta(seconds=ONLINE_THRESHOLD_SECONDS) else "offline"


def is_intermittent(interfaces: list[dict], now: datetime) -> bool:
    fresh = []
    for iface in interfaces:
        dt = parse_iso(iface.get("lastSeen") or iface.get("last_seen"))
        if dt is None:
            continue
        if (now - dt) <= timedelta(seconds=ONLINE_THRESHOLD_SECONDS):
            fresh.append(iface.get("type") or iface.get("network_type"))
    if not fresh:
        return False
    return all(t in FRESH_NETWORK_TYPES for t in fresh)
