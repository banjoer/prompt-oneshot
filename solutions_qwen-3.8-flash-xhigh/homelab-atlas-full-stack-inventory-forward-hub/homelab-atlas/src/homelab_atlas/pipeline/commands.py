"""Command handlers executed by the atlas-apply seat (the only app.db writer)."""

from __future__ import annotations

from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import iso
from homelab_atlas.pipeline.verify import CommandProblem, get_forward, revalidate_port, verify_forward
from homelab_atlas.store import repository


def _snapshot_device(conn, device_id: str) -> dict | None:
    row = repository.get_device(conn, device_id)
    if row is None:
        return None
    interfaces = [
        dict(item)
        for item in conn.execute(
            "SELECT id, ip, mac, network_type, segment, source, confidence, last_seen"
            " FROM interfaces WHERE device_id = ? ORDER BY id",
            (device_id,),
        ).fetchall()
    ]
    services = [
        dict(item)
        for item in conn.execute(
            "SELECT id, name, local_host, local_port, vps_port, protocol FROM services"
            " WHERE device_id = ? ORDER BY id",
            (device_id,),
        ).fetchall()
    ]
    forwards = [
        dict(item)
        for item in conn.execute(
            "SELECT id, bind_addr, bind_port, target_host, target_port, desired_state"
            " FROM forwards WHERE device_id = ? ORDER BY id",
            (device_id,),
        ).fetchall()
    ]
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "ignored": bool(row["ignored"]),
        "state": row["state"],
        "notes": row["notes"],
        "interfaces": interfaces,
        "services": services,
        "forwards": forwards,
    }


def _forward_snapshot(conn, forward_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM forwards WHERE id = ?", (forward_id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "deviceId": row["device_id"],
        "direction": row["direction"],
        "bindAddr": row["bind_addr"],
        "bindPort": row["bind_port"],
        "targetHost": row["target_host"],
        "targetPort": row["target_port"],
        "protocol": row["protocol"],
        "enabled": bool(row["enabled"]),
        "desiredState": row["desired_state"],
    }


def _require_device(conn, device_id: str):
    row = repository.get_device(conn, device_id)
    if row is None:
        raise CommandProblem("not_found", f"device {device_id} does not exist", 404)
    return row


def _rename(conn, request: dict, actor: str) -> dict:
    device = _require_device(conn, request.get("deviceId"))
    name = (request.get("name") or "").strip()
    if not name:
        raise CommandProblem("field_invalid", "name must not be empty", 422)
    before = {"name": device["name"]}
    conn.execute(
        "UPDATE devices SET name = ?, updated_at = ? WHERE id = ?",
        (name, repository.demo_iso(conn), device["id"]),
    )
    repository.insert_audit(
        conn, actor=actor, action="rename", entity=device["id"], before=before, after={"name": name}
    )
    return {"deviceId": device["id"], "name": name}


def _ignore(conn, request: dict, actor: str) -> dict:
    device = _require_device(conn, request.get("deviceId"))
    ignored = 1 if request.get("ignored") else 0
    conn.execute(
        "UPDATE devices SET ignored = ?, updated_at = ? WHERE id = ?",
        (ignored, repository.demo_iso(conn), device["id"]),
    )
    repository.insert_audit(
        conn,
        actor=actor,
        action="ignore",
        entity=device["id"],
        before={"ignored": bool(device["ignored"])},
        after={"ignored": bool(ignored)},
    )
    return {"deviceId": device["id"], "ignored": bool(ignored)}


def _update(conn, request: dict, actor: str) -> dict:
    device = _require_device(conn, request.get("deviceId"))
    result: dict = {"deviceId": device["id"]}
    if request.get("name") is not None:
        result.update(_rename(conn, request, actor))
    if request.get("ignored") is not None:
        result.update(_ignore(conn, request, actor))
    return result


