"""Read-only projections for the API and SPA."""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from typing import Any

from ..core.forwards import forward_view, listener_view, observed_listener
from ..core.presence import is_intermittent
from ..core.time import parse_iso, to_iso
from ..settings import Settings
from ..store.db import read_app
from ..store.repository import clock_offset, get_setting
from . import cursors
from .problems import Problem

SORT_OPTIONS = ("last_seen", "name", "state")
STATE_OPTIONS = ("online", "offline", "unknown")
SEGMENT_OPTIONS = ("home", "vps", "other")
KIND_OPTIONS = ("phone", "printer", "laptop", "server", "vps", "shelly", "iot", "other", "unknown")
SEGMENT_PRIORITY = {"home": 0, "vps": 1, "other": 2}


def _invalid(field: str, detail: str) -> Problem:
    return Problem(422, "field_invalid", detail, extra={"errors": [{"loc": [field], "msg": detail}]})


def _demo_now(reader: sqlite3.Connection) -> tuple[str, int]:
    offset = clock_offset(reader)
    from ..core.time import iso_now

    return iso_now(offset), offset


def _parse_json(text: str | None) -> Any:
    if text is None or text == "":
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _interface_json(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "deviceId": row["device_id"],
        "type": row["network_type"],
        "ip": row["ip"],
        "mac": row["mac"],
        "segment": row["segment"],
        "source": row["source"],
        "confidence": float(row["confidence"]),
        "firstSeen": row["first_seen"],
        "lastSeen": row["last_seen"],
    }


def _segment_for(interfaces: list[sqlite3.Row]) -> str:
    if not interfaces:
        return "other"
    ordered = sorted(
        interfaces,
        key=lambda row: SEGMENT_PRIORITY.get(row["segment"], 9),
    )
    return ordered[0]["segment"]


def _needs_review(device: sqlite3.Row, interfaces: list[sqlite3.Row]) -> bool:
    if device["kind"] == "unknown":
        return True
    return any(float(row["confidence"]) < 0.999 for row in interfaces)


def _summary(
    device: sqlite3.Row,
    interfaces: list[sqlite3.Row],
    forward_count: int,
    service_count: int,
    now: str,
    threshold: int,
) -> dict[str, Any]:
    cutoff = to_iso(parse_iso(now) - timedelta(seconds=threshold))
    newest = max((row["last_seen"] for row in interfaces), default=None)
    return {
        "id": device["id"],
        "name": device["name"],
        "kind": device["kind"],
        "state": device["state"],
        "ignored": bool(device["ignored"]),
        "segment": _segment_for(interfaces),
        "lastSeen": newest,
        "intermittent": is_intermittent(device["state"], interfaces, cutoff),
        "needsReview": _needs_review(device, interfaces),
        "interfaces": [_interface_json(row) for row in interfaces],
        "forwardCount": forward_count,
        "serviceCount": service_count,
        "notes": device["notes"],
        "createdAt": device["created_at"],
        "updatedAt": device["updated_at"],
    }


def _threshold(reader: sqlite3.Connection) -> int:
    raw = get_setting(reader, "online_threshold_s", "300")
    try:
        return int(raw or 300)
    except (TypeError, ValueError):
        return 300


