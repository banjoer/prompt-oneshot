"""Normalize an agent heartbeat into apply work."""

from __future__ import annotations

import sqlite3

from homelab_atlas.core.identity import network_type_for_source, normalize_mac
from homelab_atlas.core.time import iso
from homelab_atlas.store.repository import demo_offset, now_dt


def normalize_agent(
    conn: sqlite3.Connection,
    payload: dict,
    *,
    command_id: str,
    device_id: str,
    collector_id: str,
) -> dict:
    now_iso = iso(now_dt(conn))
    device = conn.execute("SELECT id, name, kind FROM devices WHERE id = ?", (device_id,)).fetchone()
    interfaces = []
    for iface in payload.get("interfaces", []):
        ip = str(iface.get("ip", "")).strip()
        if not ip:
            continue
        interfaces.append(
            {
                "deviceId": device_id,
                "ip": ip,
                "mac": normalize_mac(iface.get("mac")),
                "networkType": network_type_for_source("agent", iface.get("networkType")),
                "segment": iface.get("segment") if iface.get("segment") in {"home", "vps", "other"} else "home",
                "source": "agent",
                "confidence": 1.0,
                "lastSeen": now_iso,
            }
        )
    services = []
    for svc in payload.get("services", []):
        try:
            port = int(svc.get("localPort"))
        except (TypeError, ValueError):
            continue
        services.append(
            {
                "deviceId": device_id,
                "name": str(svc.get("name") or "service"),
                "localHost": svc.get("localHost") or "127.0.0.1",
                "localPort": port,
                "protocol": svc.get("protocol") or "tcp",
                "healthPath": svc.get("healthPath"),
            }
        )
    return {
        "commandId": command_id,
        "source": "agent",
        "devices": [
            {
                "id": device_id,
                "name": device["name"] if device else payload.get("hostname") or device_id,
                "kind": device["kind"] if device else "laptop",
                "notes": "",
                "at": now_iso,
            }
        ],
        "interfaces": interfaces,
        "services": services,
        "collector": {
            "id": collector_id,
            "name": "MacBook agent",
            "kind": "agent",
            "intervalS": 60,
            "lastSeenAt": now_iso,
            "lastError": None,
        },
    }
