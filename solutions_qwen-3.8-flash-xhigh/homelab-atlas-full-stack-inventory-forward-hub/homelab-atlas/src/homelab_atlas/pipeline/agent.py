"""Agent heartbeat normalization and application."""

from __future__ import annotations

from homelab_atlas.core.identity import normalize_mac
from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import parse_iso, utc_now_ms
from homelab_atlas.store import repository

VALID_TYPES = {"lan", "wifi", "cellular", "ssh", "public", "loopback"}
VALID_SEGMENTS = {"home", "vps", "other"}


def normalize_agent(body: dict) -> dict:
    interfaces = []
    for item in body.get("interfaces") or []:
        ip = str(item.get("ip") or "").strip()
        if not ip:
            continue
        ntype = str(item.get("networkType") or "lan").lower()
        segment = str(item.get("segment") or "home").lower()
        interfaces.append(
            {
                "name": item.get("name") or "",
                "ip": ip,
                "mac": normalize_mac(item.get("mac")),
                "networkType": ntype if ntype in VALID_TYPES else "lan",
                "segment": segment if segment in VALID_SEGMENTS else "home",
            }
        )
    services = []
    for item in body.get("services") or []:
        try:
            port = int(item.get("localPort"))
        except (TypeError, ValueError):
            continue
        services.append(
            {
                "name": str(item.get("name") or "service"),
                "localHost": str(item.get("localHost") or "127.0.0.1"),
                "localPort": port,
                "protocol": str(item.get("protocol") or "tcp"),
                "healthPath": item.get("healthPath"),
            }
        )
    return {
        "hostname": str(body.get("hostname") or "agent"),
        "os": body.get("os"),
        "uptimeSeconds": body.get("uptimeSeconds"),
        "interfaces": interfaces,
        "services": services,
    }


def _find_device(conn, work: dict, token_device_id: str | None, now):
    for iface in work["interfaces"]:
        if not iface["mac"]:
            continue
        row = conn.execute(
            "SELECT device_id FROM interfaces WHERE mac = ? ORDER BY last_seen DESC LIMIT 1",
            (iface["mac"],),
        ).fetchone()
        if row is not None:
            return repository.get_device(conn, row["device_id"])
    if token_device_id:
        device = repository.get_device(conn, token_device_id)
        if device is not None:
            return device
    for iface in work["interfaces"]:
        rows = conn.execute(
            "SELECT device_id, last_seen FROM interfaces WHERE ip = ? AND segment = ?"
            " ORDER BY last_seen DESC",
            (iface["ip"], iface["segment"]),
        ).fetchall()
        for row in rows:
            seen = parse_iso(row["last_seen"])
            if seen is not None and (now - seen).total_seconds() <= 24 * 3600:
                return repository.get_device(conn, row["device_id"])
    return None


def apply_agent(conn, work: dict, *, received_at: str, token_device_id: str | None) -> dict:
    device = _find_device(conn, work, token_device_id, parse_iso(received_at) or utc_now_ms())
    created = False
    if device is None:
        device_id = new_ulid()
        conn.execute(
            "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at)"
            " VALUES(?, ?, 'laptop', ?, 0, 'unknown', ?, ?)",
            (
                device_id,
                work["hostname"],
                f"Registered by agent heartbeat{f' · {work['os']}' if work.get('os') else ''}",
                received_at,
                received_at,
            ),
        )
        created = True
    else:
        device_id = device["id"]

    for iface in work["interfaces"]:
        existing = conn.execute(
            "SELECT id FROM interfaces WHERE device_id = ? AND ip = ? AND network_type = ?",
            (device_id, iface["ip"], iface["networkType"]),
        ).fetchone()
        if existing is not None:
            conn.execute(
                "UPDATE interfaces SET mac = COALESCE(?, mac), last_seen = ?, source = 'agent',"
                " confidence = 1.0, segment = ? WHERE id = ?",
                (iface["mac"], received_at, iface["segment"], existing["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source,"
                " confidence, first_seen, last_seen) VALUES(?, ?, ?, ?, ?, ?, 'agent', 1.0, ?, ?)",
                (
                    new_ulid(),
                    device_id,
                    iface["mac"],
                    iface["ip"],
                    iface["networkType"],
                    iface["segment"],
                    received_at,
                    received_at,
                ),
            )

    for service in work["services"]:
        conn.execute(
            "INSERT INTO services(id, device_id, name, local_host, local_port, vps_port,"
            " protocol, health_path, enabled, created_at, updated_at)"
            " VALUES(?, ?, ?, ?, ?, NULL, ?, ?, 1, ?, ?)"
            " ON CONFLICT(device_id, name, local_port) DO UPDATE SET"
            " local_host = excluded.local_host, protocol = excluded.protocol,"
            " health_path = excluded.health_path, enabled = 1, updated_at = excluded.updated_at",
            (
                new_ulid(),
                device_id,
                service["name"],
                service["localHost"],
                service["localPort"],
                service["protocol"],
                service["healthPath"],
                received_at,
                received_at,
            ),
        )

    conn.execute(
        "UPDATE devices SET updated_at = ? WHERE id = ?", (received_at, device_id)
    )
    conn.execute(
        "UPDATE collectors SET last_seen_at = ?, last_error = NULL WHERE id = 'macbook-agent'",
        (received_at,),
    )
    return {
        "hostname": work["hostname"],
        "deviceId": device_id,
        "created": created,
        "interfaces": len(work["interfaces"]),
        "services": len(work["services"]),
        "touchedDeviceIds": [device_id],
    }
