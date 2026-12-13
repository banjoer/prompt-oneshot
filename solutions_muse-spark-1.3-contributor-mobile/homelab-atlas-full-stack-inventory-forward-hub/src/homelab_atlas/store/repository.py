"""All SQL for app.db.

Read helpers are used by the API (read-only connection). Write helpers are
used only by the apply seat and by the documented offline seed/migrate path.
Every statement is parameterized.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from homelab_atlas.core.forwards import (
    diff_lines,
    forward_status,
    ssh_snippet,
    termius_fields,
)
from homelab_atlas.core.ids import new_id
from homelab_atlas.core.presence import compute_state, is_intermittent
from homelab_atlas.core.time import iso, parse_iso, utc_now


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def now_dt(conn: sqlite3.Connection) -> datetime:
    return utc_now() + timedelta(seconds=demo_offset(conn))


def demo_offset(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM settings WHERE key = 'demo_clock_offset_s'").fetchone()
    try:
        return int(row["value"]) if row else 0
    except (TypeError, ValueError):
        return 0


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


def rowdict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def _json_or_none(value: str | None) -> Any:
    if value is None or value == "":
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def record_event(
    conn: sqlite3.Connection, device_id: str | None, event_type: str, at: str, detail: Any = None
) -> None:
    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES (?, ?, ?, ?)",
        (
            device_id,
            event_type,
            at,
            json.dumps(detail, separators=(",", ":"), sort_keys=True) if detail is not None else None,
        ),
    )


def write_audit(
    conn: sqlite3.Connection,
    *,
    actor: str,
    action: str,
    entity: str,
    before: Any,
    after: Any,
    at: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO audit(at, actor, action, entity, before, after) VALUES (?, ?, ?, ?, ?, ?)",
        (
            at or iso(now_dt(conn)),
            actor,
            action,
            entity,
            json.dumps(before, separators=(",", ":"), sort_keys=True) if before is not None else None,
            json.dumps(after, separators=(",", ":"), sort_keys=True) if after is not None else None,
        ),
    )


# ---------------------------------------------------------------------------
# reads
# ---------------------------------------------------------------------------
def _interfaces_by_device(
    conn: sqlite3.Connection, device_ids: list[str]
) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {device_id: [] for device_id in device_ids}
    if not device_ids:
        return result
    placeholders = ",".join("?" for _ in device_ids)
    rows = conn.execute(
        f"SELECT * FROM interfaces WHERE device_id IN ({placeholders}) "
        "ORDER BY last_seen DESC, id DESC",
        device_ids,
    ).fetchall()
    for row in rows:
        result[row["device_id"]].append(
            {
                "id": row["id"],
                "type": row["network_type"],
                "ip": row["ip"],
                "mac": row["mac"],
                "segment": row["segment"],
                "source": row["source"],
                "confidence": row["confidence"],
                "firstSeen": row["first_seen"],
                "lastSeen": row["last_seen"],
                "deviceId": row["device_id"],
            }
        )
    return result


def _counts_by_device(
    conn: sqlite3.Connection, table: str, device_ids: list[str]
) -> dict[str, int]:
    result = {device_id: 0 for device_id in device_ids}
    if not device_ids:
        return result
    placeholders = ",".join("?" for _ in device_ids)
    for row in conn.execute(
        f"SELECT device_id, COUNT(*) AS n FROM {table} "
        f"WHERE device_id IN ({placeholders}) GROUP BY device_id",
        device_ids,
    ):
        result[row["device_id"]] = int(row["n"])
    return result


def _primary_segment(interfaces: list[dict]) -> str:
    if not interfaces:
        return "other"
    ordered = sorted(
        interfaces,
        key=lambda i: (
            {"home": 0, "vps": 1, "other": 2}.get(i["segment"], 3),
            i["lastSeen"],
        ),
    )
    # Prefer the segment of the freshest interface among home/vps.
    freshest = max(interfaces, key=lambda i: i["lastSeen"])
    if freshest["segment"] in {"home", "vps"}:
        return freshest["segment"]
    return ordered[0]["segment"]


def _device_summary(device: sqlite3.Row, interfaces: list[dict], forward_count: int, service_count: int, now: datetime) -> dict:
    newest = max((i["lastSeen"] for i in interfaces), default=None)
    needs_review = device["kind"] == "unknown" or any(float(i["confidence"]) < 0.99 for i in interfaces)
    return {
        "id": device["id"],
        "name": device["name"],
        "kind": device["kind"],
        "state": device["state"],
        "ignored": bool(device["ignored"]),
        "segment": _primary_segment(interfaces),
        "lastSeen": newest or device["updated_at"],
        "intermittent": is_intermittent(interfaces, now),
        "needsReview": needs_review,
        "interfaces": interfaces,
        "forwardCount": forward_count,
        "serviceCount": service_count,
        "notes": device["notes"],
        "createdAt": device["created_at"],
        "updatedAt": device["updated_at"],
    }


def list_devices(
    conn: sqlite3.Connection,
    *,
    query: str | None = None,
    state: str | None = None,
    segment: str | None = None,
    kind: str | None = None,
    sort: str = "last_seen",
    include_ignored: bool = False,
) -> list[dict]:
    clauses = []
    params: list[Any] = []
    if not include_ignored:
        clauses.append("d.ignored = 0")
    if state:
        clauses.append("d.state = ?")
        params.append(state)
    if kind:
        clauses.append("d.kind = ?")
        params.append(kind)
    if segment:
        clauses.append(
            "EXISTS (SELECT 1 FROM interfaces si WHERE si.device_id = d.id AND si.segment = ?)"
        )
        params.append(segment)
    if query:
        like = f"%{query.strip()}%"
        clauses.append(
            "(d.name LIKE ? COLLATE NOCASE OR d.notes LIKE ? COLLATE NOCASE "
            "OR EXISTS (SELECT 1 FROM interfaces sq WHERE sq.device_id = d.id "
            "AND (sq.ip LIKE ? OR IFNULL(sq.mac,'') LIKE ? COLLATE NOCASE)))"
        )
        params.extend([like, like, like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        "SELECT d.*, (SELECT MAX(i.last_seen) FROM interfaces i WHERE i.device_id = d.id) "
        f"AS newest_seen FROM devices d {where}",
        params,
    ).fetchall()
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    interfaces = _interfaces_by_device(conn, ids)
    forwards = _counts_by_device(conn, "forwards", ids)
    services = _counts_by_device(conn, "services", ids)
    now = now_dt(conn)
    items = [
        _device_summary(
            row,
            interfaces.get(row["id"], []),
            forwards.get(row["id"], 0),
            services.get(row["id"], 0),
            now,
        )
        for row in rows
    ]

    if sort == "name":
        items.sort(key=lambda d: (d["name"].lower(), d["id"]))
    elif sort == "state":
        rank = {"online": 0, "offline": 1, "unknown": 2}
        items.sort(key=lambda d: d["id"], reverse=True)
        items.sort(key=lambda d: d["lastSeen"], reverse=True)
        items.sort(key=lambda d: rank.get(d["state"], 3))
    else:
        items.sort(key=lambda d: d["id"], reverse=True)
        items.sort(key=lambda d: d["lastSeen"], reverse=True)
    return items


def get_device(conn: sqlite3.Connection, device_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    if row is None:
        return None
    return dict(row)


def get_device_detail(conn: sqlite3.Connection, device_id: str, *, vps_host: str, ssh_user: str) -> dict | None:
    device = get_device(conn, device_id)
    if device is None:
        return None
    now = now_dt(conn)
    interfaces = _interfaces_by_device(conn, [device_id]).get(device_id, [])
    services = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM services WHERE device_id = ? ORDER BY name, local_port", (device_id,)
        )
    ]
    forwards = [f for f in list_forwards(conn, device_id=device_id, vps_host=vps_host, ssh_user=ssh_user)["items"]]
    events = [
        {
            "id": r["id"],
            "deviceId": r["device_id"],
            "eventType": r["event_type"],
            "at": r["at"],
            "detail": _json_or_none(r["detail"]),
        }
        for r in conn.execute(
            "SELECT * FROM events WHERE device_id = ? ORDER BY at DESC, id DESC LIMIT 100",
            (device_id,),
        )
    ]
    summary = _device_summary(
        conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone(),
        interfaces,
        len(forwards),
        len(services),
        now,
    )
    summary["firstSeen"] = min((i["firstSeen"] for i in interfaces), default=device["created_at"])
    return {
        "device": summary,
        "interfaces": interfaces,
        "services": [
            {
                "id": s["id"],
                "deviceId": s["device_id"],
                "name": s["name"],
                "localHost": s["local_host"],
                "localPort": s["local_port"],
                "vpsPort": s["vps_port"],
                "protocol": s["protocol"],
                "healthPath": s["health_path"],
                "enabled": bool(s["enabled"]),
                "createdAt": s["created_at"],
                "updatedAt": s["updated_at"],
            }
            for s in services
        ],
        "forwards": forwards,
        "events": events,
    }


def _listener_view(row: sqlite3.Row | dict | None, session: sqlite3.Row | None = None) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    session_data = dict(session) if session is not None else None
    return {
        "bindAddr": data.get("bind_addr") or data.get("bindAddr"),
        "port": data.get("port"),
        "pid": data.get("pid"),
        "sshUser": data.get("ssh_user") or data.get("sshUser"),
        "sessionId": data.get("session_id") or data.get("sessionId"),
        "observedAt": data.get("observed_at") or data.get("observedAt"),
        "sourceIp": session_data.get("source_ip") if session_data else None,
        "startedAt": session_data.get("started_at") if session_data else None,
    }


def _listeners_map(conn: sqlite3.Connection) -> dict[tuple[str, int], dict]:
    result = {}
    rows = conn.execute(
        "SELECT l.*, s.source_ip AS s_source_ip, s.started_at AS s_started_at "
        "FROM listeners l LEFT JOIN ssh_sessions s ON s.id = l.session_id"
    ).fetchall()
    for row in rows:
        result[(row["bind_addr"], int(row["port"]))] = {
            "bindAddr": row["bind_addr"],
            "port": int(row["port"]),
            "pid": row["pid"],
            "sshUser": row["ssh_user"],
            "sessionId": row["session_id"],
            "observedAt": row["observed_at"],
            "sourceIp": row["s_source_ip"],
            "startedAt": row["s_started_at"],
        }
    return result


def _forward_view(
    row: sqlite3.Row,
    device_name: str | None,
    listener: dict | None,
    now: datetime,
    vps_host: str,
    ssh_user: str,
) -> dict:
    base = {
        "id": row["id"],
        "deviceId": row["device_id"],
        "deviceName": device_name or row["device_id"],
        "direction": row["direction"],
        "bindAddr": row["bind_addr"],
        "bindPort": row["bind_port"],
        "targetHost": row["target_host"],
        "targetPort": row["target_port"],
        "protocol": row["protocol"],
        "enabled": bool(row["enabled"]),
        "desiredState": row["desired_state"],
        "lastVerifiedAt": row["last_verified_at"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }
    base["status"] = forward_status(base, listener, now)
    base["listener"] = listener
    base["snippet"] = ssh_snippet(base, ssh_user, vps_host)
    base["termius"] = termius_fields(base, vps_host)
    return base


def list_forwards(
    conn: sqlite3.Connection,
    *,
    device_id: str | None = None,
    vps_host: str,
    ssh_user: str,
) -> dict:
    listeners = _listeners_map(conn)
    params: list[Any] = []
    clause = ""
    if device_id:
        clause = "WHERE f.device_id = ?"
        params.append(device_id)
    rows = conn.execute(
        "SELECT f.*, d.name AS device_name FROM forwards f "
        f"JOIN devices d ON d.id = f.device_id {clause} "
        "ORDER BY f.bind_port ASC, f.id ASC",
        params,
    ).fetchall()
    now = now_dt(conn)
    items = [
        _forward_view(
            row,
            row["device_name"],
            listeners.get((row["bind_addr"], int(row["bind_port"]))),
            now,
            vps_host,
            ssh_user,
        )
        for row in rows
    ]
    declared = {
        (r["bind_addr"], int(r["bind_port"]))
        for r in conn.execute("SELECT bind_addr, bind_port FROM forwards")
    }
    unknown = [
        listener for key, listener in sorted(listeners.items()) if key not in declared
    ]
    return {"items": items, "unknownListeners": unknown}


def get_forward_detail(
    conn: sqlite3.Connection, forward_id: str, *, vps_host: str, ssh_user: str
) -> dict | None:
    row = conn.execute(
        "SELECT f.*, d.name AS device_name FROM forwards f JOIN devices d ON d.id = f.device_id "
        "WHERE f.id = ?",
        (forward_id,),
    ).fetchone()
    if row is None:
        return None
    listeners = _listeners_map(conn)
    listener = listeners.get((row["bind_addr"], int(row["bind_port"])))
    now = now_dt(conn)
    view = _forward_view(row, row["device_name"], listener, now, vps_host, ssh_user)
    return {
        "forward": view,
        "listeners": [listener] if listener else [],
        "snippet": view["snippet"],
        "termius": view["termius"],
    }


def collector_status(last_seen_at: str | None, interval_s: int, now: datetime) -> str:
    dt = parse_iso(last_seen_at)
    if dt is None:
        return "offline"
    age = (now - dt).total_seconds()
    if age <= max(1, interval_s) * 3:
        return "healthy"
    if age <= max(1, interval_s) * 5:
        return "stale"
    return "offline"


def list_collectors(conn: sqlite3.Connection) -> dict:
    now = now_dt(conn)
    items = []
    for row in conn.execute("SELECT * FROM collectors ORDER BY kind, id"):
        status = collector_status(row["last_seen_at"], int(row["interval_s"]), now)
        items.append(
            {
                "id": row["id"],
                "name": row["name"],
                "kind": row["kind"],
                "intervalS": row["interval_s"],
                "lastSeenAt": row["last_seen_at"],
                "status": status,
                "lastError": row["last_error"],
                "ageSeconds": None
                if not row["last_seen_at"]
                else int((now - parse_iso(row["last_seen_at"])).total_seconds()),
            }
        )
    home = next((i for i in items if i["kind"] == "collector" and i["id"] == "home"), None)
    visible = home is not None and home["status"] != "healthy"
    banner = {
        "visible": visible,
        "message": (
            f"Home collector is {home['status']} — last seen {home['ageSeconds']}s ago"
            if visible and home
            else ""
        ),
        "collectorId": "home" if visible else None,
        "status": home["status"] if home else "offline",
    }
    return {"items": items, "banner": banner}


def list_audit(
    conn: sqlite3.Connection,
    *,
    entity: str | None = None,
    action: str | None = None,
) -> list[dict]:
    clauses = []
    params: list[Any] = []
    if entity:
        clauses.append("entity LIKE ?")
        params.append(f"%{entity}%")
    if action:
        clauses.append("action = ?")
        params.append(action)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM audit {where} ORDER BY at DESC, id DESC", params
    ).fetchall()
    return [
        {
            "id": row["id"],
            "at": row["at"],
            "actor": row["actor"],
            "action": row["action"],
            "entity": row["entity"],
            "before": _json_or_none(row["before"]),
            "after": _json_or_none(row["after"]),
        }
        for row in rows
    ]


def dashboard_counts(conn: sqlite3.Connection) -> dict:
    counts = {
        "devices": 0,
        "online": 0,
        "offline": 0,
        "unknown": 0,
        "ignored": 0,
        "forwards": 0,
        "activeForwards": 0,
        "unknownListeners": 0,
        "interfaces": 0,
        "services": 0,
        "collectors": 0,
        "audit": 0,
    }
    row = conn.execute(
        "SELECT COUNT(*) AS n, "
        "SUM(CASE WHEN state='online' THEN 1 ELSE 0 END) AS online, "
        "SUM(CASE WHEN state='offline' THEN 1 ELSE 0 END) AS offline, "
        "SUM(CASE WHEN state='unknown' THEN 1 ELSE 0 END) AS unknown, "
        "SUM(CASE WHEN ignored=1 THEN 1 ELSE 0 END) AS ignored "
        "FROM devices WHERE ignored=0"
    ).fetchone()
    counts["devices"] = int(row["n"] or 0)
    for key in ("online", "offline", "unknown", "ignored"):
        counts[key] = int(row[key] or 0)
    counts["interfaces"] = int(conn.execute("SELECT COUNT(*) FROM interfaces").fetchone()[0])
    counts["services"] = int(conn.execute("SELECT COUNT(*) FROM services").fetchone()[0])
    counts["forwards"] = int(conn.execute("SELECT COUNT(*) FROM forwards").fetchone()[0])
    counts["collectors"] = int(conn.execute("SELECT COUNT(*) FROM collectors").fetchone()[0])
    counts["audit"] = int(conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0])

    now = now_dt(conn)
    listeners = _listeners_map(conn)
    for row in conn.execute("SELECT * FROM forwards"):
        listener = listeners.get((row["bind_addr"], int(row["bind_port"])))
        view = {
            "desiredState": row["desired_state"],
            "lastVerifiedAt": row["last_verified_at"],
            "createdAt": row["created_at"],
        }
        if forward_status(view, listener, now) == "active":
            counts["activeForwards"] += 1
    declared = {
        (r["bind_addr"], int(r["bind_port"])) for r in conn.execute("SELECT bind_addr, bind_port FROM forwards")
    }
    counts["unknownListeners"] = sum(1 for key in listeners if key not in declared)
    return counts


def last_command(jobs: sqlite3.Connection) -> dict | None:
    row = jobs.execute("SELECT * FROM commands ORDER BY created_at DESC, id DESC LIMIT 1").fetchone()
    return command_row(row) if row else None


def command_row(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row["id"],
        "kind": row["kind"],
        "endpoint": row["endpoint"],
        "status": row["status"],
        "result": _json_or_none(row["result_json"]),
        "problem": _json_or_none(row["problem_json"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


# ---------------------------------------------------------------------------
# writes (apply seat / offline seed only)
# ---------------------------------------------------------------------------
def ensure_device(
    conn: sqlite3.Connection,
    *,
    device_id: str,
    name: str,
    kind: str = "unknown",
    notes: str = "",
    at: str | None = None,
) -> bool:
    at = at or iso(now_dt(conn))
    existing = conn.execute("SELECT id FROM devices WHERE id = ?", (device_id,)).fetchone()
    if existing:
        conn.execute("UPDATE devices SET updated_at = ? WHERE id = ?", (at, device_id))
        return False
    conn.execute(
        "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 0, 'unknown', ?, ?)",
        (device_id, name, kind, notes, at, at),
    )
    return True


def upsert_interface(
    conn: sqlite3.Connection,
    *,
    device_id: str,
    ip: str,
    mac: str | None,
    network_type: str,
    segment: str,
    source: str,
    confidence: float,
    seen_at: str,
) -> str:
    row = conn.execute(
        "SELECT * FROM interfaces WHERE device_id = ? AND ip = ? AND network_type = ?",
        (device_id, ip, network_type),
    ).fetchone()
    if row:
        first_seen = min(row["first_seen"], seen_at)
        last_seen = max(row["last_seen"], seen_at)
        conn.execute(
            "UPDATE interfaces SET mac = COALESCE(?, mac), segment = ?, source = ?, "
            "confidence = ?, first_seen = ?, last_seen = ? WHERE id = ?",
            (mac, segment, source, confidence, first_seen, last_seen, row["id"]),
        )
        return row["id"]
    interface_id = new_id("ifc")
    conn.execute(
        "INSERT INTO interfaces(id, device_id, mac, ip, network_type, segment, source, "
        "confidence, first_seen, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            interface_id,
            device_id,
            mac,
            ip,
            network_type,
            segment,
            source,
            confidence,
            seen_at,
            seen_at,
        ),
    )
    return interface_id


def upsert_service(
    conn: sqlite3.Connection,
    *,
    device_id: str,
    name: str,
    local_host: str,
    local_port: int,
    protocol: str,
    health_path: str | None,
    vps_port: int | None = None,
) -> None:
    at = iso(now_dt(conn))
    row = conn.execute(
        "SELECT id FROM services WHERE device_id = ? AND name = ? AND local_port = ?",
        (device_id, name, local_port),
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE services SET local_host = ?, protocol = ?, health_path = ?, "
            "vps_port = COALESCE(?, vps_port), updated_at = ? WHERE id = ?",
            (local_host, protocol, health_path, vps_port, at, row["id"]),
        )
        return
    conn.execute(
        "INSERT INTO services(id, device_id, name, local_host, local_port, vps_port, "
        "protocol, health_path, enabled, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
        (
            new_id("svc"),
            device_id,
            name,
            local_host,
            local_port,
            vps_port,
            protocol,
            health_path,
            at,
            at,
        ),
    )


def touch_collector(
    conn: sqlite3.Connection,
    collector_id: str,
    *,
    seen_at: str | None = None,
    error: str | None = None,
    interval_s: int | None = None,
    name: str | None = None,
    kind: str | None = None,
) -> None:
    row = conn.execute("SELECT * FROM collectors WHERE id = ?", (collector_id,)).fetchone()
    at = seen_at or iso(now_dt(conn))
    if row:
        newest = at if not row["last_seen_at"] else max(row["last_seen_at"], at)
        conn.execute(
            "UPDATE collectors SET last_seen_at = ?, last_error = ?, "
            "interval_s = COALESCE(?, interval_s) WHERE id = ?",
            (newest, error, interval_s, collector_id),
        )
        return
    conn.execute(
        "INSERT INTO collectors(id, name, kind, interval_s, last_seen_at, last_error, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            collector_id,
            name or collector_id,
            kind or "collector",
            interval_s or 60,
            at,
            error,
            iso(now_dt(conn)),
        ),
    )


def recompute_presence(conn: sqlite3.Connection) -> list[dict]:
    """Recompute all device states; write exactly one event per transition."""
    now = now_dt(conn)
    now_iso = iso(now)
    rows = conn.execute(
        "SELECT d.id AS id, d.state AS state, MAX(i.last_seen) AS newest "
        "FROM devices d LEFT JOIN interfaces i ON i.device_id = d.id GROUP BY d.id"
    ).fetchall()
    transitions: list[dict] = []
    for row in rows:
        if row["newest"] is None:
            new_state = "unknown"
        else:
            dt = parse_iso(row["newest"])
            new_state = "online" if dt is not None and (now - dt) <= timedelta(seconds=300) else "offline"
        if new_state == row["state"]:
            continue
        conn.execute(
            "UPDATE devices SET state = ?, updated_at = ? WHERE id = ?",
            (new_state, now_iso, row["id"]),
        )
        if new_state in {"online", "offline"}:
            record_event(conn, row["id"], new_state, now_iso, {"from": row["state"]})
            transitions.append({"deviceId": row["id"], "from": row["state"], "to": new_state})
    conn.commit()
    return transitions


def apply_normalized(conn: sqlite3.Connection, ops: dict) -> dict:
    """Apply normalized ingest work and recompute presence immediately."""
    now = now_dt(conn)
    now_iso = iso(now)
    created_devices: list[str] = []
    updated_devices: list[str] = []
    for device in ops.get("devices", []):
        created = ensure_device(
            conn,
            device_id=device["id"],
            name=device["name"],
            kind=device.get("kind", "unknown"),
            notes=device.get("notes", ""),
            at=device.get("at", now_iso),
        )
        if not created:
            # Only a Shelly sighting may upgrade notes/kind of an unknown row.
            existing = conn.execute("SELECT kind, notes FROM devices WHERE id = ?", (device["id"],)).fetchone()
            if existing and existing["kind"] == "unknown" and device.get("kind") not in (None, "unknown"):
                conn.execute(
                    "UPDATE devices SET kind = ?, notes = ?, name = ?, updated_at = ? WHERE id = ?",
                    (device["kind"], device.get("notes", ""), device["name"], now_iso, device["id"]),
                )
            elif device.get("notes"):
                conn.execute(
                    "UPDATE devices SET notes = ?, updated_at = ? WHERE id = ? AND notes = ''",
                    (device["notes"], now_iso, device["id"]),
                )
        (created_devices if created else updated_devices).append(device["id"])
    for iface in ops.get("interfaces", []):
        upsert_interface(
            conn,
            device_id=iface["deviceId"],
            ip=iface["ip"],
            mac=iface.get("mac"),
            network_type=iface["networkType"],
            segment=iface["segment"],
            source=iface["source"],
            confidence=float(iface.get("confidence", 1.0)),
            seen_at=iface.get("lastSeen", now_iso),
        )
    for svc in ops.get("services", []):
        upsert_service(
            conn,
            device_id=svc["deviceId"],
            name=svc["name"],
            local_host=svc.get("localHost", "127.0.0.1"),
            local_port=int(svc["localPort"]),
            protocol=svc.get("protocol", "tcp"),
            health_path=svc.get("healthPath"),
            vps_port=svc.get("vpsPort"),
        )
    collector = ops.get("collector")
    if collector:
        touch_collector(
            conn,
            collector["id"],
            seen_at=collector.get("lastSeenAt", now_iso),
            error=collector.get("lastError"),
            interval_s=collector.get("intervalS"),
            name=collector.get("name"),
            kind=collector.get("kind"),
        )
    conn.commit()
    transitions = recompute_presence(conn)
    return {
        "createdDevices": created_devices,
        "updatedDevices": updated_devices,
        "transitions": transitions,
    }


def _device_snapshot(conn: sqlite3.Connection, device_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    if row is None:
        return None
    interfaces = [
        dict(r)
        for r in conn.execute(
            "SELECT id, ip, mac, network_type, segment, source, confidence, last_seen "
            "FROM interfaces WHERE device_id = ? ORDER BY id",
            (device_id,),
        )
    ]
    services = [
        {
            "id": r["id"],
            "name": r["name"],
            "localHost": r["local_host"],
            "localPort": r["local_port"],
            "protocol": r["protocol"],
        }
        for r in conn.execute("SELECT * FROM services WHERE device_id = ?", (device_id,))
    ]
    forwards = [
        {
            "id": r["id"],
            "bindPort": r["bind_port"],
            "targetPort": r["target_port"],
        }
        for r in conn.execute("SELECT * FROM forwards WHERE device_id = ?", (device_id,))
    ]
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "notes": row["notes"],
        "ignored": bool(row["ignored"]),
        "state": row["state"],
        "interfaces": interfaces,
        "services": services,
        "forwards": forwards,
    }


def merge_devices(
    conn: sqlite3.Connection, *, target_id: str, source_id: str, actor: str
) -> dict:
    if target_id == source_id:
        raise ValueError("cannot merge a device into itself")
    target = _device_snapshot(conn, target_id)
    source = _device_snapshot(conn, source_id)
    if target is None or source is None:
        raise LookupError("device not found")
    at = iso(now_dt(conn))
    moved_interfaces = 0
    for iface in source["interfaces"]:
        duplicate = conn.execute(
            "SELECT id FROM interfaces WHERE device_id = ? AND ip = ? AND network_type = ?",
            (target_id, iface["ip"], iface["network_type"]),
        ).fetchone()
        if duplicate:
            conn.execute(
                "UPDATE interfaces SET last_seen = MAX(last_seen, ?) WHERE id = ?",
                (iface["last_seen"], duplicate["id"]),
            )
            conn.execute("DELETE FROM interfaces WHERE id = ?", (iface["id"],))
        else:
            conn.execute(
                "UPDATE interfaces SET device_id = ? WHERE id = ?", (target_id, iface["id"])
            )
            moved_interfaces += 1
    for svc in source["services"]:
        duplicate = conn.execute(
            "SELECT id FROM services WHERE device_id = ? AND name = ? AND local_port = ?",
            (target_id, svc["name"], svc["localPort"]),
        ).fetchone()
        if duplicate:
            conn.execute("UPDATE services SET updated_at = ? WHERE id = ?", (at, duplicate["id"]))
            conn.execute("DELETE FROM services WHERE id = ?", (svc["id"],))
        else:
            conn.execute("UPDATE services SET device_id = ?, updated_at = ? WHERE id = ?", (target_id, at, svc["id"]))
    conn.execute("UPDATE forwards SET device_id = ?, updated_at = ? WHERE device_id = ?", (target_id, at, source_id))
    conn.execute("UPDATE device_credentials SET device_id = ? WHERE device_id = ?", (target_id, source_id))
    conn.execute("UPDATE events SET device_id = ? WHERE device_id = ?", (target_id, source_id))
    conn.execute("DELETE FROM devices WHERE id = ?", (source_id,))
    write_audit(
        conn,
        actor=actor,
        action="merge",
        entity=f"device:{target_id}",
        before={"target": target, "source": source},
        after={"targetId": target_id, "sourceId": source_id, "movedInterfaces": moved_interfaces},
        at=at,
    )
    conn.commit()
    recompute_presence(conn)
    return {"targetId": target_id, "sourceId": source_id, "movedInterfaces": moved_interfaces}


def split_interface(
    conn: sqlite3.Connection, *, source_id: str, interface_id: str, name: str, kind: str | None, actor: str
) -> dict:
    source = _device_snapshot(conn, source_id)
    if source is None:
        raise LookupError("device not found")
    iface = conn.execute(
        "SELECT * FROM interfaces WHERE id = ? AND device_id = ?", (interface_id, source_id)
    ).fetchone()
    if iface is None:
        raise LookupError("interface not found on device")
    at = iso(now_dt(conn))
    new_device_id = new_id("dev")
    conn.execute(
        "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 0, 'unknown', ?, ?)",
        (new_device_id, name, kind or source["kind"], f"Split from {source['name']}", at, at),
    )
    conn.execute("UPDATE interfaces SET device_id = ? WHERE id = ?", (new_device_id, interface_id))
    write_audit(
        conn,
        actor=actor,
        action="split",
        entity=f"device:{source_id}",
        before={"source": source, "interfaceId": interface_id},
        after={"newDeviceId": new_device_id, "name": name, "kind": kind or source["kind"]},
        at=at,
    )
    conn.commit()
    recompute_presence(conn)
    return {"sourceId": source_id, "newDeviceId": new_device_id, "interfaceId": interface_id}


def update_device(
    conn: sqlite3.Connection,
    *,
    device_id: str,
    name: str | None,
    ignored: bool | None,
    actor: str,
) -> dict:
    device = get_device(conn, device_id)
    if device is None:
        raise LookupError("device not found")
    before = dict(device)
    at = iso(now_dt(conn))
    if name is not None:
        conn.execute("UPDATE devices SET name = ?, updated_at = ? WHERE id = ?", (name, at, device_id))
    if ignored is not None:
        conn.execute(
            "UPDATE devices SET ignored = ?, updated_at = ? WHERE id = ?",
            (1 if ignored else 0, at, device_id),
        )
    after = get_device(conn, device_id)
    action = "ignore" if ignored is not None else "rename"
    if name is not None and ignored is not None:
        action = "update"
    write_audit(
        conn,
        actor=actor,
        action=action,
        entity=f"device:{device_id}",
        before=before,
        after=after,
        at=at,
    )
    conn.commit()
    return {"deviceId": device_id}


def create_forward(conn: sqlite3.Connection, *, payload: dict, actor: str) -> dict:
    device_id = payload["deviceId"]
    if get_device(conn, device_id) is None:
        raise LookupError("device not found")
    existing = conn.execute(
        "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
        (payload["bindAddr"], payload["bindPort"]),
    ).fetchone()
    if existing:
        raise Conflict("bind address/port is already declared")
    at = iso(now_dt(conn))
    forward_id = new_id("fwd")
    conn.execute(
        "INSERT INTO forwards(id, device_id, direction, bind_addr, bind_port, target_host, "
        "target_port, protocol, enabled, desired_state, last_verified_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'up', NULL, ?, ?)",
        (
            forward_id,
            device_id,
            payload.get("direction", "remote"),
            payload.get("bindAddr", "127.0.0.1"),
            int(payload["bindPort"]),
            payload.get("targetHost", "127.0.0.1"),
            int(payload["targetPort"]),
            payload.get("protocol", "tcp"),
            1 if payload.get("enabled", True) else 0,
            at,
            at,
        ),
    )
    after = get_forward_row(conn, forward_id)
    write_audit(
        conn,
        actor=actor,
        action="forward.create",
        entity=f"forward:{forward_id}",
        before=None,
        after=after,
        at=at,
    )
    conn.commit()
    return {"forwardId": forward_id}


class Conflict(RuntimeError):
    pass


def get_forward_row(conn: sqlite3.Connection, forward_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM forwards WHERE id = ?", (forward_id,)).fetchone()
    return dict(row) if row else None


def _listener_at(conn: sqlite3.Connection, bind_addr: str, port: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?", (bind_addr, port)
    ).fetchone()
    return dict(row) if row else None


def verify_forward(conn: sqlite3.Connection, forward_id: str, *, actor: str = "atlas-apply") -> dict:
    forward = get_forward_row(conn, forward_id)
    if forward is None:
        raise LookupError("forward not found")
    at = iso(now_dt(conn))
    listener = _listener_at(conn, forward["bind_addr"], int(forward["bind_port"]))
    conn.execute(
        "UPDATE forwards SET last_verified_at = ?, updated_at = ? WHERE id = ?",
        (at, at, forward_id),
    )
    status = forward_status(
        {
            "desiredState": forward["desired_state"],
            "lastVerifiedAt": at,
            "createdAt": forward["created_at"],
        },
        listener,
        now_dt(conn),
    )
    record_event(
        conn,
        forward["device_id"],
        "forward_verified",
        at,
        {"forwardId": forward_id, "status": status, "listener": bool(listener)},
    )
    conn.commit()
    return {"forwardId": forward_id, "status": status, "listener": bool(listener)}


def disable_forward(conn: sqlite3.Connection, forward_id: str, *, actor: str) -> dict:
    forward = get_forward_row(conn, forward_id)
    if forward is None:
        raise LookupError("forward not found")
    before = dict(forward)
    at = iso(now_dt(conn))
    conn.execute(
        "UPDATE forwards SET desired_state = 'down', updated_at = ? WHERE id = ?", (at, forward_id)
    )
    conn.commit()
    result = verify_forward(conn, forward_id, actor=actor)
    after = get_forward_row(conn, forward_id)
    write_audit(
        conn,
        actor=actor,
        action="forward.disable",
        entity=f"forward:{forward_id}",
        before=before,
        after=after,
        at=at,
    )
    conn.commit()
    return {"forwardId": forward_id, "status": result["status"]}


def delete_forward(conn: sqlite3.Connection, forward_id: str, *, actor: str) -> dict:
    forward = get_forward_row(conn, forward_id)
    if forward is None:
        raise LookupError("forward not found")
    before = dict(forward)
    at = iso(now_dt(conn))
    listener = _listener_at(conn, forward["bind_addr"], int(forward["bind_port"]))
    if listener:
        conn.execute(
            "UPDATE forwards SET desired_state = 'down', enabled = 0, updated_at = ? WHERE id = ?",
            (at, forward_id),
        )
        after = get_forward_row(conn, forward_id)
        write_audit(
            conn,
            actor=actor,
            action="forward.delete",
            entity=f"forward:{forward_id}",
            before=before,
            after={"kept": after, "status": "still_listening", "listener": listener},
            at=at,
        )
        conn.commit()
        return {"forwardId": forward_id, "deleted": False, "status": "still_listening"}
    conn.execute("DELETE FROM forwards WHERE id = ?", (forward_id,))
    write_audit(
        conn,
        actor=actor,
        action="forward.delete",
        entity=f"forward:{forward_id}",
        before=before,
        after=None,
        at=at,
    )
    conn.commit()
    return {"forwardId": forward_id, "deleted": True, "status": "deleted"}


def attach_listener(conn: sqlite3.Connection, payload: dict, *, actor: str) -> dict:
    at = iso(now_dt(conn))
    bind_addr = payload.get("bindAddr", "127.0.0.1")
    port = int(payload["port"])
    session_id = payload.get("sessionId")
    if session_id:
        existing = conn.execute("SELECT id FROM ssh_sessions WHERE id = ?", (session_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE ssh_sessions SET last_seen = ?, ssh_user = COALESCE(?, ssh_user), "
                "source_ip = COALESCE(?, source_ip), pid = COALESCE(?, pid) WHERE id = ?",
                (at, payload.get("sshUser"), payload.get("sourceIp"), payload.get("pid"), session_id),
            )
        else:
            conn.execute(
                "INSERT INTO ssh_sessions(id, ssh_user, source_ip, pid, started_at, last_seen, raw) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    payload.get("sshUser") or "unknown",
                    payload.get("sourceIp"),
                    payload.get("pid"),
                    at,
                    at,
                    json.dumps({"source": "lab"}, sort_keys=True),
                ),
            )
    conn.execute(
        "INSERT INTO listeners(bind_addr, port, pid, ssh_user, session_id, observed_at) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(bind_addr, port) DO UPDATE SET pid = excluded.pid, "
        "ssh_user = excluded.ssh_user, session_id = excluded.session_id, "
        "observed_at = excluded.observed_at",
        (bind_addr, port, payload.get("pid"), payload.get("sshUser"), session_id, at),
    )
    conn.commit()
    forward = conn.execute(
        "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?", (bind_addr, port)
    ).fetchone()
    if forward:
        verify_forward(conn, forward["id"], actor=actor)
    write_audit(
        conn,
        actor=actor,
        action="listener.attach",
        entity=f"listener:{bind_addr}:{port}",
        before=None,
        after={"bindAddr": bind_addr, "port": port, "sessionId": session_id},
        at=at,
    )
    conn.commit()
    return {"bindAddr": bind_addr, "port": port, "action": "attach"}


def detach_listener(conn: sqlite3.Connection, payload: dict, *, actor: str) -> dict:
    at = iso(now_dt(conn))
    bind_addr = payload.get("bindAddr", "127.0.0.1")
    port = int(payload["port"])
    before = _listener_at(conn, bind_addr, port)
    conn.execute("DELETE FROM listeners WHERE bind_addr = ? AND port = ?", (bind_addr, port))
    conn.commit()
    forward = conn.execute(
        "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?", (bind_addr, port)
    ).fetchone()
    status = None
    if forward:
        status = verify_forward(conn, forward["id"], actor=actor)["status"]
    write_audit(
        conn,
        actor=actor,
        action="listener.detach",
        entity=f"listener:{bind_addr}:{port}",
        before=before,
        after=None,
        at=at,
    )
    conn.commit()
    return {"bindAddr": bind_addr, "port": port, "action": "detach", "forwardStatus": status}


def advance_clock(conn: sqlite3.Connection, *, advance_seconds: int = 0, reset: bool = False) -> dict:
    if reset:
        offset = 0
    else:
        offset = demo_offset(conn) + int(advance_seconds)
    set_setting(conn, "demo_clock_offset_s", str(offset))
    conn.commit()
    transitions = recompute_presence(conn)
    return {"clockOffsetSeconds": offset, "transitions": transitions}