def list_devices(
    reader: sqlite3.Connection,
    *,
    q: str | None,
    state: str | None,
    segment: str | None,
    kind: str | None,
    sort: str,
    limit: int,
    cursor: str | None,
) -> dict[str, Any]:
    if sort not in SORT_OPTIONS:
        raise _invalid("sort", "sort must be last_seen, name, or state")
    if state and state not in STATE_OPTIONS:
        raise _invalid("state", "unknown state filter")
    if segment and segment not in SEGMENT_OPTIONS:
        raise _invalid("segment", "unknown segment filter")
    if kind and kind not in KIND_OPTIONS:
        raise _invalid("kind", "unknown kind filter")
    if limit < 1 or limit > 200:
        raise _invalid("limit", "limit must be between 1 and 200")
    now, _ = _demo_now(reader)
    threshold = _threshold(reader)
    scope = cursors.scope_for("devices", sort, q or "", state or "", segment or "", kind or "")
    keys_count = 1

    where = ["d.ignored = 0"]
    params: list[Any] = []
    if state:
        where.append("d.state = ?")
        params.append(state)
    if kind:
        where.append("d.kind = ?")
        params.append(kind)
    if segment:
        where.append(
            "EXISTS (SELECT 1 FROM interfaces i WHERE i.device_id = d.id AND i.segment = ?)"
        )
        params.append(segment)
    if q:
        like = f"%{q.strip()}%"
        where.append(
            "(d.name LIKE ? OR d.notes LIKE ? OR EXISTS ("
            "SELECT 1 FROM interfaces i WHERE i.device_id = d.id "
            "AND (i.ip LIKE ? OR COALESCE(i.mac,'') LIKE ?)))"
        )
        params.extend([like, like, like, like])

    cursor_data = None
    if cursor:
        cursor_data = cursors.decode("devices", scope, cursor, keys_count)

    seen_expr = "(SELECT MAX(i.last_seen) FROM interfaces i WHERE i.device_id = d.id)"
    name_expr = "LOWER(d.name)"
    state_expr = (
        "CASE d.state WHEN 'online' THEN 0 WHEN 'offline' THEN 1 ELSE 2 END"
    )
    if cursor_data:
        if sort == "last_seen":
            where.append(f"(COALESCE({seen_expr},'') < ? OR (COALESCE({seen_expr},'') = ? AND d.id < ?))")
            params.extend([cursor_data["keys"][0], cursor_data["keys"][0], cursor_data["id"]])
        elif sort == "name":
            where.append(f"({name_expr} > ? OR ({name_expr} = ? AND d.id > ?))")
            params.extend([cursor_data["keys"][0], cursor_data["keys"][0], cursor_data["id"]])
        else:
            where.append(f"({state_expr} > ? OR ({state_expr} = ? AND d.id > ?))")
            params.extend([cursor_data["keys"][0], cursor_data["keys"][0], cursor_data["id"]])

    if sort == "last_seen":
        order = f"ORDER BY COALESCE({seen_expr},'') DESC, d.id DESC"
    elif sort == "name":
        order = f"ORDER BY {name_expr} ASC, d.id ASC"
    else:
        order = f"ORDER BY {state_expr} ASC, d.id ASC"

    sql = (
        f"SELECT d.*, {seen_expr} AS newest_seen, {name_expr} AS sort_name, "
        f"{state_expr} AS sort_state FROM devices d WHERE {' AND '.join(where)} "
        f"{order} LIMIT ?"
    )
    rows = reader.execute(sql, [*params, limit + 1]).fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]
    ids = [row["id"] for row in rows]

    interfaces_map: dict[str, list[sqlite3.Row]] = {device_id: [] for device_id in ids}
    forward_counts: dict[str, int] = {device_id: 0 for device_id in ids}
    service_counts: dict[str, int] = {device_id: 0 for device_id in ids}
    if ids:
        placeholders = ",".join("?" for _ in ids)
        for row in reader.execute(
            f"SELECT * FROM interfaces WHERE device_id IN ({placeholders}) "
            "ORDER BY last_seen DESC, id ASC",
            ids,
        ):
            interfaces_map[row["device_id"]].append(row)
        for row in reader.execute(
            f"SELECT device_id, COUNT(*) AS n FROM forwards WHERE device_id IN ({placeholders}) "
            "GROUP BY device_id",
            ids,
        ):
            forward_counts[row["device_id"]] = int(row["n"])
        for row in reader.execute(
            f"SELECT device_id, COUNT(*) AS n FROM services WHERE device_id IN ({placeholders}) "
            "GROUP BY device_id",
            ids,
        ):
            service_counts[row["device_id"]] = int(row["n"])

    items = [
        _summary(
            row,
            interfaces_map.get(row["id"], []),
            forward_counts.get(row["id"], 0),
            service_counts.get(row["id"], 0),
            now,
            threshold,
        )
        for row in rows
    ]
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        if sort == "last_seen":
            keys = [last["newest_seen"] or ""]
        elif sort == "name":
            keys = [last["sort_name"]]
        else:
            keys = [last["sort_state"]]
        next_cursor = cursors.encode("devices", scope, keys, last["id"])
    return {"items": items, "nextCursor": next_cursor}


def device_detail(
    reader: sqlite3.Connection,
    device_id: str,
    vps_host: str | None = None,
    ssh_user: str | None = None,
) -> dict[str, Any]:
    device = reader.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    if device is None:
        raise Problem(404, "not_found", "Device not found.")
    now, _ = _demo_now(reader)
    threshold = _threshold(reader)
    interfaces = reader.execute(
        "SELECT * FROM interfaces WHERE device_id=? ORDER BY last_seen DESC, id ASC",
        (device_id,),
    ).fetchall()
    services = reader.execute(
        "SELECT * FROM services WHERE device_id=? ORDER BY name, local_port", (device_id,)
    ).fetchall()
    forwards = reader.execute(
        "SELECT * FROM forwards WHERE device_id=? ORDER BY bind_port", (device_id,)
    ).fetchall()
    listener_map = _listener_map(reader)
    vps_host = vps_host or get_setting(reader, "vps_host", "vps.local") or "vps.local"
    ssh_user = ssh_user or get_setting(reader, "ssh_user", "pedro") or "pedro"
    forward_views = [
        forward_view(
            row,
            device["name"],
            listener_map.get((row["bind_addr"], int(row["bind_port"]))),
            now,
            vps_host,
            ssh_user,
        )
        for row in forwards
    ]
    events = reader.execute(
        "SELECT * FROM events WHERE device_id=? ORDER BY at ASC, id ASC LIMIT 200", (device_id,)
    ).fetchall()
    summary = _summary(device, interfaces, len(forwards), len(services), now, threshold)
    summary["firstSeen"] = min((row["first_seen"] for row in interfaces), default=None)
    summary["notes"] = device["notes"]
    summary["deviceCountNote"] = None
    return {
        "device": summary,
        "interfaces": [_interface_json(row) for row in interfaces],
        "services": [_service_json(row) for row in services],
        "forwards": forward_views,
        "events": [_event_json(row) for row in events],
    }


