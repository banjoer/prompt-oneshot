"""Asynchronous command handlers executed by the atlas-apply seat."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable

from ..core.forwards import (
    DeclarationInvalid,
    normalize_declaration,
    observed_listener,
    status_for,
)
from ..core.ids import new_ulid
from ..core.presence import recompute
from ..core.time import iso_now
from ..log import get
from ..settings import Settings
from ..store.db import connect_write
from ..store.repository import (
    audit,
    clock_offset,
    event,
    get_setting,
    set_setting,
)
from .verify import verify_forward

log = get("pipeline.commands")


def _forward_snapshot(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "deviceId": row["device_id"],
        "direction": row["direction"],
        "bindAddr": row["bind_addr"],
        "bindPort": int(row["bind_port"]),
        "targetHost": row["target_host"],
        "targetPort": int(row["target_port"]),
        "protocol": row["protocol"],
        "enabled": bool(row["enabled"]),
        "desiredState": row["desired_state"],
        "lastVerifiedAt": row["last_verified_at"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _device_snapshot(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "notes": row["notes"],
        "ignored": bool(row["ignored"]),
        "state": row["state"],
    }


def _threshold(conn: sqlite3.Connection) -> int:
    raw = get_setting(conn, "online_threshold_s", "300")
    try:
        return int(raw or 300)
    except (TypeError, ValueError):
        return 300


def _patch_device(conn: sqlite3.Connection, payload: dict[str, Any], now: str) -> dict[str, Any]:
    device_id = str(payload.get("deviceId") or "")
    row = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    if row is None:
        raise ValueError("device not found")
    before = _device_snapshot(row)
    actor = str(payload.get("actor") or "admin")
    changed = False
    if "name" in payload and payload["name"] is not None:
        name = str(payload["name"]).strip()
        if not name:
            raise ValueError("name must not be empty")
        if name != row["name"]:
            conn.execute(
                "UPDATE devices SET name=?, updated_at=? WHERE id=?", (name, now, device_id)
            )
            audit(conn, now, actor, "rename", f"device:{device_id}", before, {**before, "name": name})
            event(conn, now, device_id, "renamed", {"from": row["name"], "to": name})
            changed = True
    if "ignored" in payload and payload["ignored"] is not None:
        ignored = 1 if bool(payload["ignored"]) else 0
        if ignored != int(row["ignored"]):
            conn.execute(
                "UPDATE devices SET ignored=?, updated_at=? WHERE id=?", (ignored, now, device_id)
            )
            action = "ignore" if ignored else "unignore"
            audit(
                conn,
                now,
                actor,
                action,
                f"device:{device_id}",
                before,
                {**before, "ignored": bool(ignored)},
            )
            changed = True
    if not changed:
        conn.execute("UPDATE devices SET updated_at=? WHERE id=?", (now, device_id))
    after = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    return {"device": _device_snapshot(after)}


def _merge_devices(conn: sqlite3.Connection, payload: dict[str, Any], now: str) -> dict[str, Any]:
    target_id = str(payload.get("targetId") or "")
    source_id = str(payload.get("sourceId") or "")
    if not target_id or not source_id or target_id == source_id:
        raise ValueError("merge requires distinct targetId and sourceId")
    target = conn.execute("SELECT * FROM devices WHERE id=?", (target_id,)).fetchone()
    source = conn.execute("SELECT * FROM devices WHERE id=?", (source_id,)).fetchone()
    if target is None or source is None:
        raise ValueError("device not found")
    before = {
        "target": _device_snapshot(target),
        "source": _device_snapshot(source),
        "sourceInterfaces": [
            dict(row) for row in conn.execute("SELECT * FROM interfaces WHERE device_id=?", (source_id,))
        ],
        "sourceServices": [
            dict(row) for row in conn.execute("SELECT * FROM services WHERE device_id=?", (source_id,))
        ],
        "sourceForwards": [
            dict(row) for row in conn.execute("SELECT * FROM forwards WHERE device_id=?", (source_id,))
        ],
    }
    moved = {"interfaces": 0, "services": 0, "forwards": 0, "deduped": 0}
    for item in before["sourceInterfaces"]:
        existing = conn.execute(
            "SELECT id FROM interfaces WHERE device_id=? AND ip=? AND network_type=?",
            (target_id, item["ip"], item["network_type"]),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE interfaces SET last_seen=MAX(last_seen, ?), mac=COALESCE(mac, ?) WHERE id=?",
                (item["last_seen"], item["mac"], existing["id"]),
            )
            conn.execute("DELETE FROM interfaces WHERE id=?", (item["id"],))
            moved["deduped"] += 1
        else:
            conn.execute(
                "UPDATE interfaces SET device_id=? WHERE id=?", (target_id, item["id"])
            )
            moved["interfaces"] += 1
    for item in before["sourceServices"]:
        existing = conn.execute(
            "SELECT id FROM services WHERE device_id=? AND name=? AND local_port=?",
            (target_id, item["name"], item["local_port"]),
        ).fetchone()
        if existing:
            conn.execute("DELETE FROM services WHERE id=?", (item["id"],))
            moved["deduped"] += 1
        else:
            conn.execute(
                "UPDATE services SET device_id=?, updated_at=? WHERE id=?",
                (target_id, now, item["id"]),
            )
            moved["services"] += 1
    for item in before["sourceForwards"]:
        existing = conn.execute(
            "SELECT id FROM forwards WHERE bind_addr=? AND bind_port=?",
            (item["bind_addr"], item["bind_port"]),
        ).fetchone()
        if existing and existing["id"] != item["id"]:
            raise ValueError("forward bind collision during merge")
        conn.execute(
            "UPDATE forwards SET device_id=?, updated_at=? WHERE id=?",
            (target_id, now, item["id"]),
        )
        moved["forwards"] += 1
    conn.execute("DELETE FROM devices WHERE id=?", (source_id,))
    conn.execute("UPDATE devices SET updated_at=? WHERE id=?", (now, target_id))
    after = {
        "target": _device_snapshot(
            conn.execute("SELECT * FROM devices WHERE id=?", (target_id,)).fetchone()
        ),
        "moved": moved,
        "sourceId": source_id,
    }
    audit(
        conn,
        now,
        str(payload.get("actor") or "admin"),
        "merge",
        f"device:{target_id}",
        before,
        after,
    )
    event(conn, now, target_id, "merged", {"sourceId": source_id, **moved})
    recompute(conn, now, _threshold(conn), [target_id])
    return {"targetId": target_id, "sourceId": source_id, "moved": moved}


def _split_device(conn: sqlite3.Connection, payload: dict[str, Any], now: str) -> dict[str, Any]:
    source_id = str(payload.get("sourceId") or "")
    interface_id = str(payload.get("interfaceId") or "")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("split requires a name")
    source = conn.execute("SELECT * FROM devices WHERE id=?", (source_id,)).fetchone()
    if source is None:
        raise ValueError("device not found")
    interface = conn.execute(
        "SELECT * FROM interfaces WHERE id=? AND device_id=?", (interface_id, source_id)
    ).fetchone()
    if interface is None:
        raise ValueError("interface does not belong to the source device")
    new_device_id = new_ulid()
    kind = str(payload.get("deviceKind") or "unknown")
    if kind not in ("phone", "printer", "laptop", "server", "vps", "shelly", "iot", "other", "unknown"):
        kind = "unknown"
    conn.execute(
        "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at) "
        "VALUES (?,?,?, '',0,'unknown',?,?)",
        (new_device_id, name, kind, now, now),
    )
    conn.execute("UPDATE interfaces SET device_id=? WHERE id=?", (new_device_id, interface_id))
    before = {"device": _device_snapshot(source), "interface": dict(interface)}
    after = {
        "sourceId": source_id,
        "newDeviceId": new_device_id,
        "newDeviceName": name,
        "interfaceId": interface_id,
    }
    audit(
        conn,
        now,
        str(payload.get("actor") or "admin"),
        "split",
        f"device:{new_device_id}",
        before,
        after,
    )
    event(conn, now, source_id, "split_out", {"interfaceId": interface_id, "toDeviceId": new_device_id})
    event(conn, now, new_device_id, "split_in", {"fromDeviceId": source_id})
    recompute(conn, now, _threshold(conn), [source_id, new_device_id])
    return {"deviceId": new_device_id, "name": name, "interfaceId": interface_id}


def _create_forward(conn: sqlite3.Connection, payload: dict[str, Any], now: str) -> dict[str, Any]:
    declaration = normalize_declaration(payload.get("declaration") or {})
    device_id = declaration.get("deviceId")
    if not device_id:
        raise DeclarationInvalid("deviceId", "deviceId is required")
    device = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    if device is None:
        raise DeclarationInvalid("deviceId", "unknown device")
    existing = conn.execute(
        "SELECT * FROM forwards WHERE bind_addr=? AND bind_port=?",
        (declaration["bindAddr"], declaration["bindPort"]),
    ).fetchone()
    if existing:
        raise ValueError("duplicate bind address/port")
    forward_id = str(payload.get("forwardId") or new_ulid())
    conn.execute(
        "INSERT INTO forwards(id, device_id, direction, bind_addr, bind_port, target_host, target_port, "
        "protocol, enabled, desired_state, last_verified_at, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,'up',NULL,?,?)",
        (
            forward_id,
            device_id,
            declaration["direction"],
            declaration["bindAddr"],
            declaration["bindPort"],
            declaration["targetHost"],
            declaration["targetPort"],
            declaration["protocol"],
            declaration["enabled"],
            now,
            now,
        ),
    )
    row = conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()
    listener = observed_listener(conn, declaration["bindAddr"], declaration["bindPort"])
    if listener is not None:
        conn.execute(
            "UPDATE forwards SET last_verified_at=? WHERE id=?", (now, forward_id)
        )
    status = status_for(conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone(), listener, now)
    audit(
        conn,
        now,
        str(payload.get("actor") or "admin"),
        "forward_create",
        f"forward:{forward_id}",
        None,
        _forward_snapshot(conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()),
    )
    event(conn, now, device_id, "forward_created", {"forwardId": forward_id, "status": status})
    return {"forwardId": forward_id, "status": status, "deviceId": device_id}


def _disable_forward(conn: sqlite3.Connection, payload: dict[str, Any], now: str) -> dict[str, Any]:
    forward_id = str(payload.get("forwardId") or "")
    row = conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()
    if row is None:
        raise ValueError("forward not found")
    before = _forward_snapshot(row)
    conn.execute(
        "UPDATE forwards SET desired_state='down', updated_at=? WHERE id=?", (now, forward_id)
    )
    listener = observed_listener(conn, row["bind_addr"], int(row["bind_port"]))
    if listener is not None:
        conn.execute("UPDATE forwards SET last_verified_at=? WHERE id=?", (now, forward_id))
    updated = conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()
    status = status_for(updated, listener, now)
    audit(
        conn,
        now,
        str(payload.get("actor") or "admin"),
        "forward_disable",
        f"forward:{forward_id}",
        before,
        _forward_snapshot(updated),
    )
    event(conn, now, row["device_id"], "forward_disabled", {"forwardId": forward_id, "status": status})
    return {"forwardId": forward_id, "status": status, "listenerObserved": listener is not None}


def _delete_forward(conn: sqlite3.Connection, payload: dict[str, Any], now: str) -> dict[str, Any]:
    forward_id = str(payload.get("forwardId") or "")
    row = conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()
    if row is None:
        raise ValueError("forward not found")
    before = _forward_snapshot(row)
    listener = observed_listener(conn, row["bind_addr"], int(row["bind_port"]))
    if listener is not None:
        conn.execute(
            "UPDATE forwards SET desired_state='down', enabled=0, updated_at=? WHERE id=?",
            (now, forward_id),
        )
        updated = conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()
        audit(
            conn,
            now,
            str(payload.get("actor") or "admin"),
            "forward_delete",
            f"forward:{forward_id}",
            before,
            {**_forward_snapshot(updated), "deleted": False, "reason": "still_listening"},
        )
        event(
            conn,
            now,
            row["device_id"],
            "forward_delete_blocked",
            {"forwardId": forward_id, "status": "still_listening"},
        )
        return {
            "forwardId": forward_id,
            "deleted": False,
            "status": "still_listening",
            "listenerObserved": True,
        }
    conn.execute("DELETE FROM forwards WHERE id=?", (forward_id,))
    audit(
        conn,
        now,
        str(payload.get("actor") or "admin"),
        "forward_delete",
        f"forward:{forward_id}",
        before,
        None,
    )
    event(conn, now, row["device_id"], "forward_deleted", {"forwardId": forward_id})
    return {"forwardId": forward_id, "deleted": True, "status": "down"}


def _lab_listener(conn: sqlite3.Connection, payload: dict[str, Any], now: str) -> dict[str, Any]:
    action = str(payload.get("action") or "attach")
    bind_addr = str(payload.get("bindAddr") or "127.0.0.1")
    try:
        port = int(payload.get("port"))
    except (TypeError, ValueError):
        raise ValueError("port is required")
    if not (1 <= port <= 65535):
        raise ValueError("port must be between 1 and 65535")
    if action == "detach":
        conn.execute("DELETE FROM listeners WHERE bind_addr=? AND port=?", (bind_addr, port))
        event(conn, now, None, "listener_detached", {"bindAddr": bind_addr, "port": port})
        return {"action": "detach", "bindAddr": bind_addr, "port": port}
    session_id = payload.get("sessionId")
    ssh_user = str(payload.get("sshUser") or "pedro")
    source_ip = payload.get("sourceIp")
    try:
        pid = int(payload["pid"]) if payload.get("pid") is not None else None
    except (TypeError, ValueError):
        pid = None
    if session_id:
        conn.execute(
            "INSERT INTO ssh_sessions(id, ssh_user, source_ip, pid, started_at, last_seen, raw) "
            "VALUES (?,?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET ssh_user=excluded.ssh_user, "
            "source_ip=excluded.source_ip, pid=excluded.pid, last_seen=excluded.last_seen",
            (str(session_id), ssh_user, source_ip, pid, now, now),
        )
    else:
        session_id = new_ulid()
        conn.execute(
            "INSERT INTO ssh_sessions(id, ssh_user, source_ip, pid, started_at, last_seen, raw) "
            "VALUES (?,?,?,?,?,?,NULL)",
            (str(session_id), ssh_user, source_ip, pid, now, now),
        )
    conn.execute(
        "INSERT INTO listeners(bind_addr, port, pid, ssh_user, session_id, observed_at) "
        "VALUES (?,?,?,?,?,?) ON CONFLICT(bind_addr, port) DO UPDATE SET pid=excluded.pid, "
        "ssh_user=excluded.ssh_user, session_id=excluded.session_id, observed_at=excluded.observed_at",
        (bind_addr, port, pid, ssh_user, str(session_id), now),
    )
    forward = conn.execute(
        "SELECT * FROM forwards WHERE bind_addr=? AND bind_port=?", (bind_addr, port)
    ).fetchone()
    if forward is not None:
        conn.execute("UPDATE forwards SET last_verified_at=?, updated_at=? WHERE id=?", (now, now, forward["id"]))
    event(
        conn,
        now,
        forward["device_id"] if forward else None,
        "listener_attached",
        {"bindAddr": bind_addr, "port": port, "sessionId": str(session_id), "sshUser": ssh_user},
    )
    return {
        "action": "attach",
        "bindAddr": bind_addr,
        "port": port,
        "sessionId": str(session_id),
        "sshUser": ssh_user,
        "pid": pid,
    }


def _lab_clock(conn: sqlite3.Connection, payload: dict[str, Any], now: str) -> dict[str, Any]:
    if payload.get("reset"):
        offset = 0
    else:
        try:
            advance = int(payload.get("advanceSeconds") or 0)
        except (TypeError, ValueError):
            advance = 0
        offset = clock_offset(conn) + advance
    set_setting(conn, "demo_clock_offset_s", str(offset))
    new_now = iso_now(offset)
    transitions = recompute(conn, new_now, _threshold(conn))
    event(conn, new_now, None, "clock_changed", {"offsetSeconds": offset, "transitions": len(transitions)})
    return {"clockOffsetSeconds": offset, "transitions": transitions}


HANDLERS: dict[str, Callable[[sqlite3.Connection, dict[str, Any], str], dict[str, Any]]] = {
    "device.patch": _patch_device,
    "device.merge": _merge_devices,
    "device.split": _split_device,
    "forward.create": _create_forward,
    "forward.disable": _disable_forward,
    "forward.delete": _delete_forward,
    "lab.listener": _lab_listener,
    "lab.clock": _lab_clock,
}


def handle_command(settings: Settings, payload: dict[str, Any], claim: Any) -> dict[str, Any]:
    kind = str(payload.get("kind") or "")
    handler = HANDLERS.get(kind)
    if handler is None:
        raise ValueError(f"unknown command kind {kind}")
    conn = connect_write(settings.app_db)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            now = iso_now(clock_offset(conn))
            result = handler(conn, payload, now)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    log.info("command %s applied", kind)
    return {"commandTerminal": True, "result": result}


def handle_requested_verify(settings: Settings, payload: dict[str, Any], claim: Any) -> dict[str, Any]:
    return verify_forward(settings, payload, claim)
