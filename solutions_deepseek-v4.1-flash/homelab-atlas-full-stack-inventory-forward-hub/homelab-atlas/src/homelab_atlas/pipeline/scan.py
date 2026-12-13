"""Home collector scan resolution (read-only against app.db)."""

from __future__ import annotations

import sqlite3

from ..core.identity import normalize_ip, normalize_mac, shelly_name, shelly_notes
from ..core.ids import new_ulid
from ..core.time import demo_now_iso
from ..store import repository


def resolve_scan(conn: sqlite3.Connection, payload: dict,
                 collector_id: str = "home") -> dict:
    now = demo_now_iso(conn)
    hosts = payload.get("hosts") or []
    if not isinstance(hosts, list):
        raise ValueError("hosts must be a list")
    ops: list[dict] = []
    created: list[dict] = []
    updated: list[str] = []
    seen_ids: set[str] = set()

    for host in hosts:
        if not isinstance(host, dict):
            continue
        ip = normalize_ip(host.get("ip"))
        if not ip:
            continue
        mac = normalize_mac(host.get("mac"))
        vendor = (host.get("vendor") or "").strip() or None
        shelly = host.get("shelly") if isinstance(host.get("shelly"), dict) else None
        sources = host.get("sources") if isinstance(host.get("sources"), list) else []
        source = "shelly" if shelly else ("arp" if "arp" in sources else
                                         "icmp" if "icmp" in sources else "arp")
        iface_type = "wifi" if shelly else "lan"
        segment = "home"

        device = repository.find_device_by_mac(conn, mac) if mac else None
        confidence = 1.0
        matched_by = "mac" if device else None
        if device is None:
            recent = repository.find_recent_ip(conn, ip, segment, now)
            if recent is not None:
                device = repository.row_dict(
                    conn.execute("SELECT * FROM devices WHERE id = ?",
                                 (recent["device_id"],)).fetchone()
                )
                confidence = 0.6
                matched_by = "ip"
        if device is None:
            device_id = new_ulid()
            if shelly:
                model = shelly.get("model")
                name = shelly_name(model)
                kind = "shelly"
                notes = shelly_notes(shelly.get("gen"), model, shelly.get("fw"))
            else:
                name = vendor or ip
                kind = "unknown"
                notes = f"Unclaimed sighting · vendor {vendor}" if vendor else "Unclaimed sighting"
            ops.append({"op": "create_device", "device": {
                "id": device_id, "name": name, "kind": kind, "notes": notes,
                "state": "unknown", "created_at": now,
            }})
            device_id_final = device_id
            created.append({"id": device_id, "name": name, "kind": kind, "ip": ip,
                            "shelly": bool(shelly)})
            matched_by = "new"
        else:
            device_id_final = device["id"]
            if shelly:
                model = shelly.get("model")
                changes = {
                    "kind": "shelly",
                    "notes": shelly_notes(shelly.get("gen"), model, shelly.get("fw")),
                }
                if device["kind"] == "unknown" and device["name"] in (ip, vendor or ""):
                    changes["name"] = shelly_name(model)
                ops.append({"op": "update_device", "deviceId": device_id_final,
                            "changes": changes})
            if device["id"] not in seen_ids:
                updated.append(device["id"])
        seen_ids.add(device_id_final)
        ops.append({"op": "upsert_interface", "deviceId": device_id_final, "interface": {
            "ip": ip, "mac": mac, "network_type": iface_type, "segment": segment,
            "source": source, "confidence": confidence, "last_seen": now,
        }})

    ops.append({"op": "touch_collector", "collectorId": collector_id,
                "name": collector_id.title(), "kind": "collector", "at": now})
    return {
        "ops": ops,
        "result": {
            "collectorId": collector_id,
            "hosts": len(hosts),
            "createdDevices": created,
            "updatedDeviceIds": updated,
            "scannedAt": now,
        },
    }