def _service_json(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "deviceId": row["device_id"],
        "name": row["name"],
        "localHost": row["local_host"],
        "localPort": int(row["local_port"]),
        "vpsPort": row["vps_port"],
        "protocol": row["protocol"],
        "healthPath": row["health_path"],
        "enabled": bool(row["enabled"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _event_json(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "deviceId": row["device_id"],
        "eventType": row["event_type"],
        "at": row["at"],
        "detail": _parse_json(row["detail"]),
    }


def _listener_map(reader: sqlite3.Connection) -> dict[tuple[str, int], sqlite3.Row]:
    rows = reader.execute("SELECT * FROM listeners").fetchall()
    return {(row["bind_addr"], int(row["port"])): row for row in rows}


def list_forwards(
    reader: sqlite3.Connection,
    device_id: str | None,
    vps_host: str | None = None,
    ssh_user: str | None = None,
) -> dict[str, Any]:
    now, _ = _demo_now(reader)
    params: list[Any] = []
    where = ""
    if device_id:
        where = "WHERE f.device_id = ?"
        params.append(device_id)
    rows = reader.execute(
        "SELECT f.*, d.name AS device_name FROM forwards f JOIN devices d ON d.id=f.device_id "
        f"{where} ORDER BY f.bind_port ASC, f.id ASC",
        params,
    ).fetchall()
    listener_map = _listener_map(reader)
    vps_host = vps_host or get_setting(reader, "vps_host", "vps.local") or "vps.local"
    ssh_user = ssh_user or get_setting(reader, "ssh_user", "pedro") or "pedro"
    items = [
        forward_view(
            row,
            row["device_name"],
            listener_map.get((row["bind_addr"], int(row["bind_port"]))),
            now,
            vps_host,
            ssh_user,
        )
        for row in rows
    ]
    declared = {
        (row["bind_addr"], int(row["bind_port"]))
        for row in reader.execute("SELECT bind_addr, bind_port FROM forwards").fetchall()
    }
    all_listeners = reader.execute(
        "SELECT l.*, s.source_ip AS source_ip, s.started_at AS session_started_at "
        "FROM listeners l LEFT JOIN ssh_sessions s ON s.id=l.session_id ORDER BY l.port ASC"
    ).fetchall()
    unknown = []
    for row in all_listeners:
        if (row["bind_addr"], int(row["port"])) in declared:
            continue
        payload = listener_view(row) or {}
        payload["sourceIp"] = row["source_ip"]
        payload["sessionStartedAt"] = row["session_started_at"]
        unknown.append(payload)
    return {"items": items, "unknownListeners": unknown}


def forward_detail(
    reader: sqlite3.Connection,
    forward_id: str,
    vps_host: str | None = None,
    ssh_user: str | None = None,
) -> dict[str, Any]:
    now, _ = _demo_now(reader)
    row = reader.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()
    if row is None:
        raise Problem(404, "not_found", "Forward not found.")
    device = reader.execute("SELECT name FROM devices WHERE id=?", (row["device_id"],)).fetchone()
    listener = observed_listener(reader, row["bind_addr"], int(row["bind_port"]))
    vps_host = vps_host or get_setting(reader, "vps_host", "vps.local") or "vps.local"
    ssh_user = ssh_user or get_setting(reader, "ssh_user", "pedro") or "pedro"
    view = forward_view(
        row, device["name"] if device else "unknown", listener, now, vps_host, ssh_user
    )
    return {
        "forward": view,
        "listeners": [listener_view(listener)] if listener else [],
        "snippet": view["snippet"],
        "termius": view["termius"],
    }


def collector_view(row: sqlite3.Row, now: str) -> dict[str, Any]:
    interval = int(row["interval_s"] or 60)
    age = None
    if row["last_seen_at"]:
        age = (parse_iso(now) - parse_iso(row["last_seen_at"])).total_seconds()
    if age is None or age > interval * 5:
        status = "offline"
    elif age > interval * 3:
        status = "stale"
    else:
        status = "healthy"
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "intervalS": interval,
        "lastSeenAt": row["last_seen_at"],
        "lastError": row["last_error"],
        "status": status,
        "ageSeconds": None if age is None else max(0, int(age)),
        "createdAt": row["created_at"],
    }


def list_collectors(reader: sqlite3.Connection) -> dict[str, Any]:
    now, _ = _demo_now(reader)
    rows = reader.execute("SELECT * FROM collectors ORDER BY kind, name").fetchall()
    items = [collector_view(row, now) for row in rows]
    home = next((item for item in items if item["id"] == "home"), None)
    banner = None
    if home is None:
        banner = {"level": "warning", "message": "The home collector is not registered."}
    elif home["status"] != "healthy":
        banner = {
            "level": "warning",
            "message": (
                f"Home collector is {home['status']} — LAN data may be out of date. "
                "Run a scan from Lab or start the collector."
            ),
        }
    return {"items": items, "banner": banner}


def list_audit(
    reader: sqlite3.Connection,
    *,
    entity: str | None,
    action: str | None,
    limit: int,
    cursor: str | None,
) -> dict[str, Any]:
    if limit < 1 or limit > 200:
        raise _invalid("limit", "limit must be between 1 and 200")
    scope = cursors.scope_for("audit", entity or "", action or "")
    where: list[str] = []
    params: list[Any] = []
    if entity:
        where.append("(a.entity LIKE ? OR a.action LIKE ?)")
        params.extend([f"%{entity}%", f"%{entity}%"])
    if action:
        where.append("a.action = ?")
        params.append(action)
    cursor_data = cursors.decode("audit", scope, cursor, 1) if cursor else None
    if cursor_data:
        where.append("(a.at < ? OR (a.at = ? AND a.id < ?))")
        params.extend([cursor_data["keys"][0], cursor_data["keys"][0], cursor_data["id"]])
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    rows = reader.execute(
        f"SELECT * FROM audit a {clause} ORDER BY a.at DESC, a.id DESC LIMIT ?",
        [*params, limit + 1],
    ).fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [
        {
            "id": row["id"],
            "at": row["at"],
            "actor": row["actor"],
            "action": row["action"],
            "entity": row["entity"],
            "before": _parse_json(row["before"]),
            "after": _parse_json(row["after"]),
        }
        for row in rows
    ]
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        next_cursor = cursors.encode("audit", scope, [last["at"]], str(last["id"]))
    return {"items": items, "nextCursor": next_cursor}


def audit_actions(reader: sqlite3.Connection) -> list[str]:
    rows = reader.execute("SELECT DISTINCT action FROM audit ORDER BY action").fetchall()
    return [row["action"] for row in rows]


def counts(reader: sqlite3.Connection) -> dict[str, Any]:
    row = reader.execute(
        "SELECT COUNT(*) AS devices, "
        "SUM(CASE WHEN state='online' THEN 1 ELSE 0 END) AS online, "
        "SUM(CASE WHEN state='offline' THEN 1 ELSE 0 END) AS offline, "
        "SUM(CASE WHEN state='unknown' THEN 1 ELSE 0 END) AS unknown "
        "FROM devices WHERE ignored=0"
    ).fetchone()
    forwards = reader.execute("SELECT COUNT(*) AS n FROM forwards").fetchone()["n"]
    active = reader.execute(
        "SELECT COUNT(*) AS n FROM forwards f WHERE f.enabled=1 AND f.desired_state='up' "
        "AND EXISTS (SELECT 1 FROM listeners l WHERE l.bind_addr=f.bind_addr AND l.port=f.bind_port)"
    ).fetchone()["n"]
    unknown_listeners = reader.execute(
        "SELECT COUNT(*) AS n FROM listeners l WHERE NOT EXISTS ("
        "SELECT 1 FROM forwards f WHERE f.bind_addr=l.bind_addr AND f.bind_port=l.port)"
    ).fetchone()["n"]
    collectors = reader.execute("SELECT COUNT(*) AS n FROM collectors").fetchone()["n"]
    return {
        "devices": int(row["devices"] or 0),
        "online": int(row["online"] or 0),
        "offline": int(row["offline"] or 0),
        "unknown": int(row["unknown"] or 0),
        "forwards": int(forwards or 0),
        "activeForwards": int(active or 0),
        "unknownListeners": int(unknown_listeners or 0),
        "collectors": int(collectors or 0),
    }


def lab_counts(reader: sqlite3.Connection) -> dict[str, Any]:
    result = {}
    for table in ("devices", "interfaces", "services", "forwards", "listeners", "events", "audit"):
        result[table] = int(reader.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"])
    return result


def executor(settings: Settings):
    return read_app(settings.app_db)
