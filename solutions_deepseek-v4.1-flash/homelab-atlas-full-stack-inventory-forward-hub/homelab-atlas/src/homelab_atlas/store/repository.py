"""Read models and the single-writer application operations."""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from typing import Any

from ..core.identity import intermittent, needs_review, normalize_mac
from ..core.presence import compute_state, online_threshold
from ..core.time import demo_now_iso, now_iso, parse_iso
from ..core.forwards import status_of
from ..core.validation import FieldInvalid
from .paths import LibraryOffline


class InvalidCursor(ValueError):
    pass


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Cursor helpers
# ---------------------------------------------------------------------------


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def scope_of(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()[:20]


def encode_cursor(kind: str, scope: str, key: list[Any]) -> str:
    return _b64(json.dumps({"v": 1, "kind": kind, "scope": scope, "key": key}).encode())


def decode_cursor(cursor: str, kind: str, scope: str) -> list[Any]:
    try:
        data = json.loads(_unb64(cursor))
    except Exception as exc:  # noqa: BLE001 - malformed cursor is a client error
        raise InvalidCursor("cursor is not valid base64url JSON") from exc
    if (
        not isinstance(data, dict)
        or data.get("v") != 1
        or data.get("kind") != kind
        or data.get("scope") != scope
        or not isinstance(data.get("key"), list)
    ):
        raise InvalidCursor("cursor does not belong to this query")
    return data["key"]


def _limit(limit: int | None, default: int = 50) -> int:
    try:
        value = int(limit if limit is not None else default)
    except (TypeError, ValueError):
        raise FieldInvalid("limit must be an integer")
    if value < 1 or value > 200:
        raise FieldInvalid("limit must be between 1 and 200")
    return value


# ---------------------------------------------------------------------------
# View helpers
# ---------------------------------------------------------------------------


def row_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def interface_view(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "type": row["network_type"],
        "ip": row["ip"],
        "mac": row["mac"],
        "segment": row["segment"],
        "source": row["source"],
        "confidence": row["confidence"],
        "lastSeen": row["last_seen"],
        "firstSeen": row["first_seen"],
    }


def device_summary(row: sqlite3.Row, interfaces: list[dict], now: str, threshold: int) -> dict:
    primary = interfaces[0] if interfaces else None
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "state": row["state"],
        "ignored": bool(row["ignored"]),
        "segment": primary["segment"] if primary else "other",
        "lastSeen": primary["lastSeen"] if primary else None,
        "intermittent": intermittent(interfaces, now, threshold) if interfaces else False,
        "needsReview": needs_review(row["kind"], interfaces),
        "interfaces": interfaces,
        "forwardCount": row["forward_count"] if "forward_count" in row.keys() else 0,
        "serviceCount": row["service_count"] if "service_count" in row.keys() else 0,
        "notes": row["notes"],
    }