def _merge(conn, request: dict, actor: str) -> dict:
    target = _require_device(conn, request.get("targetId"))
    source = _require_device(conn, request.get("sourceId"))
    if target["id"] == source["id"]:
        raise CommandProblem("conflict", "cannot merge a device into itself", 409)
    before = {
        "source": _snapshot_device(conn, source["id"]),
        "target": _snapshot_device(conn, target["id"]),
    }
    moved = {"interfaces": 0, "services": 0, "forwards": 0, "dropped": 0}

    for iface in conn.execute("SELECT * FROM interfaces WHERE device_id = ?", (source["id"],)).fetchall():
        clash = conn.execute(
            "SELECT id FROM interfaces WHERE device_id = ? AND ip = ? AND network_type = ?",
            (target["id"], iface["ip"], iface["network_type"]),
        ).fetchone()
        if clash is not None:
            conn.execute("DELETE FROM interfaces WHERE id = ?", (iface["id"],))
            moved["dropped"] += 1
        else:
            conn.execute(
                "UPDATE interfaces SET device_id = ? WHERE id = ?", (target["id"], iface["id"])
            )
            moved["interfaces"] += 1

    for service in conn.execute("SELECT * FROM services WHERE device_id = ?", (source["id"],)).fetchall():
        clash = conn.execute(
            "SELECT id FROM services WHERE device_id = ? AND name = ? AND local_port = ?",
            (target["id"], service["name"], service["local_port"]),
        ).fetchone()
        if clash is not None:
            conn.execute("DELETE FROM services WHERE id = ?", (service["id"],))
            moved["dropped"] += 1
        else:
            conn.execute(
                "UPDATE services SET device_id = ? WHERE id = ?", (target["id"], service["id"])
            )
            moved["services"] += 1

    for forward in conn.execute("SELECT * FROM forwards WHERE device_id = ?", (source["id"],)).fetchall():
        clash = conn.execute(
            "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?",
            (forward["bind_addr"], forward["bind_port"]),
        ).fetchone()
        if clash is not None:
            conn.execute("DELETE FROM forwards WHERE id = ?", (forward["id"],))
            moved["dropped"] += 1
        else:
            conn.execute(
                "UPDATE forwards SET device_id = ?, updated_at = ? WHERE id = ?",
                (target["id"], repository.demo_iso(conn), forward["id"]),
            )
            moved["forwards"] += 1

    conn.execute(
        "UPDATE device_credentials SET device_id = ? WHERE device_id = ?",
        (target["id"], source["id"]),
    )

    conn.execute("DELETE FROM devices WHERE id = ?", (source["id"],))
    after = {
        "target": _snapshot_device(conn, target["id"]),
        "mergedSourceId": source["id"],
        "mergedSourceName": source["name"],
        "moved": moved,
    }
    repository.insert_audit(
        conn, actor=actor, action="merge", entity=target["id"], before=before, after=after
    )
    return {"targetId": target["id"], "sourceId": source["id"], "moved": moved}


def _split(conn, request: dict, actor: str) -> dict:
    source = _require_device(conn, request.get("sourceId"))
    interface_id = request.get("interfaceId")
    iface = conn.execute(
        "SELECT * FROM interfaces WHERE id = ? AND device_id = ?", (interface_id, source["id"])
    ).fetchone()
    if iface is None:
        raise CommandProblem("not_found", "interface not found on this device", 404)
    name = (request.get("name") or "").strip()
    if not name:
        raise CommandProblem("field_invalid", "name must not be empty", 422)
    kind = request.get("kind") or source["kind"]
    allowed = {"phone", "printer", "laptop", "server", "vps", "shelly", "iot", "other", "unknown"}
    if kind not in allowed:
        raise CommandProblem("field_invalid", "invalid kind", 422)
    new_device_id = new_ulid()
    now_iso = repository.demo_iso(conn)
    conn.execute(
        "INSERT INTO devices(id, name, kind, notes, ignored, state, created_at, updated_at)"
        " VALUES(?, ?, ?, ?, 0, 'unknown', ?, ?)",
        (new_device_id, name, kind, f"Split from {source['name']}", now_iso, now_iso),
    )
    conn.execute(
        "UPDATE interfaces SET device_id = ? WHERE id = ?", (new_device_id, interface_id)
    )
    repository.insert_audit(
        conn,
        actor=actor,
        action="split",
        entity=new_device_id,
        before={"interface": dict(iface), "sourceId": source["id"]},
        after={"deviceId": new_device_id, "name": name, "kind": kind},
    )
    return {"sourceId": source["id"], "deviceId": new_device_id, "name": name, "kind": kind}


