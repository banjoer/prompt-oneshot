"""Identity resolution and sighting application.

Resolution order for every sighting:
1. exact normalized MAC match
2. explicit device / ingest-token / declared-forward mapping
3. recent IP + segment match within 24 hours (confidence 0.6, flagged review)
4. create a new unknown device named after the vendor or the IP
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from ..core.ids import new_ulid
from ..core.time import parse_iso, to_iso
from datetime import timedelta

VALID_NETWORK_TYPES = {"lan", "wifi", "cellular", "ssh", "public", "loopback"}
VALID_SEGMENTS = {"home", "vps", "other"}
VALID_SOURCES = {"arp", "icmp", "agent", "ssh", "shelly", "self", "manual"}
KIND_SET = {"phone", "printer", "laptop", "server", "vps", "shelly", "iot", "other", "unknown"}

_MAC_RE = re.compile(r"[^0-9a-f]")


def normalize_mac(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = _MAC_RE.sub("", value.lower())
    if len(cleaned) != 12:
        return None
    return ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))


def _network_type(raw: str | None, sources: list[str], shelly: dict | None, segment: str) -> str:
    if raw and raw in VALID_NETWORK_TYPES:
        return raw
    if shelly:
        return "wifi"
    if "ssh" in sources:
        return "ssh"
    if segment == "vps":
        return "ssh"
    if "shelly" in sources:
        return "wifi"
    return "lan"


def _source(raw_sources: list[str], shelly: dict | None, fallback: str = "arp") -> str:
    if shelly and "shelly" in raw_sources:
        return "shelly"
    for candidate in ("shelly", "ssh", "arp", "icmp", "agent", "manual"):
        if candidate in raw_sources and candidate in VALID_SOURCES:
            return candidate
    return fallback if fallback in VALID_SOURCES else "arp"


@dataclass
class PlanContext:
    now: str
    collector_id: str | None = None
    device_id: str | None = None
    forward_id: str | None = None
    scan_label: str = "home scan"
    token_id: str | None = None


@dataclass
class HostPlan:
    device_id: str
    action: str  # attach | create
    interfaces: list[dict[str, Any]] = field(default_factory=list)
    services: list[dict[str, Any]] = field(default_factory=list)
    create: dict[str, Any] | None = None
    needs_review: bool = False


def _device_for_mac(reader: sqlite3.Connection, mac: str) -> str | None:
    row = reader.execute(
        "SELECT device_id FROM interfaces WHERE mac=? ORDER BY last_seen DESC LIMIT 1", (mac,)
    ).fetchone()
    return row["device_id"] if row else None


def _device_for_recent_ip(
    reader: sqlite3.Connection, ip: str, segment: str, now: str
) -> str | None:
    cutoff = to_iso(parse_iso(now) - timedelta(hours=24))
    row = reader.execute(
        "SELECT device_id FROM interfaces WHERE ip=? AND segment=? AND last_seen >= ? "
        "ORDER BY last_seen DESC LIMIT 1",
        (ip, segment, cutoff),
    ).fetchone()
    return row["device_id"] if row else None


def _device_for_forward(reader: sqlite3.Connection, forward_id: str) -> str | None:
    row = reader.execute("SELECT device_id FROM forwards WHERE id=?", (forward_id,)).fetchone()
    return row["device_id"] if row else None


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if value:
        return [str(value)]
    return []


def resolve_host(
    reader: sqlite3.Connection,
    host: dict[str, Any],
    context: PlanContext,
    *,
    token_device_id: str | None = None,
    explicit_forward_id: str | None = None,
) -> HostPlan:
    now = context.now
    ip = str(host.get("ip") or "").strip()
    mac = normalize_mac(host.get("mac"))
    sources = _as_list(host.get("sources"))
    if not sources:
        if host.get("networkType") == "agent":
            sources = ["agent"]
        elif mac:
            sources = ["arp"]
    shelly = host.get("shelly") if isinstance(host.get("shelly"), dict) else None
    segment_raw = str(host.get("segment") or "home")
    segment = segment_raw if segment_raw in VALID_SEGMENTS else "home"
    advertised_name = str(host.get("hostname") or "").strip() or None
    vendor = str(host.get("vendor") or "").strip() or None
    network_type = _network_type(host.get("networkType"), sources, shelly, segment)
    source = _source(sources, shelly, fallback="agent" if host.get("networkType") == "agent" else "arp")

    device_id: str | None = None
    action = "attach"
    confidence = 1.0
    needs_review = False

    if mac:
        device_id = _device_for_mac(reader, mac)
    if device_id is None:
        declared = host.get("deviceId") or context.device_id or token_device_id
        if declared:
            row = reader.execute("SELECT id FROM devices WHERE id=?", (declared,)).fetchone()
            if row:
                device_id = row["id"]
    if device_id is None:
        forward_id = host.get("forwardId") or context.forward_id or explicit_forward_id
        if forward_id:
            device_id = _device_for_forward(reader, str(forward_id))
    if device_id is None:
        device_id = _device_for_recent_ip(reader, ip, segment, now)
        if device_id:
            confidence = 0.6
            needs_review = True

    interfaces = [
        {
            "ip": ip,
            "mac": mac,
            "networkType": network_type,
            "segment": segment,
            "source": source,
            "confidence": confidence,
            "firstSeen": now,
            "lastSeen": now,
            "id": new_ulid(),
        }
    ]
    services: list[dict[str, Any]] = []
    for raw in host.get("services") or []:
        if not isinstance(raw, dict):
            continue
        try:
            local_port = int(raw.get("localPort") or 0)
        except (TypeError, ValueError):
            continue
        if not (1 <= local_port <= 65535):
            continue
        name = str(raw.get("name") or "").strip()
        if not name:
            continue
        services.append(
            {
                "id": new_ulid(),
                "name": name,
                "localHost": str(raw.get("localHost") or "127.0.0.1"),
                "localPort": local_port,
                "vpsPort": raw.get("vpsPort"),
                "protocol": str(raw.get("protocol") or "tcp"),
                "healthPath": raw.get("healthPath"),
                "enabled": 1,
            }
        )

    if device_id is None:
        device_id = new_ulid()
        action = "create"
        if shelly:
            model = str(shelly.get("model") or "Shelly")
            name = f"Shelly · {model}"
            kind = "shelly"
            notes = f"Gen{int(shelly.get('gen') or 2)} · {model} · fw {shelly.get('fw') or 'unknown'}"
        elif vendor:
            name = vendor
            kind = "unknown"
            notes = f"Discovered by {context.scan_label} · vendor {vendor} · unclaimed"
            needs_review = True
        elif advertised_name:
            name = advertised_name
            kind = "unknown"
            notes = f"Discovered by {context.scan_label} · unclaimed"
            needs_review = True
        else:
            name = ip
            kind = "unknown"
            notes = f"Discovered by {context.scan_label} · unclaimed"
            needs_review = True
        create = {
            "id": device_id,
            "name": name,
            "kind": kind if kind in KIND_SET else "unknown",
            "notes": notes,
            "state": "unknown",
            "createdAt": now,
            "updatedAt": now,
        }
    else:
        create = None
        if needs_review is False and confidence < 1.0:
            needs_review = True

    return HostPlan(
        device_id=device_id,
        action=action,
        interfaces=interfaces,
        services=services,
        create=create,
        needs_review=needs_review,
    )


def build_scan_plan(
    reader: sqlite3.Connection,
    payload: dict[str, Any],
    now: str,
    *,
    token_id: str | None = None,
    token_device_id: str | None = None,
) -> dict[str, Any]:
    collector_id = str(payload.get("collectorId") or token_id or "home")
    context = PlanContext(
        now=now,
        collector_id=collector_id,
        device_id=payload.get("deviceId"),
        forward_id=payload.get("forwardId"),
        scan_label="home scan",
        token_id=token_id,
    )
    hosts: list[HostPlan] = []
    for raw in payload.get("hosts") or []:
        if not isinstance(raw, dict) or not raw.get("ip"):
            continue
        hosts.append(
            resolve_host(
                reader,
                raw,
                context,
                token_device_id=token_device_id,
                explicit_forward_id=payload.get("forwardId"),
            )
        )
    return {
        "kind": "scan",
        "collectorId": collector_id,
        "subnet": payload.get("subnet"),
        "at": now,
        "hosts": [_plan_to_json(item) for item in hosts],
        "touched": [item.device_id for item in hosts],
    }


def build_agent_plan(
    reader: sqlite3.Connection,
    payload: dict[str, Any],
    now: str,
    *,
    token_id: str | None = None,
    token_device_id: str | None = None,
) -> dict[str, Any]:
    context = PlanContext(
        now=now,
        collector_id=token_id,
        device_id=payload.get("deviceId") or token_device_id,
        scan_label="agent heartbeat",
        token_id=token_id,
    )
    host = {
        "ip": None,
        "hostname": payload.get("hostname"),
        "interfaces": payload.get("interfaces") or [],
        "services": payload.get("services") or [],
    }
    interfaces_payload = payload.get("interfaces") or []
    first_ip = None
    for item in interfaces_payload:
        if isinstance(item, dict) and item.get("ip"):
            first_ip = str(item["ip"])
            break
    host["ip"] = first_ip or "127.0.0.1"
    host["networkType"] = "agent"
    plan = resolve_host(
        reader,
        host,
        context,
        token_device_id=token_device_id or payload.get("deviceId"),
    )
    # Replace the single synthetic interface with all advertised interfaces.
    interfaces: list[dict[str, Any]] = []
    for raw in interfaces_payload:
        if not isinstance(raw, dict) or not raw.get("ip"):
            continue
        segment = str(raw.get("segment") or "home")
        if segment not in VALID_SEGMENTS:
            segment = "home"
        network_type = str(raw.get("networkType") or "lan")
        if network_type not in VALID_NETWORK_TYPES:
            network_type = "lan"
        interfaces.append(
            {
                "id": new_ulid(),
                "ip": str(raw["ip"]),
                "mac": normalize_mac(raw.get("mac")),
                "networkType": network_type,
                "segment": segment,
                "source": "agent",
                "confidence": 1.0,
                "firstSeen": now,
                "lastSeen": now,
            }
        )
    if interfaces:
        plan.interfaces = interfaces
    services: list[dict[str, Any]] = []
    for raw in payload.get("services") or []:
        if not isinstance(raw, dict):
            continue
        try:
            local_port = int(raw.get("localPort") or 0)
        except (TypeError, ValueError):
            continue
        name = str(raw.get("name") or "").strip()
        if not name or not (1 <= local_port <= 65535):
            continue
        services.append(
            {
                "id": new_ulid(),
                "name": name,
                "localHost": str(raw.get("localHost") or "127.0.0.1"),
                "localPort": local_port,
                "vpsPort": raw.get("vpsPort"),
                "protocol": str(raw.get("protocol") or "tcp"),
                "healthPath": raw.get("healthPath"),
                "enabled": 1,
            }
        )
    plan.services = services
    return {
        "kind": "agent",
        "collectorId": token_id or payload.get("collectorId"),
        "hostname": payload.get("hostname"),
        "os": payload.get("os"),
        "at": now,
        "hosts": [_plan_to_json(plan)],
        "touched": [plan.device_id],
        "hostMeta": {
            "hostname": payload.get("hostname"),
            "os": payload.get("os"),
            "uptimeSeconds": payload.get("uptimeSeconds"),
        },
    }


def _plan_to_json(plan: HostPlan) -> dict[str, Any]:
    return {
        "deviceId": plan.device_id,
        "action": plan.action,
        "interfaces": plan.interfaces,
        "services": plan.services,
        "create": plan.create,
        "needsReview": plan.needs_review,
    }


def apply_plan(writer: sqlite3.Connection, plan: dict[str, Any], now: str) -> list[str]:
    """Apply a normalized plan inside the caller's transaction."""
    touched: list[str] = []
    host_meta = plan.get("hostMeta") or {}
    for host in plan.get("hosts") or []:
        device_id = str(host["deviceId"])
        touched.append(device_id)
        create = host.get("create")
        if create:
            writer.execute(
                "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at) "
                "VALUES (?,?,?,?,0,?,?,?) ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at",
                (
                    str(create["id"]),
                    str(create["name"]),
                    str(create.get("kind") or "unknown"),
                    str(create.get("notes") or ""),
                    str(create.get("state") or "unknown"),
                    str(create.get("createdAt") or now),
                    now,
                ),
            )
        else:
            writer.execute("UPDATE devices SET updated_at=? WHERE id=?", (now, device_id))
        for item in host.get("interfaces") or []:
            _upsert_interface(writer, device_id, item, now)
        for item in host.get("services") or []:
            _upsert_service(writer, device_id, item, now)
        if host_meta.get("os") or host_meta.get("hostname"):
            note = json.dumps(host_meta, separators=(",", ":"))
            writer.execute(
                "UPDATE devices SET notes=CASE WHEN notes='' THEN ? ELSE notes END WHERE id=?",
                (f"Agent {note}", device_id),
            )

    collector_id = plan.get("collectorId")
    if collector_id:
        writer.execute(
            "UPDATE collectors SET last_seen_at=?, last_error=NULL WHERE id=?",
            (now, str(collector_id)),
        )
    return touched