def listener_view(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    data = {
        "bindAddr": row["bind_addr"],
        "port": row["port"],
        "pid": row["pid"],
        "sshUser": row["ssh_user"],
        "sessionId": row["session_id"],
        "observedAt": row["observed_at"],
    }
    keys = row.keys()
    if "source_ip" in keys:
        data["sourceIp"] = row["source_ip"]
    return data


def forward_view(row: sqlite3.Row, listener: dict | None, now_ts: float, settings: dict) -> dict:
    from ..core.forwards import ssh_snippet, termius

    forward = dict(row)
    status = status_of(forward, listener, now_ts)
    return {
        "id": row["id"],
        "deviceId": row["device_id"],
        "deviceName": row["device_name"] if "device_name" in row.keys() else None,
        "direction": row["direction"],
        "bindAddr": row["bind_addr"],
        "bindPort": row["bind_port"],
        "targetHost": row["target_host"],
        "targetPort": row["target_port"],
        "protocol": row["protocol"],
        "enabled": bool(row["enabled"]),
        "desiredState": row["desired_state"],
        "status": status,
        "listener": listener,
        "snippet": ssh_snippet(
            row["bind_port"], row["target_host"], row["target_port"],
            settings.get("ssh_user", "pedro"), settings.get("vps_host", "vps.local"),
        ),
        "termius": termius(
            row["bind_port"], row["target_host"], row["target_port"],
            settings.get("vps_host", "vps.local"),
        ),
        "lastVerifiedAt": row["last_verified_at"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def get_settings(conn: sqlite3.Connection) -> dict:
    values = {"vps_host": "vps.local", "ssh_user": "pedro", "admin_user": "admin",
              "online_threshold_s": "300", "scan_interval_s": "60",
              "history_days": "30", "demo_clock_offset_s": "0"}
    try:
        for row in conn.execute("SELECT key, value FROM settings"):
            values[row["key"]] = row["value"]
    except sqlite3.DatabaseError as exc:
        raise LibraryOffline(f"settings unavailable: {exc}") from exc
    return values


def _listeners_map(conn: sqlite3.Connection) -> dict[tuple[str, int], dict]:
    rows = conn.execute(
        "SELECT l.*, s.source_ip AS source_ip FROM listeners l "
        "LEFT JOIN ssh_sessions s ON s.id = l.session_id"
    ).fetchall()
    return {(r["bind_addr"], r["port"]): listener_view(r) for r in rows}


# ---------------------------------------------------------------------------
# Device reads
# ---------------------------------------------------------------------------


def list_devices(
    conn: sqlite3.Connection,
    *,
    q: str | None = None,
    state: str | None = None,
    segment: str | None = None,
    kind: str | None = None,
    sort: str = "last_seen",
    limit: int | None = 50,
    cursor: str | None = None,
    include_ignored: bool = False,
) -> dict:
    limit = _limit(limit)
    sort = sort or "last_seen"
    if sort not in ("last_seen", "name", "state"):
        raise FieldInvalid("sort must be last_seen, name or state")
    scope = scope_of({
        "kind": "devices", "q": q or "", "state": state or "", "segment": segment or "",
        "kindFilter": kind or "", "sort": sort, "ignored": include_ignored,
    })
    threshold = online_threshold(conn)
    now = demo_now_iso(conn)
    where = ["1=1"]
    params: list[Any] = []
    if not include_ignored:
        where.append("d.ignored = 0")
    if state:
        where.append("d.state = ?")
        params.append(state)
    if kind:
        where.append("d.kind = ?")
        params.append(kind)
    if segment:
        where.append(
            "EXISTS (SELECT 1 FROM interfaces si WHERE si.device_id = d.id AND si.segment = ?)"
        )
        params.append(segment)
    if q:
        like = f"%{q}%"
        where.append(
            "(d.name LIKE ? OR d.notes LIKE ? OR EXISTS ("
            "SELECT 1 FROM interfaces qi WHERE qi.device_id = d.id AND "
            "(qi.ip LIKE ? OR COALESCE(qi.mac,'') LIKE ?)))"
        )
        params.extend([like, like, like, like])

    seen_expr = (
        "COALESCE((SELECT MAX(last_seen) FROM interfaces xi WHERE xi.device_id = d.id), '')"
    )
    if sort == "last_seen":
        order = f"{seen_expr} DESC, d.id DESC"
        key_fields = [seen_expr, "d.id"]
    elif sort == "name":
        order = "LOWER(d.name) ASC, d.id ASC"
        key_fields = ["LOWER(d.name)", "d.id"]
    else:
        order = "d.state ASC, LOWER(d.name) ASC, d.id ASC"
        key_fields = ["d.state", "LOWER(d.name)", "d.id"]

    if cursor:
        key = decode_cursor(cursor, "devices", scope)
        if len(key) != len(key_fields):
            raise InvalidCursor("cursor key has the wrong shape")
        if sort == "last_seen":
            where.append(f"({seen_expr} < ? OR ({seen_expr} = ? AND d.id < ?))")
            params.extend([key[0], key[0], key[1]])
        elif sort == "name":
            where.append("(LOWER(d.name) > ? OR (LOWER(d.name) = ? AND d.id > ?))")
            params.extend([key[0], key[0], key[1]])
        else:
            where.append(
                "(d.state > ? OR (d.state = ? AND (LOWER(d.name) > ? OR "
                "(LOWER(d.name) = ? AND d.id > ?))))"
            )
            params.extend([key[0], key[0], key[1], key[1], key[2]])

    sql = (
        "SELECT d.*, "
        "(SELECT COUNT(*) FROM forwards f WHERE f.device_id = d.id) AS forward_count, "
        "(SELECT COUNT(*) FROM services s WHERE s.device_id = d.id) AS service_count, "
        f"{seen_expr} AS sort_seen "
        "FROM devices d WHERE " + " AND ".join(where) + f" ORDER BY {order} LIMIT ?"
    )
    rows = conn.execute(sql, [*params, limit + 1]).fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]
    ids = [r["id"] for r in rows]
    interfaces_by_device: dict[str, list[dict]] = {i: [] for i in ids}
    if ids:
        marks = ",".join("?" for _ in ids)
        for ir in conn.execute(
            f"SELECT * FROM interfaces WHERE device_id IN ({marks}) "
            "ORDER BY last_seen DESC, id DESC",
            ids,
        ):
            interfaces_by_device[ir["device_id"]].append(interface_view(ir))
    items = [
        device_summary(r, interfaces_by_device.get(r["id"], []), now, threshold)
        for r in rows
    ]
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        if sort == "last_seen":
            key = [last["sort_seen"], last["id"]]
        elif sort == "name":
            key = [last["name"].lower(), last["id"]]
        else:
            key = [last["state"], last["name"].lower(), last["id"]]
        next_cursor = encode_cursor("devices", scope, key)
    return {"items": items, "nextCursor": next_cursor}


def get_device(conn: sqlite3.Connection, device_id: str) -> dict:
    row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    if row is None:
        raise NotFound("device")
    interfaces = [
        interface_view(r)
        for r in conn.execute(
            "SELECT * FROM interfaces WHERE device_id = ? ORDER BY last_seen DESC, id DESC",
            (device_id,),
        )
    ]
    services = [
        {
            "id": r["id"], "deviceId": r["device_id"], "name": r["name"],
            "localHost": r["local_host"], "localPort": r["local_port"],
            "vpsPort": r["vps_port"], "protocol": r["protocol"],
            "healthPath": r["health_path"], "enabled": bool(r["enabled"]),
            "createdAt": r["created_at"], "updatedAt": r["updated_at"],
        }
        for r in conn.execute(
            "SELECT * FROM services WHERE device_id = ? ORDER BY name", (device_id,)
        )
    ]
    forwards = _forwards_for_device(conn, device_id)
    events = [
        {
            "id": r["id"], "deviceId": r["device_id"], "eventType": r["event_type"],
            "at": r["at"], "detail": json.loads(r["detail"]) if r["detail"] else None,
        }
        for r in conn.execute(
            "SELECT * FROM events WHERE device_id = ? ORDER BY at DESC, id DESC LIMIT 100",
            (device_id,),
        )
    ]
    last_seen = interfaces[0]["lastSeen"] if interfaces else None
    summary = device_summary(
        row,
        interfaces,
        demo_now_iso(conn),
        online_threshold(conn),
    )
    device = {
        **summary,
        "interfaces": interfaces,
        "forwardCount": len(forwards),
        "serviceCount": len(services),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "lastSeen": last_seen,
    }
    return {
        "device": device,
        "interfaces": interfaces,
        "services": services,
        "forwards": forwards,
        "events": events,
    }


def _forwards_for_device(conn: sqlite3.Connection, device_id: str) -> list[dict]:
    settings = get_settings(conn)
    now_ts = parse_iso(demo_now_iso(conn)).timestamp()
    listeners = _listeners_map(conn)
    rows = conn.execute(
        "SELECT f.*, d.name AS device_name FROM forwards f "
        "JOIN devices d ON d.id = f.device_id WHERE f.device_id = ? "
        "ORDER BY f.bind_port",
        (device_id,),
    ).fetchall()
    return [forward_view(r, listeners.get((r["bind_addr"], r["bind_port"])), now_ts, settings) for r in rows]


# ---------------------------------------------------------------------------
# Forward reads
# ---------------------------------------------------------------------------


def list_forwards(conn: sqlite3.Connection, device_id: str | None = None) -> dict:
    settings = get_settings(conn)
    now_ts = parse_iso(demo_now_iso(conn)).timestamp()
    listeners = _listeners_map(conn)
    where = ""
    params: list[Any] = []
    if device_id:
        where = "WHERE f.device_id = ?"
        params.append(device_id)
    rows = conn.execute(
        "SELECT f.*, d.name AS device_name FROM forwards f "
        "JOIN devices d ON d.id = f.device_id " + where + " ORDER BY f.bind_port",
        params,
    ).fetchall()
    declared_ports = {(r["bind_addr"], r["bind_port"]) for r in rows}
    items = [forward_view(r, listeners.get((r["bind_addr"], r["bind_port"])), now_ts, settings) for r in rows]
    unknown = []
    for key, view in listeners.items():
        if key in declared_ports:
            continue
        session = conn.execute(
            "SELECT * FROM ssh_sessions WHERE id = ?", (view.get("sessionId"),)
        ).fetchone() if view.get("sessionId") else None
        unknown.append({
            **view,
            "sourceIp": session["source_ip"] if session else view.get("sourceIp"),
            "startedAt": session["started_at"] if session else None,
        })
    unknown.sort(key=lambda item: item["port"])
    return {"items": items, "unknownListeners": unknown}


def get_forward(conn: sqlite3.Connection, forward_id: str) -> dict:
    row = conn.execute(
        "SELECT f.*, d.name AS device_name FROM forwards f "
        "JOIN devices d ON d.id = f.device_id WHERE f.id = ?",
        (forward_id,),
    ).fetchone()
    if row is None:
        raise NotFound("forward")
    settings = get_settings(conn)
    now_ts = parse_iso(demo_now_iso(conn)).timestamp()
    listener = _listeners_map(conn).get((row["bind_addr"], row["bind_port"]))
    view = forward_view(row, listener, now_ts, settings)
    return {
        "forward": view,
        "listeners": [listener] if listener else [],
        "snippet": view["snippet"],
        "termius": view["termius"],
    }


# ---------------------------------------------------------------------------
# Collectors, audit, status
# ---------------------------------------------------------------------------


def _collector_status(last_seen: str | None, interval: int, now_ts: float) -> str:
    if not last_seen:
        return "offline"
    age = now_ts - parse_iso(last_seen).timestamp()
    if age <= interval * 3:
        return "healthy"
    if age <= interval * 5:
        return "stale"
    return "offline"


def list_collectors(conn: sqlite3.Connection) -> dict:
    now_ts = parse_iso(demo_now_iso(conn)).timestamp()
    items = []
    for row in conn.execute("SELECT * FROM collectors ORDER BY kind, name"):
        status = _collector_status(row["last_seen_at"], row["interval_s"], now_ts)
        items.append({
            "id": row["id"], "name": row["name"], "kind": row["kind"],
            "intervalSeconds": row["interval_s"], "lastSeenAt": row["last_seen_at"],
            "lastError": row["last_error"], "status": status,
            "createdAt": row["created_at"],
        })
    home = next((i for i in items if i["id"] == "home"), None)
    banner = None
    if home and home["status"] != "healthy":
        banner = {
            "level": "warn",
            "code": "collector_degraded",
            "message": (
                f"Home collector is {home['status']} "
                f"(last seen {home['lastSeenAt'] or 'never'}). "
                "Presence data may be stale."
            ),
        }
    return {"items": items, "banner": banner}


def list_audit(
    conn: sqlite3.Connection,
    *,
    entity: str | None = None,
    action: str | None = None,
    limit: int | None = 50,
    cursor: str | None = None,
) -> dict:
    limit = _limit(limit)
    scope = scope_of({"kind": "audit", "entity": entity or "", "action": action or ""})
    where = ["1=1"]
    params: list[Any] = []
    if entity:
        where.append("(entity = ? OR entity LIKE ?)")
        params.extend([entity, f"%{entity}%"])
    if action:
        where.append("action = ?")
        params.append(action)
    if cursor:
        key = decode_cursor(cursor, "audit", scope)
        if len(key) != 2:
            raise InvalidCursor("cursor key has the wrong shape")
        where.append("(at < ? OR (at = ? AND id < ?))")
        params.extend([key[0], key[0], key[1]])
    rows = conn.execute(
        "SELECT * FROM audit WHERE " + " AND ".join(where) +
        " ORDER BY at DESC, id DESC LIMIT ?",
        [*params, limit + 1],
    ).fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = []
    for r in rows:
        items.append({
            "id": r["id"], "at": r["at"], "actor": r["actor"], "action": r["action"],
            "entity": r["entity"],
            "before": json.loads(r["before"]) if r["before"] else None,
            "after": json.loads(r["after"]) if r["after"] else None,
        })
    next_cursor = None
    if has_more and rows:
        next_cursor = encode_cursor("audit", scope, [rows[-1]["at"], rows[-1]["id"]])
    return {"items": items, "nextCursor": next_cursor}


def status_counts(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT "
        "COUNT(*) AS devices, "
        "SUM(CASE WHEN state='online' AND ignored=0 THEN 1 ELSE 0 END) AS online, "
        "SUM(CASE WHEN state='offline' AND ignored=0 THEN 1 ELSE 0 END) AS offline, "
        "SUM(CASE WHEN state='unknown' AND ignored=0 THEN 1 ELSE 0 END) AS unknown, "
        "SUM(CASE WHEN ignored=1 THEN 1 ELSE 0 END) AS ignored "
        "FROM devices"
    ).fetchone()
    active = 0
    settings = get_settings(conn)
    now_ts = parse_iso(demo_now_iso(conn)).timestamp()
    listeners = _listeners_map(conn)
    for f in conn.execute("SELECT * FROM forwards"):
        if status_of(dict(f), listeners.get((f["bind_addr"], f["bind_port"])), now_ts) == "active":
            active += 1
    return {
        "devices": row["devices"] or 0,
        "online": row["online"] or 0,
        "offline": row["offline"] or 0,
        "unknown": row["unknown"] or 0,
        "ignored": row["ignored"] or 0,
        "forwards": conn.execute("SELECT COUNT(*) FROM forwards").fetchone()[0],
        "activeForwards": active,
        "collectors": conn.execute("SELECT COUNT(*) FROM collectors").fetchone()[0],
        "events": conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
    }


# ---------------------------------------------------------------------------
# Writes (atlas-apply only)
# ---------------------------------------------------------------------------


def audit(conn: sqlite3.Connection, actor: str, action: str, entity: str,
          before: Any = None, after: Any = None) -> None:
    conn.execute(
        "INSERT INTO audit (at, actor, action, entity, before, after) VALUES (?,?,?,?,?,?)",
        (
            now_iso(), actor, action, entity,
            json.dumps(before, sort_keys=True) if before is not None else None,
            json.dumps(after, sort_keys=True) if after is not None else None,
        ),
    )


def insert_event(conn: sqlite3.Connection, device_id: str | None, event_type: str,
                 detail: dict | None = None, at: str | None = None) -> None:
    conn.execute(
        "INSERT INTO events (device_id, event_type, at, detail) VALUES (?,?,?,?)",
        (device_id, event_type, at or demo_now_iso(conn),
         json.dumps(detail, sort_keys=True) if detail is not None else None),
    )


def recompute_presence(
    conn: sqlite3.Connection,
    *,
    only_ids: list[str] | None = None,
) -> list[dict]:
    now = demo_now_iso(conn)
    threshold = online_threshold(conn)
    if only_ids:
        marks = ",".join("?" for _ in only_ids)
        rows = conn.execute(
            f"SELECT id, state, ignored FROM devices WHERE id IN ({marks})", only_ids
        ).fetchall()
    else:
        rows = conn.execute("SELECT id, state, ignored FROM devices").fetchall()
    transitions: list[dict] = []
    for row in rows:
        interfaces = [
            {"last_seen": r["last_seen"]}
            for r in conn.execute(
                "SELECT last_seen FROM interfaces WHERE device_id = ?", (row["id"],)
            )
        ]
        new_state = compute_state(interfaces, now, threshold)
        if new_state != row["state"]:
            conn.execute(
                "UPDATE devices SET state = ?, updated_at = ? WHERE id = ?",
                (new_state, now, row["id"]),
            )
            insert_event(conn, row["id"], new_state, {"from": row["state"], "to": new_state}, now)
            transitions.append({"deviceId": row["id"], "from": row["state"], "to": new_state})
    return transitions


def touch_collector(conn: sqlite3.Connection, collector_id: str, *,
                    name: str | None = None, kind: str = "collector",
                    at: str | None = None, error: str | None = None) -> None:
    stamp = at or demo_now_iso(conn)
    row = conn.execute("SELECT id FROM collectors WHERE id = ?", (collector_id,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO collectors (id, name, kind, interval_s, last_seen_at, last_error, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (collector_id, name or collector_id, kind, 60, stamp, error, stamp),
        )
    else:
        conn.execute(
            "UPDATE collectors SET last_seen_at = ?, last_error = ? WHERE id = ?",
            (stamp, error, collector_id),
        )


def upsert_interface(conn: sqlite3.Connection, device_id: str, data: dict) -> str:
    """Upsert by (device, ip, network_type); returns the interface id."""
    from ..core.ids import new_ulid

    existing = conn.execute(
        "SELECT * FROM interfaces WHERE device_id = ? AND ip = ? AND network_type = ?",
        (device_id, data["ip"], data["network_type"]),
    ).fetchone()
    stamp = data.get("last_seen") or demo_now_iso(conn)
    if existing:
        conn.execute(
            "UPDATE interfaces SET last_seen = ?, mac = COALESCE(?, mac), "
            "confidence = ?, source = ? WHERE id = ?",
            (stamp, data.get("mac"), data.get("confidence", existing["confidence"]),
             data.get("source", existing["source"]), existing["id"]),
        )
        return existing["id"]
    iface_id = data.get("id") or new_ulid()
    conn.execute(
        "INSERT INTO interfaces (id, device_id, mac, ip, network_type, segment, source, "
        "confidence, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            iface_id, device_id, data.get("mac"), data["ip"], data["network_type"],
            data.get("segment", "home"), data.get("source", "arp"),
            data.get("confidence", 1.0), data.get("first_seen", stamp), stamp,
        ),
    )
    return iface_id


def upsert_service(conn: sqlite3.Connection, device_id: str, data: dict) -> str:
    from ..core.ids import new_ulid

    stamp = demo_now_iso(conn)
    existing = conn.execute(
        "SELECT id FROM services WHERE device_id = ? AND name = ? AND local_port = ?",
        (device_id, data["name"], data["local_port"]),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE services SET local_host = ?, vps_port = COALESCE(?, vps_port), "
            "protocol = ?, health_path = COALESCE(?, health_path), enabled = 1, "
            "updated_at = ? WHERE id = ?",
            (
                data.get("local_host", "127.0.0.1"), data.get("vps_port"),
                data.get("protocol", "tcp"), data.get("health_path"),
                stamp, existing["id"],
            ),
        )
        return existing["id"]
    service_id = data.get("id") or new_ulid()
    conn.execute(
        "INSERT INTO services (id, device_id, name, local_host, local_port, vps_port, "
        "protocol, health_path, enabled, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,1,?,?)",
        (
            service_id, device_id, data["name"], data.get("local_host", "127.0.0.1"),
            data["local_port"], data.get("vps_port"), data.get("protocol", "tcp"),
            data.get("health_path"), stamp, stamp,
        ),
    )
    return service_id


def create_device(conn: sqlite3.Connection, data: dict) -> str:
    from ..core.ids import new_ulid

    device_id = data.get("id") or new_ulid()
    stamp = data.get("created_at") or demo_now_iso(conn)
    conn.execute(
        "INSERT INTO devices (id, name, kind, notes, ignored, state, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            device_id, data["name"], data.get("kind", "unknown"), data.get("notes", ""),
            int(data.get("ignored", False)), data.get("state", "unknown"), stamp, stamp,
        ),
    )
    return device_id


def find_device_by_mac(conn: sqlite3.Connection, mac: str) -> dict | None:
    row = conn.execute(
        "SELECT d.* FROM devices d JOIN interfaces i ON i.device_id = d.id "
        "WHERE i.mac = ? ORDER BY i.last_seen DESC LIMIT 1",
        (mac,),
    ).fetchone()
    return row_dict(row)


def find_recent_ip(
    conn: sqlite3.Connection, ip: str, segment: str, now: str, hours: int = 24
) -> dict | None:
    cutoff = parse_iso(now).timestamp() - hours * 3600
    rows = conn.execute(
        "SELECT i.*, d.name AS device_name FROM interfaces i "
        "JOIN devices d ON d.id = i.device_id WHERE i.ip = ? AND i.segment = ? "
        "ORDER BY i.last_seen DESC",
        (ip, segment),
    ).fetchall()
    for row in rows:
        if parse_iso(row["last_seen"]).timestamp() >= cutoff:
            return row_dict(row)
    return None


def create_forward(conn: sqlite3.Connection, data: dict, actor: str,
                   forward_id: str | None = None) -> str:
    from ..core.ids import new_ulid

    device = conn.execute("SELECT * FROM devices WHERE id = ?", (data["deviceId"],)).fetchone()
    if device is None:
        raise NotFound("device")
    duplicate = conn.execute(
        "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
        (data["bindAddr"], data["bindPort"]),
    ).fetchone()
    if duplicate:
        raise Conflict("bind address and port are already declared")
    listener = conn.execute(
        "SELECT 1 FROM listeners WHERE bind_addr = ? AND port = ?",
        (data["bindAddr"], data["bindPort"]),
    ).fetchone()
    if listener:
        raise Conflict("bind address and port already have an observed listener")
    stamp = demo_now_iso(conn)
    forward_id = forward_id or new_ulid()
    conn.execute(
        "INSERT INTO forwards (id, device_id, direction, bind_addr, bind_port, target_host, "
        "target_port, protocol, enabled, desired_state, last_verified_at, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,NULL,?,?)",
        (
            forward_id, data["deviceId"], data.get("direction", "remote"),
            data["bindAddr"], data["bindPort"], data.get("targetHost", "127.0.0.1"),
            data["targetPort"], data.get("protocol", "tcp"),
            int(data.get("enabled", True)), "up", stamp, stamp,
        ),
    )
    audit(conn, actor, "forward.create", forward_id, None, {
        "deviceId": data["deviceId"], "bindAddr": data["bindAddr"],
        "bindPort": data["bindPort"], "targetHost": data.get("targetHost"),
        "targetPort": data["targetPort"], "protocol": data.get("protocol", "tcp"),
    })
    return forward_id


def verify_forward(conn: sqlite3.Connection, forward_id: str) -> dict:
    row = conn.execute(
        "SELECT f.*, d.name AS device_name FROM forwards f "
        "JOIN devices d ON d.id = f.device_id WHERE f.id = ?",
        (forward_id,),
    ).fetchone()
    if row is None:
        raise NotFound("forward")
    listener = conn.execute(
        "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?",
        (row["bind_addr"], row["bind_port"]),
    ).fetchone()
    stamp = demo_now_iso(conn)
    settings = get_settings(conn)
    status = status_of(dict(row), listener_view(listener), parse_iso(stamp).timestamp())
    conn.execute(
        "UPDATE forwards SET last_verified_at = ?, updated_at = ? WHERE id = ?",
        (stamp, stamp, forward_id),
    )
    insert_event(conn, row["device_id"], "forward.verify", {
        "forwardId": forward_id, "bindPort": row["bind_port"], "status": status,
    }, stamp)
    return {
        "forwardId": forward_id, "status": status,
        "listener": listener_view(listener),
        "observed": listener is not None,
        "snippet": forward_view(row, listener_view(listener), parse_iso(stamp).timestamp(), settings)["snippet"],
    }


def disable_forward(conn: sqlite3.Connection, forward_id: str, actor: str) -> dict:
    row = conn.execute("SELECT * FROM forwards WHERE id = ?", (forward_id,)).fetchone()
    if row is None:
        raise NotFound("forward")
    before = dict(row)
    listener = conn.execute(
        "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?",
        (row["bind_addr"], row["bind_port"]),
    ).fetchone()
    stamp = demo_now_iso(conn)
    conn.execute(
        "UPDATE forwards SET desired_state = 'down', last_verified_at = ?, updated_at = ? WHERE id = ?",
        (stamp, stamp, forward_id),
    )
    after = dict(conn.execute("SELECT * FROM forwards WHERE id = ?", (forward_id,)).fetchone())
    audit(conn, actor, "forward.disable", forward_id, before, after)
    status = "still_listening" if listener else "down"
    insert_event(conn, row["device_id"], "forward.disable", {
        "forwardId": forward_id, "status": status,
    }, stamp)
    return {"forwardId": forward_id, "status": status, "listener": listener_view(listener)}


def delete_forward(conn: sqlite3.Connection, forward_id: str, actor: str) -> dict:
    row = conn.execute("SELECT * FROM forwards WHERE id = ?", (forward_id,)).fetchone()
    if row is None:
        raise NotFound("forward")
    before = dict(row)
    listener = conn.execute(
        "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?",
        (row["bind_addr"], row["bind_port"]),
    ).fetchone()
    stamp = demo_now_iso(conn)
    if listener:
        conn.execute(
            "UPDATE forwards SET desired_state = 'down', enabled = 0, last_verified_at = ?, "
            "updated_at = ? WHERE id = ?",
            (stamp, stamp, forward_id),
        )
        after = dict(conn.execute("SELECT * FROM forwards WHERE id = ?", (forward_id,)).fetchone())
        audit(conn, actor, "forward.delete", forward_id, before, after)
        return {
            "forwardId": forward_id, "deleted": False, "status": "still_listening",
            "message": "listener is still present; disconnect the SSH session first",
            "listener": listener_view(listener),
        }
    conn.execute("DELETE FROM forwards WHERE id = ?", (forward_id,))
    audit(conn, actor, "forward.delete", forward_id, before, None)
    return {"forwardId": forward_id, "deleted": True, "status": "deleted"}


def rename_device(conn: sqlite3.Connection, device_id: str, name: str, actor: str) -> dict:
    row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    if row is None:
        raise NotFound("device")
    before = {"name": row["name"]}
    stamp = demo_now_iso(conn)
    conn.execute("UPDATE devices SET name = ?, updated_at = ? WHERE id = ?", (name, stamp, device_id))
    audit(conn, actor, "device.rename", device_id, before, {"name": name})
    return {"deviceId": device_id, "name": name}


def set_ignored(conn: sqlite3.Connection, device_id: str, ignored: bool, actor: str) -> dict:
    row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    if row is None:
        raise NotFound("device")
    before = {"ignored": bool(row["ignored"])}
    stamp = demo_now_iso(conn)
    conn.execute(
        "UPDATE devices SET ignored = ?, updated_at = ? WHERE id = ?",
        (int(ignored), stamp, device_id),
    )
    audit(conn, actor, "device.ignore" if ignored else "device.unignore", device_id,
          before, {"ignored": ignored})
    return {"deviceId": device_id, "ignored": ignored}


def merge_devices(conn: sqlite3.Connection, target_id: str, source_id: str, actor: str) -> dict:
    if target_id == source_id:
        raise FieldInvalid("sourceId and targetId must differ")
    source = conn.execute("SELECT * FROM devices WHERE id = ?", (source_id,)).fetchone()
    target = conn.execute("SELECT * FROM devices WHERE id = ?", (target_id,)).fetchone()
    if source is None or target is None:
        raise NotFound("device")
    interfaces = [dict(r) for r in conn.execute(
        "SELECT * FROM interfaces WHERE device_id = ?", (source_id,))]
    services = [dict(r) for r in conn.execute(
        "SELECT * FROM services WHERE device_id = ?", (source_id,))]
    forwards = [dict(r) for r in conn.execute(
        "SELECT * FROM forwards WHERE device_id = ?", (source_id,))]
    stamp = demo_now_iso(conn)
    moved_interfaces = 0
    for iface in interfaces:
        clash = conn.execute(
            "SELECT id, last_seen FROM interfaces WHERE device_id = ? AND ip = ? AND network_type = ?",
            (target_id, iface["ip"], iface["network_type"]),
        ).fetchone()
        if clash:
            newest = max(iface["last_seen"], clash["last_seen"])
            conn.execute("UPDATE interfaces SET last_seen = ? WHERE id = ?", (newest, clash["id"]))
            conn.execute("DELETE FROM interfaces WHERE id = ?", (iface["id"],))
        else:
            conn.execute("UPDATE interfaces SET device_id = ? WHERE id = ?",
                         (target_id, iface["id"]))
            moved_interfaces += 1
    moved_services = 0
    for svc in services:
        clash = conn.execute(
            "SELECT id FROM services WHERE device_id = ? AND name = ? AND local_port = ?",
            (target_id, svc["name"], svc["local_port"]),
        ).fetchone()
        if clash:
            conn.execute("DELETE FROM services WHERE id = ?", (svc["id"],))
        else:
            conn.execute("UPDATE services SET device_id = ?, updated_at = ? WHERE id = ?",
                         (target_id, stamp, svc["id"]))
            moved_services += 1
    for fwd in forwards:
        conn.execute("UPDATE forwards SET device_id = ?, updated_at = ? WHERE id = ?",
                     (target_id, stamp, fwd["id"]))
    conn.execute(
        "UPDATE devices SET updated_at = ? WHERE id = ?", (stamp, target_id)
    )
    conn.execute("DELETE FROM devices WHERE id = ?", (source_id,))
    before = {
        "target": target["id"], "source": source["id"],
        "interfaces": len(interfaces), "services": len(services), "forwards": len(forwards),
    }
    after = {
        "target": target["id"], "sourceDeleted": source["id"],
        "movedInterfaces": moved_interfaces, "movedServices": moved_services,
        "movedForwards": len(forwards),
    }
    audit(conn, actor, "device.merge", target_id, before, after)
    return {"targetId": target_id, "sourceId": source_id,
            "movedInterfaces": moved_interfaces, "movedServices": moved_services,
            "movedForwards": len(forwards)}


def split_device(conn: sqlite3.Connection, source_id: str, interface_id: str,
                 name: str, kind: str | None, actor: str) -> dict:
    from ..core.ids import new_ulid

    source = conn.execute("SELECT * FROM devices WHERE id = ?", (source_id,)).fetchone()
    iface = conn.execute(
        "SELECT * FROM interfaces WHERE id = ? AND device_id = ?", (interface_id, source_id)
    ).fetchone()
    if source is None:
        raise NotFound("device")
    if iface is None:
        raise NotFound("interface")
    stamp = demo_now_iso(conn)
    new_id = new_ulid()
    conn.execute(
        "INSERT INTO devices (id, name, kind, notes, ignored, state, created_at, updated_at) "
        "VALUES (?,?,?,?,0,'unknown',?,?)",
        (new_id, name, kind or "other", "Split from " + source["name"], stamp, stamp),
    )
    conn.execute("UPDATE interfaces SET device_id = ? WHERE id = ?", (new_id, interface_id))
    conn.execute("UPDATE devices SET updated_at = ? WHERE id = ?", (stamp, source_id))
    before = {"deviceId": source_id, "interfaceId": interface_id,
              "interface": dict(iface)}
    after = {"deviceId": new_id, "name": name, "kind": kind or "other"}
    audit(conn, actor, "device.split", new_id, before, after)
    return {"deviceId": new_id, "sourceId": source_id, "interfaceId": interface_id}


def attach_listener(conn: sqlite3.Connection, data: dict) -> dict:
    from ..core.ids import new_ulid

    stamp = demo_now_iso(conn)
    session_id = data.get("sessionId")
    if session_id:
        existing = conn.execute("SELECT id FROM ssh_sessions WHERE id = ?", (session_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE ssh_sessions SET ssh_user = ?, source_ip = ?, pid = ?, last_seen = ? "
                "WHERE id = ?",
                (data.get("sshUser", "pedro"), data.get("sourceIp"), data.get("pid"), stamp, session_id),
            )
        else:
            conn.execute(
                "INSERT INTO ssh_sessions (id, ssh_user, source_ip, pid, started_at, last_seen, raw) "
                "VALUES (?,?,?,?,?,?,?)",
                (session_id, data.get("sshUser", "pedro"), data.get("sourceIp"),
                 data.get("pid"), stamp, stamp, json.dumps(data, sort_keys=True)),
            )
    conn.execute(
        "INSERT INTO listeners (bind_addr, port, pid, ssh_user, session_id, observed_at) "
        "VALUES (?,?,?,?,?,?) ON CONFLICT(bind_addr, port) DO UPDATE SET "
        "pid = excluded.pid, ssh_user = excluded.ssh_user, "
        "session_id = excluded.session_id, observed_at = excluded.observed_at",
        (
            data.get("bindAddr", "127.0.0.1"), int(data["port"]), data.get("pid"),
            data.get("sshUser", "pedro"), session_id, stamp,
        ),
    )
    # An observed listener is a real read-back for any declaration on that port.
    # It never invents success: status still requires the listener to be present.
    for forward in conn.execute(
        "SELECT id, device_id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
        (data.get("bindAddr", "127.0.0.1"), int(data["port"])),
    ).fetchall():
        conn.execute(
            "UPDATE forwards SET last_verified_at = ?, updated_at = ? WHERE id = ?",
            (stamp, stamp, forward["id"]),
        )
        insert_event(conn, forward["device_id"], "forward.verify", {
            "forwardId": forward["id"], "bindPort": int(data["port"]),
            "status": "active", "source": "listener.attach",
        }, stamp)
    insert_event(conn, None, "listener.attached",
                 {"port": int(data["port"]), "sshUser": data.get("sshUser"),
                  "sessionId": session_id}, stamp)
    return {"port": int(data["port"]), "action": "attach", "observedAt": stamp}


def detach_listener(conn: sqlite3.Connection, data: dict) -> dict:
    stamp = demo_now_iso(conn)
    conn.execute(
        "DELETE FROM listeners WHERE bind_addr = ? AND port = ?",
        (data.get("bindAddr", "127.0.0.1"), int(data["port"])),
    )
    insert_event(conn, None, "listener.detached", {"port": int(data["port"])}, stamp)
    return {"port": int(data["port"]), "action": "detach", "observedAt": stamp}


def set_clock_offset(conn: sqlite3.Connection, advance_seconds: int) -> dict:
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'demo_clock_offset_s'"
    ).fetchone()
    current = int(row[0]) if row else 0
    new_offset = current + int(advance_seconds)
    conn.execute(
        "INSERT INTO settings (key, value) VALUES ('demo_clock_offset_s', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(new_offset),),
    )
    transitions = recompute_presence(conn)
    return {"clockOffsetSeconds": new_offset,
            "advancedSeconds": int(advance_seconds),
            "transitions": len(transitions)}


def last_command(jobs_path) -> dict | None:
    from .db import connect_jobs

    try:
        conn = connect_jobs(jobs_path)
    except (sqlite3.DatabaseError, LibraryOffline):
        return None
    try:
        row = conn.execute(
            "SELECT * FROM commands ORDER BY created_at DESC, id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"], "kind": row["kind"], "status": row["status"],
            "createdAt": row["created_at"], "updatedAt": row["updated_at"],
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "problem": json.loads(row["problem_json"]) if row["problem_json"] else None,
        }
    finally:
        conn.close()