def _forward_create(conn, request: dict, actor: str) -> dict:
    _require_device(conn, request.get("deviceId"))
    bind_addr = request.get("bindAddr") or "127.0.0.1"
    bind_port = int(request.get("bindPort"))
    duplicate = conn.execute(
        "SELECT id FROM forwards WHERE bind_addr = ? AND bind_port = ?", (bind_addr, bind_port)
    ).fetchone()
    if duplicate is not None:
        raise CommandProblem(
            "conflict", f"a forward is already declared on {bind_addr}:{bind_port}", 409
        )
    forward_id = new_ulid()
    now_iso = repository.demo_iso(conn)
    conn.execute(
        "INSERT INTO forwards(id, device_id, direction, bind_addr, bind_port, target_host,"
        " target_port, protocol, enabled, desired_state, last_verified_at, created_at, updated_at)"
        " VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 'up', NULL, ?, ?)",
        (
            forward_id,
            request["deviceId"],
            request.get("direction") or "remote",
            bind_addr,
            bind_port,
            request.get("targetHost") or "127.0.0.1",
            int(request.get("targetPort")),
            request.get("protocol") or "tcp",
            1 if request.get("enabled", True) else 0,
            now_iso,
            now_iso,
        ),
    )
    after = _forward_snapshot(conn, forward_id)
    repository.insert_audit(
        conn, actor=actor, action="forward.create", entity=forward_id, before=None, after=after
    )
    return {"forwardId": forward_id, "status": "pending", "declaration": after}


def _forward_disable(conn, request: dict, actor: str) -> dict:
    forward = get_forward(conn, request.get("forwardId"))
    before = _forward_snapshot(conn, forward["id"])
    conn.execute(
        "UPDATE forwards SET desired_state = 'down', updated_at = ? WHERE id = ?",
        (repository.demo_iso(conn), forward["id"]),
    )
    result = verify_forward(conn, forward["id"], actor=actor, reason="disable")
    after = _forward_snapshot(conn, forward["id"])
    repository.insert_audit(
        conn,
        actor=actor,
        action="forward.disable",
        entity=forward["id"],
        before=before,
        after={**after, "status": result["status"]},
    )
    return result


def _forward_delete(conn, request: dict, actor: str) -> dict:
    forward = get_forward(conn, request.get("forwardId"))
    before = _forward_snapshot(conn, forward["id"])
    listener = conn.execute(
        "SELECT * FROM listeners WHERE bind_addr = ? AND port = ?",
        (forward["bind_addr"], forward["bind_port"]),
    ).fetchone()
    if listener is not None:
        conn.execute(
            "UPDATE forwards SET desired_state = 'down', enabled = 0, updated_at = ? WHERE id = ?",
            (repository.demo_iso(conn), forward["id"]),
        )
        after = _forward_snapshot(conn, forward["id"])
        repository.insert_audit(
            conn,
            actor=actor,
            action="forward.delete",
            entity=forward["id"],
            before=before,
            after={**after, "deleted": False, "status": "still_listening", "retained": True},
        )
        return {"forwardId": forward["id"], "deleted": False, "status": "still_listening"}
    conn.execute("DELETE FROM forwards WHERE id = ?", (forward["id"],))
    repository.insert_audit(
        conn,
        actor=actor,
        action="forward.delete",
        entity=forward["id"],
        before=before,
        after={"deleted": True, "status": "deleted"},
    )
    return {"forwardId": forward["id"], "deleted": True, "status": "deleted"}


