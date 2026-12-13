"""Shared request validation helpers."""

from __future__ import annotations

from .forwards import ssh_snippet, termius

KINDS = {"phone", "printer", "laptop", "server", "vps", "shelly", "iot", "other", "unknown"}
SEGMENTS = {"home", "vps", "other"}
NETWORK_TYPES = {"lan", "wifi", "cellular", "ssh", "public", "loopback"}
SOURCES = {"arp", "icmp", "agent", "ssh", "shelly", "self", "manual"}


class FieldInvalid(ValueError):
    pass


def require(mapping: dict, key: str):
    value = mapping.get(key)
    if value is None:
        raise FieldInvalid(f"{key} is required")
    return value


def as_int(value, field: str, low: int, high: int) -> int:
    if isinstance(value, bool):
        raise FieldInvalid(f"{field} must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise FieldInvalid(f"{field} must be an integer")
    if not (low <= number <= high):
        raise FieldInvalid(f"{field} must be between {low} and {high}")
    return number


def validate_forward_payload(body: dict) -> dict:
    device_id = require(body, "deviceId")
    if not isinstance(device_id, str) or not device_id.strip():
        raise FieldInvalid("deviceId must be a non-empty string")
    direction = body.get("direction", "remote")
    if direction not in ("remote", "local"):
        raise FieldInvalid("direction must be remote or local")
    bind_addr = body.get("bindAddr", "127.0.0.1")
    if bind_addr != "127.0.0.1":
        raise FieldInvalid("bindAddr must be 127.0.0.1")
    bind_port = as_int(body.get("bindPort"), "bindPort", 20000, 29999)
    target_host = body.get("targetHost", "127.0.0.1")
    if not isinstance(target_host, str) or not target_host.strip():
        raise FieldInvalid("targetHost must be a non-empty string")
    target_port = as_int(body.get("targetPort"), "targetPort", 1, 65535)
    protocol = body.get("protocol", "tcp")
    if protocol not in ("tcp", "http"):
        raise FieldInvalid("protocol must be tcp or http")
    enabled = body.get("enabled", True)
    if not isinstance(enabled, bool):
        raise FieldInvalid("enabled must be a boolean")
    return {
        "deviceId": device_id,
        "direction": direction,
        "bindAddr": bind_addr,
        "bindPort": bind_port,
        "targetHost": target_host.strip(),
        "targetPort": target_port,
        "protocol": protocol,
        "enabled": enabled,
    }


def snippet_for(body: dict, vps_host: str, ssh_user: str) -> str:
    return ssh_snippet(body["bindPort"], body["targetHost"], body["targetPort"],
                       ssh_user, vps_host)


def termius_for(body: dict, vps_host: str) -> dict:
    return termius(body["bindPort"], body["targetHost"], body["targetPort"], vps_host)
