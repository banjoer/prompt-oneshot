"""Identity normalization and presence/review derivations."""

from __future__ import annotations

import re

_MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


def normalize_mac(value: str | None) -> str | None:
    if not value:
        return None
    raw = value.strip().lower().replace("-", ":").replace(".", "")
    if len(raw) == 12 and ":" not in raw:
        raw = ":".join(raw[i : i + 2] for i in range(0, 12, 2))
    return raw if _MAC_RE.match(raw) else None


def normalize_ip(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip()


def vendor_name(vendor: str | None, ip: str) -> str:
    return (vendor or "").strip() or ip


def shelly_name(model: str | None) -> str:
    return f"Shelly · {model}" if model else "Shelly device"


def shelly_notes(gen: int | None, model: str | None, fw: str | None) -> str:
    parts = []
    if gen is not None:
        parts.append(f"Gen{gen}")
    if model:
        parts.append(model)
    if fw:
        parts.append(f"fw {fw}")
    return " · ".join(parts) if parts else "Shelly device"


def needs_review(kind: str, interfaces: list[dict], notes: str = "") -> bool:
    if any(float(i.get("confidence", 1.0)) < 1.0 for i in interfaces):
        return True
    if kind == "unknown":
        return True
    return False


def intermittent(interfaces: list[dict], now_iso: str, threshold_s: int = 300) -> bool:
    """True when connectivity is only fresh over cellular, or only over ssh."""
    from .time import parse_iso

    cutoff = parse_iso(now_iso).timestamp() - threshold_s
    fresh = []
    for i in interfaces:
        seen = i.get("lastSeen") or i.get("last_seen")
        if seen and parse_iso(seen).timestamp() >= cutoff:
            fresh.append(i)
    if not fresh:
        return False
    types = {i.get("network_type") or i.get("type") for i in fresh}
    if "cellular" in types:
        return True
    return types == {"ssh"}
