"""Normalize a home-collector scan into apply work.

The ingest seat only reads app.db. It resolves identities, decides whether a
sighting is an exact MAC match, a token/forward mapping, a recent IP match or
a brand-new unknown device, then publishes one normalized job.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from homelab_atlas.core.ids import new_id
from homelab_atlas.core.identity import (
    device_name_for_vendor,
    network_type_for_source,
    normalize_mac,
    shelly_name,
    shelly_notes,
)
from homelab_atlas.core.time import iso, parse_iso, utc_now
from homelab_atlas.store.repository import demo_offset


def _recent_cutoff(now_iso: str) -> str:
    dt = parse_iso(now_iso)
    return iso((dt or utc_now()) - timedelta(hours=24))


def _by_mac(conn: sqlite3.Connection, mac: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT i.device_id, d.name, d.kind FROM interfaces i JOIN devices d ON d.id = i.device_id "
        "WHERE i.mac = ? ORDER BY i.last_seen DESC LIMIT 1",
        (mac,),
    ).fetchone()


def _by_forward(conn: sqlite3.Connection, ip: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT f.device_id, d.name, d.kind FROM listeners l "
        "JOIN ssh_sessions s ON s.id = l.session_id "
        "JOIN forwards f ON f.bind_addr = l.bind_addr AND f.bind_port = l.port "
        "JOIN devices d ON d.id = f.device_id "
        "WHERE s.source_ip = ? ORDER BY f.updated_at DESC LIMIT 1",
        (ip,),
    ).fetchone()


def _by_recent_ip(conn: sqlite3.Connection, ip: str, segment: str, cutoff: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT i.device_id, d.name, d.kind FROM interfaces i JOIN devices d ON d.id = i.device_id "
        "WHERE i.ip = ? AND i.segment = ? AND i.last_seen >= ? "
        "ORDER BY i.last_seen DESC LIMIT 1",
        (ip, segment, cutoff),
    ).fetchone()


def normalize_scan(conn: sqlite3.Connection, payload: dict, *, command_id: str, collector_id: str) -> dict:
    offset = demo_offset(conn)
    now = utc_now() + timedelta(seconds=offset)
    now_iso = iso(now)
    cutoff = _recent_cutoff(now_iso)
    devices: dict[str, dict] = {}
    interfaces: list[dict] = []

    for host in payload.get("hosts", []):
        ip = str(host.get("ip", "")).strip()
        if not ip:
            continue
        mac = normalize_mac(host.get("mac"))
        shelly = host.get("shelly") if isinstance(host.get("shelly"), dict) else None
        sources = [s for s in (host.get("sources") or []) if isinstance(s, str)]
        source = "shelly" if shelly else ("arp" if "arp" in sources else (sources[0] if sources else "arp"))
        segment = "home"
        network_type = "wifi" if shelly else network_type_for_source(source)

        matched = _by_mac(conn, mac) if mac else None
        confidence = 1.0
        if matched is None:
            matched = _by_forward(conn, ip)
        if matched is None:
            matched = _by_recent_ip(conn, ip, segment, cutoff)
            if matched is not None:
                confidence = 0.6

        if matched is not None:
            device_id = matched["device_id"]
            devices[device_id] = {
                "id": device_id,
                "name": matched["name"],
                "kind": "shelly" if shelly else matched["kind"],
                "notes": shelly_notes(shelly) if shelly else "",
                "at": now_iso,
            }
        else:
            device_id = new_id("dev")
            kind = "shelly" if shelly else "unknown"
            name = shelly_name(shelly) if shelly else device_name_for_vendor(host.get("vendor"), ip)
            notes = (
                shelly_notes(shelly)
                if shelly
                else f"Discovered by {collector_id} collector"
            )
            devices[device_id] = {
                "id": device_id,
                "name": name,
                "kind": kind,
                "notes": notes,
                "at": now_iso,
            }
        interfaces.append(
            {
                "deviceId": device_id,
                "ip": ip,
                "mac": mac,
                "networkType": network_type,
                "segment": segment,
                "source": source,
                "confidence": confidence,
                "lastSeen": now_iso,
            }
        )

    return {
        "commandId": command_id,
        "source": "scan",
        "devices": list(devices.values()),
        "interfaces": interfaces,
        "services": [],
        "collector": {
            "id": collector_id,
            "name": "home",
            "kind": "collector",
            "intervalS": 60,
            "lastSeenAt": now_iso,
            "lastError": None,
        },
    }
