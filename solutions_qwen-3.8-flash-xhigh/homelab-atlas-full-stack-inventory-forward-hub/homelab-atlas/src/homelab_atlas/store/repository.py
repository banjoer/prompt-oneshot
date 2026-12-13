"""Read models and shared row helpers.

All read functions take an open app.db connection. They never write.
"""

from __future__ import annotations

import json
from datetime import timedelta

from homelab_atlas.core.forwards import compute_status, snippet, termius
from homelab_atlas.core.presence import is_intermittent
from homelab_atlas.core.time import iso, parse_iso, utc_now_ms

_DEVICE_COLUMNS = (
    "id, name, kind, notes, ignored, state, created_at, updated_at"
)


def _now(conn):
    row = conn.execute("SELECT value FROM settings WHERE key = 'demo_clock_offset_s'").fetchone()
    offset = int(row[0]) if row and row[0] else 0
    return utc_now_ms() + timedelta(seconds=offset)


def demo_now(conn):
    """Server time including the demo clock offset."""
    return _now(conn)


def demo_iso(conn) -> str:
    return iso(_now(conn))


def get_setting(conn, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def settings_map(conn) -> dict[str, str]:
    return {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM settings")}


def _intersect(values: list[str]) -> str:
    for candidate in ("home", "vps", "other"):
        if candidate in values:
            return candidate
    return "other"


def interface_view(row) -> dict:
    return {
        "id": row["id"],
        "type": row["network_type"],
        "ip": row["ip"],
        "mac": row["mac"],
        "segment": row["segment"],
        "source": row["source"],
        "confidence": float(row["confidence"]),
        "lastSeen": row["last_seen"],
        "firstSeen": row["first_seen"],
    }


def _interfaces_for(conn, device_ids: list[str]) -> dict[str, list]:
    if not device_ids:
        return {}
    placeholders = ",".join("?" for _ in device_ids)
    rows = conn.execute(
        f"SELECT * FROM interfaces WHERE device_id IN ({placeholders})"
        " ORDER BY last_seen DESC, id ASC",
        device_ids,
    ).fetchall()
    grouped: dict[str, list] = {}
    for row in rows:
        grouped.setdefault(row["device_id"], []).append(row)
    return grouped


def _counts_for(conn, table: str, device_ids: list[str]) -> dict[str, int]:
    if not device_ids:
        return {}
    placeholders = ",".join("?" for _ in device_ids)
    rows = conn.execute(
        f"SELECT device_id, COUNT(*) AS n FROM {table} WHERE device_id IN ({placeholders})"
        " GROUP BY device_id",
        device_ids,
    ).fetchall()
    return {row["device_id"]: int(row["n"]) for row in rows}


def load_devices(conn) -> list[dict]:
    """Load every device with its interfaces and counts using two extra queries."""
    rows = conn.execute(f"SELECT {_DEVICE_COLUMNS} FROM devices").fetchall()
    device_ids = [row["id"] for row in rows]
    by_device = _interfaces_for(conn, device_ids)
    forward_counts = _counts_for(conn, "forwards", device_ids)
    service_counts = _counts_for(conn, "services", device_ids)
    now = _now(conn)
    threshold_row = conn.execute(
        "SELECT value FROM settings WHERE key = 'online_threshold_s'"
    ).fetchone()
    threshold = int(threshold_row[0]) if threshold_row and threshold_row[0] else 300

    result = []
    for row in rows:
        ifaces = by_device.get(row["id"], [])
        last_seen = max((i["last_seen"] for i in ifaces), default=row["updated_at"])
        iface_dicts = [dict(i) for i in ifaces]
        result.append(
            {
                "id": row["id"],
                "name": row["name"],
                "kind": row["kind"],
                "state": row["state"],
                "ignored": bool(row["ignored"]),
                "segment": _intersect([i["segment"] for i in ifaces]),
                "lastSeen": last_seen,
                "intermittent": is_intermittent(row["state"] == "online", iface_dicts, now, threshold),
                "needsReview": any(float(i["confidence"]) < 0.999 for i in ifaces),
                "interfaces": [interface_view(i) for i in ifaces],
                "forwardCount": forward_counts.get(row["id"], 0),
                "serviceCount": service_counts.get(row["id"], 0),
                "createdAt": row["created_at"],
                "notes": row["notes"],
            }
        )
    return result


_STATE_ORDER = {"online": 0, "offline": 1, "unknown": 2}


def sort_devices(items: list[dict], sort: str) -> list[dict]:
    if sort == "name":
        return sorted(items, key=lambda d: (d["name"].lower(), d["id"]))
    if sort == "state":
        return sorted(
            items,
            key=lambda d: (_STATE_ORDER.get(d["state"], 9), _neg_last_seen(d), d["id"]),
        )
    ordered = sorted(items, key=lambda d: d["id"], reverse=True)
    ordered.sort(key=_neg_last_seen)
    return ordered


def _neg_last_seen(device: dict) -> float:
    parsed = parse_iso(device["lastSeen"])
    return -parsed.timestamp() if parsed else 0.0


def filter_devices(
    items: list[dict],
    *,
    q: str | None = None,
    state: str | None = None,
    segment: str | None = None,
    kind: str | None = None,
    include_ignored: bool = False,
) -> list[dict]:
    needle = (q or "").strip().lower()
    filtered = []
    for device in items:
        if not include_ignored and device["ignored"]:
            continue
        if state and device["state"] != state:
            continue
        if segment and device["segment"] != segment:
            continue
        if kind and device["kind"] != kind:
            continue
        if needle:
            haystack = [device["name"], device["notes"], device["kind"]]
            for iface in device["interfaces"]:
                haystack.append(iface["ip"])
                haystack.append(iface["mac"] or "")
            if not any(needle in str(value).lower() for value in haystack):
                continue
        filtered.append(device)
    return filtered


def get_device(conn, device_id: str):
    return conn.execute(f"SELECT {_DEVICE_COLUMNS} FROM devices WHERE id = ?", (device_id,)).fetchone()


def device_interfaces(conn, device_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM interfaces WHERE device_id = ? ORDER BY last_seen DESC, id ASC",
        (device_id,),
    ).fetchall()
    return [interface_view(row) for row in rows]


def device_services(conn, device_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM services WHERE device_id = ? ORDER BY name ASC", (device_id,)
    ).fetchall()
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "localHost": row["local_host"],
            "localPort": int(row["local_port"]),
            "vpsPort": row["vps_port"],
            "protocol": row["protocol"],
            "healthPath": row["health_path"],
            "enabled": bool(row["enabled"]),
        }
        for row in rows
    ]


