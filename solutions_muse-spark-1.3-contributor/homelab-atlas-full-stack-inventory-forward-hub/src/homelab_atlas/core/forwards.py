"""SSH forward declarations: validation, status, dry-run, snippet generation."""

from __future__ import annotations

import sqlite3
from typing import Any

from .time import age_seconds, parse_iso, to_iso

PENDING_WINDOW_S = 120
BIND_MIN = 20000
BIND_MAX = 29999


class DeclarationInvalid(ValueError):
    def __init__(self, field: str, message: str):
        self.field = field
        self.message = message
        super().__init__(message)


def normalize_declaration(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        bind_port = int(raw.get("bindPort"))
    except (TypeError, ValueError):
        raise DeclarationInvalid("bindPort", "bindPort must be an integer between 20000 and 29999")
    try:
        target_port = int(raw.get("targetPort"))
    except (TypeError, ValueError):
        raise DeclarationInvalid("targetPort", "targetPort must be an integer between 1 and 65535")
    bind_addr = str(raw.get("bindAddr") or "127.0.0.1")
    if bind_addr != "127.0.0.1":
        raise DeclarationInvalid("bindAddr", "bindAddr must be 127.0.0.1")
    if not (BIND_MIN <= bind_port <= BIND_MAX):
        raise DeclarationInvalid("bindPort", "bindPort must be between 20000 and 29999")
    if not (1 <= target_port <= 65535):
        raise DeclarationInvalid("targetPort", "targetPort must be between 1 and 65535")
    direction = str(raw.get("direction") or "remote")
    if direction not in ("remote", "local"):
        raise DeclarationInvalid("direction", "direction must be remote or local")
    protocol = str(raw.get("protocol") or "tcp")
    if protocol not in ("tcp", "http"):
        raise DeclarationInvalid("protocol", "protocol must be tcp or http")
    target_host = str(raw.get("targetHost") or "127.0.0.1").strip()
    if not target_host:
        raise DeclarationInvalid("targetHost", "targetHost is required")
    enabled = 0 if raw.get("enabled") is False else 1
    device_id = raw.get("deviceId")
    return {
        "deviceId": str(device_id) if device_id else None,
        "direction": direction,
        "bindAddr": bind_addr,
        "bindPort": bind_port,
        "targetHost": target_host,
        "targetPort": target_port,
        "protocol": protocol,
        "enabled": enabled,
    }


def snippet(declaration: dict[str, Any], vps_host: str, ssh_user: str) -> str:
    return (
        "ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 "
        "-o ServerAliveCountMax=3 -R "
        f"{declaration['bindAddr']}:{declaration['bindPort']}:"
        f"{declaration['targetHost']}:{declaration['targetPort']} "
        f"{ssh_user}@{vps_host}"
    )


def termius(declaration: dict[str, Any], vps_host: str) -> dict[str, Any]:
    return {
        "host": vps_host,
        "port": 22,
        "remoteForward": (
            f"{declaration['bindPort']} → "
            f"{declaration['targetHost']}:{declaration['targetPort']}"
        ),
    }


def observed_listener(
    reader: sqlite3.Connection, bind_addr: str, bind_port: int
) -> sqlite3.Row | None:
    return reader.execute(
        "SELECT * FROM listeners WHERE bind_addr=? AND port=?", (bind_addr, bind_port)
    ).fetchone()


def declared_for_bind(
    reader: sqlite3.Connection, bind_addr: str, bind_port: int
) -> sqlite3.Row | None:
    return reader.execute(
        "SELECT * FROM forwards WHERE bind_addr=? AND bind_port=?", (bind_addr, bind_port)
    ).fetchone()


def status_for(
    forward: sqlite3.Row, listener: sqlite3.Row | None, now: str
) -> str:
    desired_up = int(forward["enabled"]) == 1 and forward["desired_state"] == "up"
    if not desired_up:
        return "still_listening" if listener else "down"
    if listener:
        return "active"
    if forward["last_verified_at"]:
        return "unverified"
    delta = (parse_iso(now) - parse_iso(forward["created_at"])).total_seconds()
    if delta < PENDING_WINDOW_S:
        return "pending"
    return "unverified"


def diff_lines(
    declaration: dict[str, Any], existing: sqlite3.Row | None, observed: sqlite3.Row | None
) -> list[str]:
    target = (
        f"{declaration['bindAddr']}:{declaration['bindPort']} -> "
        f"{declaration['targetHost']}:{declaration['targetPort']}"
    )
    lines: list[str] = []
    if existing is None:
        lines.append(f"+ add {declaration['direction']} forward {target}")
    else:
        same = (
            existing["target_host"] == declaration["targetHost"]
            and int(existing["target_port"]) == declaration["targetPort"]
            and existing["direction"] == declaration["direction"]
            and existing["protocol"] == declaration["protocol"]
        )
        if same:
            lines.append(f"= {declaration['direction']} forward {target} (unchanged)")
        else:
            lines.append(
                f"! change {declaration['direction']} forward {existing['bind_addr']}:"
                f"{existing['bind_port']} from {existing['target_host']}:"
                f"{existing['target_port']} to {declaration['targetHost']}:{declaration['targetPort']}"
            )
    if observed:
        lines.append(
            f"! listener already observed on {observed['bind_addr']}:{observed['port']} "
            f"(session {observed['session_id'] or 'unknown'})"
        )
    else:
        lines.append("- no listener observed on the bind port")
    return lines


def listener_view(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "bindAddr": row["bind_addr"],
        "port": int(row["port"]),
        "pid": row["pid"],
        "sshUser": row["ssh_user"],
        "sessionId": row["session_id"],
        "observedAt": row["observed_at"],
    }


def dry_run(
    reader: sqlite3.Connection,
    raw: dict[str, Any],
    now: str,
    vps_host: str,
    ssh_user: str,
) -> dict[str, Any]:
    declaration = normalize_declaration(raw)
    if declaration["deviceId"]:
        device = reader.execute(
            "SELECT id, name FROM devices WHERE id=?", (declaration["deviceId"],)
        ).fetchone()
        if device is None:
            raise DeclarationInvalid("deviceId", "unknown device")
    existing = declared_for_bind(reader, declaration["bindAddr"], declaration["bindPort"])
    observed = observed_listener(reader, declaration["bindAddr"], declaration["bindPort"])
    collisions: list[dict[str, Any]] = []
    if existing is not None:
        collisions.append(
            {
                "kind": "declared",
                "bindAddr": existing["bind_addr"],
                "port": int(existing["bind_port"]),
                "forwardId": existing["id"],
                "deviceId": existing["device_id"],
            }
        )
    return {
        "ok": not collisions,
        "collisions": collisions,
        "declaration": declaration,
        "observed": listener_view(observed),
        "diff": diff_lines(declaration, existing, observed),
        "snippet": snippet(declaration, vps_host, ssh_user),
        "termius": termius(declaration, vps_host),
        "warnings": (
            ["A listener is already observed on this port; the declaration would be active immediately."]
            if observed and not existing
            else []
        ),
    }


def forward_view(
    forward: sqlite3.Row,
    device_name: str,
    listener: sqlite3.Row | None,
    now: str,
    vps_host: str,
    ssh_user: str,
) -> dict[str, Any]:
    declaration = {
        "bindAddr": forward["bind_addr"],
        "bindPort": int(forward["bind_port"]),
        "targetHost": forward["target_host"],
        "targetPort": int(forward["target_port"]),
    }
    return {
        "id": forward["id"],
        "deviceId": forward["device_id"],
        "deviceName": device_name,
        "direction": forward["direction"],
        "bindAddr": forward["bind_addr"],
        "bindPort": int(forward["bind_port"]),
        "targetHost": forward["target_host"],
        "targetPort": int(forward["target_port"]),
        "protocol": forward["protocol"],
        "enabled": bool(forward["enabled"]),
        "desiredState": forward["desired_state"],
        "status": status_for(forward, listener, now),
        "listener": listener_view(listener),
        "snippet": snippet(declaration, vps_host, ssh_user),
        "termius": termius(declaration, vps_host),
        "lastVerifiedAt": forward["last_verified_at"],
        "createdAt": forward["created_at"],
        "updatedAt": forward["updated_at"],
    }