def _forward_verify(conn, request: dict, actor: str) -> dict:
    return verify_forward(conn, request.get("forwardId"), actor=actor, reason="verify")


def _clock(conn, request: dict, actor: str) -> dict:
    row = conn.execute("SELECT value FROM settings WHERE key = 'demo_clock_offset_s'").fetchone()
    current = int(row[0]) if row and row[0] else 0
    if request.get("reset"):
        offset = 0
    else:
        try:
            advance = int(request.get("advanceSeconds") or 0)
        except (TypeError, ValueError):
            advance = 0
        offset = max(0, current + advance)
    conn.execute(
        "INSERT INTO settings(key, value) VALUES('demo_clock_offset_s', ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(offset),),
    )
    return {"clockOffsetSeconds": offset, "previousOffsetSeconds": current}


def _listener(conn, request: dict, actor: str) -> dict:
    action = request.get("action")
    bind_addr = request.get("bindAddr") or "127.0.0.1"
    try:
        port = int(request.get("port"))
    except (TypeError, ValueError):
        raise CommandProblem("field_invalid", "port must be an integer", 422)
    now_iso = repository.demo_iso(conn)
    if action == "attach":
        session_id = request.get("sessionId") or "sess-lab"
        ssh_user = request.get("sshUser") or "pedro"
        session = conn.execute("SELECT * FROM ssh_sessions WHERE id = ?", (session_id,)).fetchone()
        if session is None:
            conn.execute(
                "INSERT INTO ssh_sessions(id, ssh_user, source_ip, pid, started_at, last_seen, raw)"
                " VALUES(?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    ssh_user,
                    request.get("sourceIp"),
                    request.get("pid"),
                    now_iso,
                    now_iso,
                    '{"source":"lab"}',
                ),
            )
        else:
            conn.execute(
                "UPDATE ssh_sessions SET ssh_user = ?, source_ip = COALESCE(?, source_ip),"
                " pid = COALESCE(?, pid), last_seen = ? WHERE id = ?",
                (ssh_user, request.get("sourceIp"), request.get("pid"), now_iso, session_id),
            )
        conn.execute(
            "INSERT INTO listeners(bind_addr, port, pid, ssh_user, session_id, observed_at)"
            " VALUES(?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(bind_addr, port) DO UPDATE SET pid = excluded.pid,"
            " ssh_user = excluded.ssh_user, session_id = excluded.session_id,"
            " observed_at = excluded.observed_at",
            (bind_addr, port, request.get("pid"), ssh_user, session_id, now_iso),
        )
        statuses = revalidate_port(conn, bind_addr, port, actor=actor, reason="listener_attach")
        return {"action": "attach", "bindAddr": bind_addr, "port": port, "statuses": statuses}
    if action == "detach":
        conn.execute("DELETE FROM listeners WHERE bind_addr = ? AND port = ?", (bind_addr, port))
        statuses = revalidate_port(conn, bind_addr, port, actor=actor, reason="listener_detach")
        return {"action": "detach", "bindAddr": bind_addr, "port": port, "statuses": statuses}
    raise CommandProblem("field_invalid", "action must be attach or detach", 422)


def dispatch(conn, kind: str, request: dict, actor: str) -> dict:
    handlers = {
        "device.rename": _rename,
        "device.ignore": _ignore,
        "device.update": _update,
        "device.merge": _merge,
        "device.split": _split,
        "forward.create": _forward_create,
        "forward.disable": _forward_disable,
        "forward.delete": _forward_delete,
        "forward.verify": _forward_verify,
        "lab.clock": _clock,
        "lab.listener": _listener,
    }
    handler = handlers.get(kind)
    if handler is None:
        raise CommandProblem("field_invalid", f"unknown command kind {kind}", 422)
    return handler(conn, request, actor)