def device_events(conn, device_id: str, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM events WHERE device_id = ? ORDER BY at ASC, id ASC LIMIT ?",
        (device_id, limit),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "type": row["event_type"],
            "at": row["at"],
            "detail": json.loads(row["detail"]) if row["detail"] else None,
        }
        for row in rows
    ]


def listeners_map(conn) -> dict[tuple[str, int], dict]:
    rows = conn.execute("SELECT * FROM listeners").fetchall()
    return {(row["bind_addr"], int(row["port"])): listener_view(row) for row in rows}


def listener_view(row) -> dict:
    return {
        "bindAddr": row["bind_addr"],
        "port": int(row["port"]),
        "pid": row["pid"],
        "sshUser": row["ssh_user"],
        "sessionId": row["session_id"],
        "observedAt": row["observed_at"],
    }


def forward_view(conn, row, *, now=None, vps_host: str | None = None, ssh_user: str | None = None) -> dict:
    now = now or _now(conn)
    vps_host = vps_host or get_setting(conn, "vps_host", "vps.local") or "vps.local"
    ssh_user = ssh_user or get_setting(conn, "ssh_user", "pedro") or "pedro"
    listener = conn.execute(
        "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?",
        (row["bind_addr"], row["bind_port"]),
    ).fetchone()
    status = compute_status(
        desired_state=row["desired_state"],
        last_verified_at=row["last_verified_at"],
        created_at=row["created_at"],
        has_listener=listener is not None,
        enabled=bool(row["enabled"]),
        now=now,
    )
    return {
        "id": row["id"],
        "deviceId": row["device_id"],
        "deviceName": row["device_name"] if "device_name" in row.keys() else _device_name(conn, row["device_id"]),
        "direction": row["direction"],
        "bindAddr": row["bind_addr"],
        "bindPort": int(row["bind_port"]),
        "targetHost": row["target_host"],
        "targetPort": int(row["target_port"]),
        "protocol": row["protocol"],
        "enabled": bool(row["enabled"]),
        "desiredState": row["desired_state"],
        "status": status,
        "listener": listener_view(listener) if listener is not None else None,
        "snippet": snippet(row["bind_port"], row["target_host"], row["target_port"], ssh_user, vps_host),
        "termius": termius(row["bind_port"], row["target_host"], row["target_port"], vps_host),
        "updatedAt": row["updated_at"],
        "lastVerifiedAt": row["last_verified_at"],
        "createdAt": row["created_at"],
    }


def _device_name(conn, device_id: str) -> str:
    row = conn.execute("SELECT name FROM devices WHERE id = ?", (device_id,)).fetchone()
    return row["name"] if row else "unknown"


def forwards_for_device(conn, device_id: str, *, vps_host=None, ssh_user=None) -> list[dict]:
    rows = conn.execute(
        "SELECT f.*, d.name AS device_name FROM forwards f JOIN devices d ON d.id = f.device_id"
        " WHERE f.device_id = ? ORDER BY f.bind_port ASC",
        (device_id,),
    ).fetchall()
    now = _now(conn)
    return [forward_view(conn, row, now=now, vps_host=vps_host, ssh_user=ssh_user) for row in rows]


