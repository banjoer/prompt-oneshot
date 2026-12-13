"""SSH forward declaration helpers: snippets, Termius fields, status."""

from __future__ import annotations

from datetime import datetime

from homelab_atlas.core.time import age_seconds, parse_iso

PENDING_GRACE_SECONDS = 120


def ssh_snippet(forward: dict, ssh_user: str, vps_host: str) -> str:
    return (
        "ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 "
        "-o ServerAliveCountMax=3 "
        f"-R {forward['bindAddr']}:{forward['bindPort']}:"
        f"{forward['targetHost']}:{forward['targetPort']} "
        f"{ssh_user}@{vps_host}"
    )


def termius_fields(forward: dict, vps_host: str) -> dict:
    return {
        "host": vps_host,
        "port": 22,
        "remoteForward": f"{forward['bindPort']} → {forward['targetHost']}:{forward['targetPort']}",
    }


def forward_status(forward: dict, listener: dict | None, now: datetime) -> str:
    desired = forward.get("desiredState") or forward.get("desired_state") or "up"
    last_verified = forward.get("lastVerifiedAt") or forward.get("last_verified_at")
    created = forward.get("createdAt") or forward.get("created_at")

    if desired == "down":
        return "still_listening" if listener else "down"
    if listener:
        return "active"

    if last_verified:
        return "unverified"
    age = age_seconds(created, now)
    if age is not None and age < PENDING_GRACE_SECONDS:
        return "pending"
    return "unverified"


def is_recent(last_seen: str | None, now: datetime, threshold_seconds: int = 300) -> bool:
    age = age_seconds(last_seen, now)
    return age is not None and age <= threshold_seconds


def is_older_than(value: str | None, now: datetime, seconds: float) -> bool:
    dt = parse_iso(value)
    if dt is None:
        return True
    return (now - dt).total_seconds() > seconds


def diff_lines(forward: dict, listener: dict | None, collision: dict | None) -> list[str]:
    lines = [
        f"+ add {forward['direction']} forward {forward['bindAddr']}:{forward['bindPort']} "
        f"-> {forward['targetHost']}:{forward['targetPort']}"
    ]
    if listener:
        lines.append(
            f"= observed listener {listener['bindAddr']}:{listener['port']} "
            f"({listener.get('sshUser') or 'unknown user'})"
        )
    if collision:
        if collision.get("kind") == "declared":
            lines.append(
                f"! bind {collision['bindAddr']}:{collision['bindPort']} is already declared"
            )
        else:
            lines.append(
                f"! bind {collision['bindAddr']}:{collision['bindPort']} already has an "
                "observed listener with no declaration"
            )
    return lines
