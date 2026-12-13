"""Presence computation.

A device is online when its newest interface last_seen is within the
threshold; offline otherwise; unknown when it has no interfaces at all.
"""

from __future__ import annotations

from ..core.time import parse_iso


def compute_state(interfaces: list[dict], now_iso: str, threshold_s: int = 300) -> str:
    if not interfaces:
        return "unknown"
    newest = max(parse_iso(i["last_seen"]).timestamp() for i in interfaces)
    cutoff = parse_iso(now_iso).timestamp() - threshold_s
    return "online" if newest >= cutoff else "offline"


def online_threshold(conn) -> int:
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'online_threshold_s'"
    ).fetchone()
    if row:
        try:
            return int(row[0])
        except ValueError:
            pass
    return 300