def all_forwards(conn, *, device_id: str | None = None, vps_host=None, ssh_user=None) -> list[dict]:
    if device_id:
        rows = conn.execute(
            "SELECT f.*, d.name AS device_name FROM forwards f JOIN devices d ON d.id = f.device_id"
            " WHERE f.device_id = ? ORDER BY f.bind_port ASC",
            (device_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT f.*, d.name AS device_name FROM forwards f JOIN devices d ON d.id = f.device_id"
            " ORDER BY f.bind_port ASC"
        ).fetchall()
    now = _now(conn)
    return [forward_view(conn, row, now=now, vps_host=vps_host, ssh_user=ssh_user) for row in rows]


def unknown_listeners(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT l.* FROM listeners l LEFT JOIN forwards f"
        " ON f.bind_addr = l.bind_addr AND f.bind_port = l.port"
        " WHERE f.id IS NULL ORDER BY l.port ASC"
    ).fetchall()
    now = _now(conn)
    views = []
    for row in rows:
        view = listener_view(row)
        seen = parse_iso(row["observed_at"])
        view["ageSeconds"] = int((now - seen).total_seconds()) if seen else None
        views.append(view)
    return views


def collector_views(conn) -> tuple[list[dict], str | None]:
    rows = conn.execute("SELECT * FROM collectors ORDER BY name ASC").fetchall()
    now = _now(conn)
    items = []
    home_healthy = True
    for row in rows:
        interval = int(row["interval_s"]) or 60
        last = parse_iso(row["last_seen_at"])
        age = int((now - last).total_seconds()) if last else None
        if age is None or age > interval * 5:
            status = "offline"
        elif age > interval * 3:
            status = "stale"
        else:
            status = "healthy"
        if row["id"] == "home" and status != "healthy":
            home_healthy = False
        items.append(
            {
                "id": row["id"],
                "name": row["name"],
                "kind": row["kind"],
                "intervalSeconds": interval,
                "lastSeenAt": row["last_seen_at"],
                "ageSeconds": age,
                "status": status,
                "lastError": row["last_error"],
            }
        )
    banner = None if home_healthy else "The home collector is not healthy — inventory may be stale."
    return items, banner


def audit_entry(row) -> dict:
    return {
        "id": row["id"],
        "at": row["at"],
        "actor": row["actor"],
        "action": row["action"],
        "entity": row["entity"],
        "before": json.loads(row["before"]) if row["before"] else None,
        "after": json.loads(row["after"]) if row["after"] else None,
    }


def command_view(row) -> dict:
    return {
        "id": row["id"],
        "status": row["status"],
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
        "problem": json.loads(row["problem_json"]) if row["problem_json"] else None,
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "kind": row["kind"],
        "endpoint": row["endpoint"],
    }


def insert_audit(conn, *, actor: str, action: str, entity: str, before=None, after=None) -> None:
    conn.execute(
        "INSERT INTO audit(at, actor, action, entity, before, after) VALUES(?, ?, ?, ?, ?, ?)",
        (
            iso(_db_now(conn)),
            actor,
            action,
            entity,
            json.dumps(before, separators=(",", ":")) if before is not None else None,
            json.dumps(after, separators=(",", ":")) if after is not None else None,
        ),
    )


def _db_now(conn):
    return _now(conn)


def status_counts(conn) -> dict:
    devices = conn.execute("SELECT COUNT(*) AS n FROM devices").fetchone()["n"]
    online = conn.execute("SELECT COUNT(*) AS n FROM devices WHERE state = 'online'").fetchone()["n"]
    offline = conn.execute("SELECT COUNT(*) AS n FROM devices WHERE state = 'offline'").fetchone()["n"]
    unknown = conn.execute("SELECT COUNT(*) AS n FROM devices WHERE state = 'unknown'").fetchone()["n"]
    ignored = conn.execute("SELECT COUNT(*) AS n FROM devices WHERE ignored = 1").fetchone()["n"]
    forwards = conn.execute("SELECT COUNT(*) AS n FROM forwards").fetchone()["n"]
    needs_review = conn.execute(
        "SELECT COUNT(DISTINCT device_id) AS n FROM interfaces WHERE confidence < 0.999"
    ).fetchone()["n"]
    unknown_devices = conn.execute(
        "SELECT COUNT(*) AS n FROM devices WHERE kind = 'unknown'"
    ).fetchone()["n"]
    listeners = conn.execute("SELECT COUNT(*) AS n FROM listeners").fetchone()["n"]
    active = 0
    for forward in all_forwards(conn):
        if forward["status"] == "active":
            active += 1
    return {
        "devices": int(devices),
        "online": int(online),
        "offline": int(offline),
        "unknown": int(unknown),
        "ignored": int(ignored),
        "forwards": int(forwards),
        "activeForwards": active,
        "needsReview": int(needs_review),
        "unknownDevices": int(unknown_devices),
        "listeners": int(listeners),
    }
