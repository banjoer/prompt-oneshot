"""Application command execution (atlas-apply seat)."""

from __future__ import annotations

import json
import sqlite3

from ..core.time import demo_now_iso
from ..core.validation import FieldInvalid, KINDS, as_int, validate_forward_payload
from ..store import repository
from ..store.repository import Conflict, NotFound


def _name(value, field: str = "name") -> str:
    if not isinstance(value, str) or not value.strip():
        raise FieldInvalid(f"{field} must be a non-empty string")
    if len(value.strip()) > 120:
        raise FieldInvalid(f"{field} must be at most 120 characters")
    return value.strip()


def execute_command(conn: sqlite3.Connection, command_id: str, kind: str,
                    data: dict, actor: str = "admin") -> dict:
    if kind == "device.patch":
        changes: dict = {}
        if "name" in data:
            changes["name"] = _name(data.get("name"))
        if "ignored" in data:
            if not isinstance(data.get("ignored"), bool):
                raise FieldInvalid("ignored must be a boolean")
            changes["ignored"] = data["ignored"]
        if not changes:
            raise FieldInvalid("nothing to change")
        device_id = data.get("deviceId")
        result: dict = {"deviceId": device_id}
        if "name" in changes:
            result.update(repository.rename_device(conn, device_id, changes["name"], actor))
        if "ignored" in changes:
            result.update(repository.set_ignored(conn, device_id, changes["ignored"], actor))
        return result
    if kind == "device.rename":
        return repository.rename_device(conn, data.get("deviceId"), _name(data.get("name")), actor)
    if kind == "device.ignore":
        ignored = data.get("ignored")
        if not isinstance(ignored, bool):
            raise FieldInvalid("ignored must be a boolean")
        return repository.set_ignored(conn, data.get("deviceId"), ignored, actor)
    if kind == "device.merge":
        source_id = data.get("sourceId")
        if not isinstance(source_id, str) or not source_id:
            raise FieldInvalid("sourceId is required")
        return repository.merge_devices(conn, data.get("targetId"), source_id, actor)
    if kind == "device.split":
        interface_id = data.get("interfaceId")
        if not isinstance(interface_id, str) or not interface_id:
            raise FieldInvalid("interfaceId is required")
        kind_value = data.get("kind")
        if kind_value is not None and kind_value not in KINDS:
            raise FieldInvalid("kind is not a valid device kind")
        return repository.split_device(
            conn, data.get("deviceId"), interface_id, _name(data.get("name")),
            kind_value, actor,
        )
    if kind == "forward.create":
        validated = validate_forward_payload(data)
        existing = conn.execute(
            "SELECT id FROM forwards WHERE id = ?", (command_id,)
        ).fetchone()
        if existing is not None:
            return {"forwardId": command_id, "status": "already-created"}
        forward_id = repository.create_forward(conn, validated, actor, forward_id=command_id)
        return {"forwardId": forward_id, "status": "pending"}
    if kind == "forward.verify":
        forward_id = data.get("forwardId")
        if not isinstance(forward_id, str) or not forward_id:
            raise FieldInvalid("forwardId is required")
        return repository.verify_forward(conn, forward_id)
    if kind == "forward.disable":
        return repository.disable_forward(conn, data.get("forwardId"), actor)
    if kind == "forward.delete":
        return repository.delete_forward(conn, data.get("forwardId"), actor)
    if kind == "lab.listener":
        action = data.get("action")
        if action not in ("attach", "detach"):
            raise FieldInvalid("action must be attach or detach")
        if data.get("bindAddr", "127.0.0.1") != "127.0.0.1":
            raise FieldInvalid("bindAddr must be 127.0.0.1")
        port = as_int(data.get("port"), "port", 1, 65535)
        data = {**data, "port": port}
        if action == "attach":
            return repository.attach_listener(conn, data)
        return repository.detach_listener(conn, data)
    if kind == "lab.clock":
        if data.get("reset"):
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'demo_clock_offset_s'"
            ).fetchone()
            seconds = -(int(row[0]) if row else 0)
        else:
            seconds = as_int(data.get("advanceSeconds"), "advanceSeconds", -31536000, 31536000)
        return repository.set_clock_offset(conn, seconds)
    raise FieldInvalid(f"unknown command kind {kind}")


def apply_ops(conn: sqlite3.Connection, ops: list[dict]) -> list[str]:
    """Apply normalized ingest work; returns touched device ids."""
    touched: list[str] = []
    for op in ops:
        if not isinstance(op, dict):
            continue
        kind = op.get("op")
        if kind == "create_device":
            device = op["device"]
            if not isinstance(device, dict):
                raise ValueError("invalid create_device op")
            existing = conn.execute(
                "SELECT id FROM devices WHERE id = ?", (device["id"],)
            ).fetchone()
            if existing is None:
                repository.create_device(conn, device)
            if device["id"] not in touched:
                touched.append(device["id"])
        elif kind == "update_device":
            device_id = op.get("deviceId")
            changes = op.get("changes") or {}
            allowed = {"name", "kind", "notes"}
            for key, value in changes.items():
                if key not in allowed:
                    continue
                if key == "kind" and value not in KINDS:
                    continue
                sql = {
                    "name": "UPDATE devices SET name = ?, updated_at = ? WHERE id = ?",
                    "kind": "UPDATE devices SET kind = ?, updated_at = ? WHERE id = ?",
                    "notes": "UPDATE devices SET notes = ?, updated_at = ? WHERE id = ?",
                }[key]
                conn.execute(sql, (value, demo_now_iso(conn), device_id))
            if device_id and device_id not in touched:
                touched.append(device_id)
        elif kind == "upsert_interface":
            device_id = op.get("deviceId")
            data = op.get("interface") or {}
            if not device_id or not data.get("ip"):
                continue
            repository.upsert_interface(conn, device_id, data)
            if device_id not in touched:
                touched.append(device_id)
        elif kind == "upsert_service":
            device_id = op.get("deviceId")
            data = op.get("service") or {}
            if not device_id or not data.get("name") or not data.get("local_port"):
                continue
            repository.upsert_service(conn, device_id, data)
            if device_id not in touched:
                touched.append(device_id)
        elif kind == "touch_collector":
            repository.touch_collector(
                conn, op.get("collectorId"),
                name=op.get("name"), kind=op.get("kind", "collector"),
                at=op.get("at"), error=op.get("error"),
            )
    return touched


def command_problem(exc: Exception) -> dict:
    if isinstance(exc, FieldInvalid):
        return {"code": "field_invalid", "detail": str(exc)}
    if isinstance(exc, NotFound):
        return {"code": "not_found", "detail": str(exc)}
    if isinstance(exc, Conflict):
        return {"code": "conflict", "detail": str(exc)}
    return {"code": "internal_error", "detail": "command failed"}


def detail_json(value: dict) -> str:
    return json.dumps(value, sort_keys=True)