def _upsert_interface(writer: sqlite3.Connection, device_id: str, item: dict[str, Any], now: str) -> None:
    existing = writer.execute(
        "SELECT * FROM interfaces WHERE device_id=? AND ip=? AND network_type=?",
        (device_id, item["ip"], item["networkType"]),
    ).fetchone()
    if existing:
        latest = max(str(existing["last_seen"]), str(item.get("lastSeen") or now))
        mac = item.get("mac") or existing["mac"]
        confidence = max(float(existing["confidence"]), float(item.get("confidence") or 1.0))
        writer.execute(
            "UPDATE interfaces SET mac=?, segment=?, source=?, confidence=?, last_seen=? WHERE id=?",
            (
                mac,
                item.get("segment") or existing["segment"],
                item.get("source") or existing["source"],
                confidence,
                latest,
                existing["id"],
            ),
        )
    else:
        writer.execute(
            "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source, confidence, "
            "first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                str(item.get("id") or new_ulid()),
                device_id,
                item.get("mac"),
                item["ip"],
                item["networkType"],
                item.get("segment") or "home",
                item.get("source") or "arp",
                float(item.get("confidence") or 1.0),
                item.get("firstSeen") or now,
                item.get("lastSeen") or now,
            ),
        )


def _upsert_service(writer: sqlite3.Connection, device_id: str, item: dict[str, Any], now: str) -> None:
    writer.execute(
        "INSERT INTO services(id, device_id, name, local_host, local_port, vps_port, protocol, "
        "health_path, enabled, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(device_id, name, local_port) DO UPDATE SET local_host=excluded.local_host, "
        "vps_port=COALESCE(excluded.vps_port, services.vps_port), protocol=excluded.protocol, "
        "health_path=excluded.health_path, enabled=1, updated_at=excluded.updated_at",
        (
            str(item.get("id") or new_ulid()),
            device_id,
            item["name"],
            item.get("localHost") or "127.0.0.1",
            int(item["localPort"]),
            item.get("vpsPort"),
            item.get("protocol") or "tcp",
            item.get("healthPath"),
            1,
            now,
            now,
        ),
    )


def ensure_device(writer: sqlite3.Connection, device_id: str, name: str, kind: str, now: str) -> None:
    writer.execute(
        "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at) "
        "VALUES (?,?,?,'',0,'unknown',?,?) ON CONFLICT(id) DO NOTHING",
        (device_id, name, kind if kind in KIND_SET else "unknown", now, now),
    )
