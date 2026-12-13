"""Home LAN scan normalization and identity resolution."""

from __future__ import annotations

import json

from homelab_atlas.core.identity import (
    normalize_mac,
    notes_for_shelly,
    shelly_display_name,
    unknown_name,
)
from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import parse_iso, utc_now_ms
from homelab_atlas.store import repository


def normalize_scan(body: dict) -> dict:
    hosts = []
    for host in body.get("hosts") or []:
        ip = str(host.get("ip") or "").strip()
        if not ip:
            continue
        sources = [str(s).lower() for s in (host.get("sources") or [])]
        shelly = host.get("shelly") if isinstance(host.get("shelly"), dict) else None
        hosts.append(
            {
                "ip": ip,
                "mac": normalize_mac(host.get("mac")),
                "vendor": (str(host.get("vendor") or "").strip() or None),
                "sources": sources or ["arp"],
                "shelly": shelly,
            }
        )
    return {
        "collectorId": str(body.get("collectorId") or "home"),
        "subnet": body.get("subnet") or "192.168.1.0/24",
        "hosts": hosts,
    }


def _source_for(host: dict) -> str:
    if "shelly" in host["sources"]:
        return "shelly"
    if "icmp" in host["sources"] and "arp" not in host["sources"]:
        return "icmp"
    return "arp"


def _network_type_for(host: dict) -> str:
    return "wifi" if "shelly" in host["sources"] else "lan"


def _find_by_mac(conn, mac: str | None):
    if not mac:
        return None
    row = conn.execute(
        "SELECT device_id FROM interfaces WHERE mac = ? ORDER BY last_seen DESC LIMIT 1",
        (mac,),
    ).fetchone()
    if row is None:
        return None
    return repository.get_device(conn, row["device_id"])


def _find_by_recent_ip(conn, ip: str, segment: str, now):
    rows = conn.execute(
        "SELECT device_id, last_seen FROM interfaces WHERE ip = ? AND segment = ?"
        " ORDER BY last_seen DESC",
        (ip, segment),
    ).fetchall()
    for row in rows:
        seen = parse_iso(row["last_seen"])
        if seen is not None and (now - seen).total_seconds() <= 24 * 3600:
            return repository.get_device(conn, row["device_id"])
    return None


def _upsert_interface(conn, *, device_id, host, confidence, now_iso, segment="home") -> bool:
    mac = host["mac"]
    network_type = _network_type_for(host)
    existing = conn.execute(
        "SELECT id, confidence FROM interfaces WHERE device_id = ? AND ip = ? AND network_type = ?",
        (device_id, host["ip"], network_type),
    ).fetchone()
    if existing is not None:
        conn.execute(
            "UPDATE interfaces SET mac = COALESCE(?, mac), last_seen = ?, source = ?,"
            " confidence = MIN(confidence, ?) WHERE id = ?",
            (mac, now_iso, _source_for(host), confidence, existing["id"]),
        )
        return False
    if mac:
        by_mac = conn.execute(
            "SELECT id FROM interfaces WHERE device_id = ? AND mac = ? LIMIT 1", (device_id, mac)
        ).fetchone()
        if by_mac is not None:
            conn.execute(
                "UPDATE interfaces SET ip = ?, last_seen = ?, confidence = MIN(confidence, ?)"
                " WHERE id = ?",
                (host["ip"], now_iso, confidence, by_mac["id"]),
            )
            return False
    conn.execute(
        "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source,"
        " confidence, first_seen, last_seen) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            new_ulid(),
            device_id,
            mac,
            host["ip"],
            network_type,
            segment,
            _source_for(host),
            confidence,
            now_iso,
            now_iso,
        ),
    )
    return True


def _create_unknown(conn, host, now_iso) -> str:
    device_id = new_ulid()
    if host.get("shelly"):
        model = host["shelly"].get("model")
        name = shelly_display_name(model)
        kind = "shelly"
        notes = notes_for_shelly("", host["shelly"])
        confidence = 1.0
    else:
        name = unknown_name(host.get("vendor"), host["ip"])
        kind = "unknown"
        notes = "First seen by the home collector; needs review"
        confidence = 0.6
    conn.execute(
        "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at)"
        " VALUES(?, ?, ?, ?, 0, 'unknown', ?, ?)",
        (device_id, name, kind, notes, now_iso, now_iso),
    )
    _upsert_interface(conn, device_id=device_id, host=host, confidence=confidence, now_iso=now_iso)
    return device_id


def apply_scan(conn, work: dict, *, received_at: str) -> dict:
    now = parse_iso(received_at) or utc_now_ms()
    created = 0
    updated = 0
    touched: list[str] = []
    names: list[str] = []
    for host in work["hosts"]:
        device = _find_by_mac(conn, host["mac"])
        confidence = 1.0
        if device is not None:
            device_id = device["id"]
        else:
            device = _find_by_recent_ip(conn, host["ip"], "home", now)
            if device is not None:
                device_id = device["id"]
                confidence = 0.6
            else:
                device_id = _create_unknown(conn, host, received_at)
                created += 1
                touched.append(device_id)
                row = repository.get_device(conn, device_id)
                names.append(row["name"])
                continue

        before = repository.get_device(conn, device_id)
        _upsert_interface(
            conn, device_id=device_id, host=host, confidence=confidence, now_iso=received_at
        )
        updates = ["updated_at = ?"]
        params: list = [received_at]
        if host.get("shelly"):
            if before["kind"] != "shelly":
                updates.append("kind = 'shelly'")
            notes = notes_for_shelly(before["notes"], host["shelly"])
            if notes != before["notes"]:
                updates.append("notes = ?")
                params.append(notes)
        conn.execute(
            f"UPDATE devices SET {', '.join(updates)} WHERE id = ?", (*params, device_id)
        )
        if device_id not in touched:
            touched.append(device_id)
        updated += 1

    collector_id = work.get("collectorId") or "home"
    collector = conn.execute("SELECT id FROM collectors WHERE id = ?", (collector_id,)).fetchone()
    if collector is not None:
        conn.execute(
            "UPDATE collectors SET last_seen_at = ?, last_error = NULL WHERE id = ?",
            (received_at, collector_id),
        )

    return {
        "collectorId": collector_id,
        "hosts": len(work["hosts"]),
        "createdDevices": created,
        "updatedDevices": updated,
        "touchedDeviceIds": touched,
        "createdNames": names,
    }
