"""Normalization and identity rules shared by ingest and apply."""

from __future__ import annotations

import re

_MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


def normalize_mac(value: str | None) -> str | None:
    if not value:
        return None
    raw = value.strip().lower().replace("-", ":").replace(".", "")
    if ":" not in raw and len(raw) == 12:
        raw = ":".join(raw[i : i + 2] for i in range(0, 12, 2))
    if _MAC_RE.match(raw):
        return raw
    return None


def network_type_for_source(source: str, declared: str | None = None) -> str:
    if declared in {"lan", "wifi", "cellular", "ssh", "public", "loopback"}:
        return declared
    return {
        "agent": "wifi",
        "ssh": "ssh",
        "shelly": "wifi",
        "self": "loopback",
        "icmp": "lan",
        "arp": "lan",
        "manual": "lan",
    }.get(source, "lan")


def device_name_for_vendor(vendor: str | None, ip: str) -> str:
    name = (vendor or "").strip()
    return name if name else ip


def shelly_notes(payload: dict) -> str:
    gen = payload.get("gen")
    model = payload.get("model") or "Shelly"
    fw = payload.get("fw")
    bits = []
    if gen is not None:
        bits.append(f"Gen{gen}")
    bits.append(str(model))
    if fw:
        bits.append(f"fw {fw}")
    return " · ".join(bits)


def shelly_name(payload: dict) -> str:
    model = payload.get("model")
    return f"Shelly · {model}" if model else "Shelly"


def clamp_confidence(value: float | None, default: float = 1.0) -> float:
    if value is None:
        return default
    return max(0.0, min(1.0, float(value)))
