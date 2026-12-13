"""Agent heartbeat resolution (read-only against app.db)."""

from __future__ import annotations

import sqlite3

from ..core.identity import normalize_ip, normalize_mac
from ..core.ids import new_ulid
from ..core.time import demo_now_iso
from ..core.validation import NETWORK_TYPES, SEGMENTS
from ..store import repository


def resolve_agent(conn: sqlite3.Connection, payload: dict, token: dict) -> dict:
    now = demo_now_iso(conn)
    interfaces = payload.get("interfaces") or []
    if not isinstance(interfaces, list):
        raise ValueError("interfaces must be a list")
    services = payload.get("services") or []
    if not isinstance(services, list):
        raise ValueError("services must be a list")

    device = None
    device_id = token.get("deviceId")
    if device_id:
        device = repository.row_dict(
            conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        )
    if device is None:
        for iface in interfaces:
            mac = normalize_mac(iface.get("mac")) if isinstance(iface, dict) else None
            if mac:
                device = repository.find_device_by_mac(conn, mac)
                if device:
                    break
    ops: list[dict] = []
    if device is None:
        new_id = new_ulid()
        hostname = (payload.get("hostname") or "agent").strip() or "agent"
        ops.append({"op": "create_device", "device": {
            "id": new_id, "name": hostname, "kind": "laptop",
            "notes": f"Agent · {payload.get('os') or 'unknown OS'}",
            "state": "unknown", "created_at": now,
        }})
        device_id_final = new_id
    else:
        device_id_final = device["id"]

    valid_interfaces = 0
    for iface in interfaces:
        if not isinstance(iface, dict):
            continue
        ip = normalize_ip(iface.get("ip"))
        if not ip:
            continue
        network_type = iface.get("networkType", "lan")
        if network_type not in NETWORK_TYPES:
            network_type = "lan"
        segment = iface.get("segment", "home")
        if segment not in SEGMENTS:
            segment = "home"
        mac = normalize_mac(iface.get("mac"))
        ops.append({"op": "upsert_interface", "deviceId": device_id_final, "interface": {
            "ip": ip, "mac": mac, "network_type": network_type, "segment": segment,
            "source": "agent", "confidence": 1.0, "last_seen": now,
        }})
        valid_interfaces += 1

    for svc in services:
        if not isinstance(svc, dict) or not svc.get("name"):
            continue
        try:
            local_port = int(svc.get("localPort"))
        except (TypeError, ValueError):
            continue
        if not (1 <= local_port <= 65535):
            continue
        ops.append({"op": "upsert_service", "deviceId": device_id_final, "service": {
            "name": str(svc["name"])[:120],
            "local_host": svc.get("localHost") or "127.0.0.1",
            "local_port": local_port,
            "protocol": svc.get("protocol") if svc.get("protocol") in ("tcp", "http") else "tcp",
            "health_path": svc.get("healthPath"),
        }})

    if token.get("collectorId"):
        ops.append({"op": "touch_collector", "collectorId": token["collectorId"],
                    "name": token.get("collectorName") or token["collectorId"],
                    "kind": "agent", "at": now})
    return {
        "ops": ops,
        "result": {
            "deviceId": device_id_final,
            "hostname": payload.get("hostname"),
            "interfaces": valid_interfaces,
            "services": len(services),
            "collectorId": token.get("collectorId"),
            "observedAt": now,
        },
    }
