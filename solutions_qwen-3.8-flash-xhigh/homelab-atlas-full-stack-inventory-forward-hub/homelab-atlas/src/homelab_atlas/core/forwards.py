"""Forward declaration helpers: snippets, Termius fields and status rules."""

from __future__ import annotations

from datetime import timedelta

from homelab_atlas.core.time import parse_iso, utc_now_ms

BIND_PREFIX = "127.0.0.1"
FORWARD_PORT_MIN = 20000
FORWARD_PORT_MAX = 29999
TARGET_PORT_MIN = 1
TARGET_PORT_MAX = 65535
PENDING_WINDOW = timedelta(seconds=120)


def snippet(bind_port: int, target_host: str, target_port: int, ssh_user: str, vps_host: str) -> str:
    return (
        "ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 "
        "-o ServerAliveCountMax=3 -R "
        f"{BIND_PREFIX}:{bind_port}:{target_host}:{target_port} {ssh_user}@{vps_host}"
    )


def termius(bind_port: int, target_host: str, target_port: int, vps_host: str) -> dict:
    return {
        "host": vps_host,
        "port": 22,
        "remoteForward": f"{bind_port} → {target_host}:{target_port}",
    }


def forward_age_seconds(created_at: str | None, now) -> float:
    parsed = parse_iso(created_at)
    if parsed is None:
        return 10**9
    return (now - parsed).total_seconds()


def compute_status(
    *,
    desired_state: str,
    last_verified_at: str | None,
    created_at: str,
    has_listener: bool,
    enabled: bool = True,
    now=None,
) -> str:
    """Return one of active, pending, unverified, down, still_listening, conflict."""
    now = now or utc_now_ms()
    if not enabled:
        return "still_listening" if has_listener else "down"
    if desired_state == "down":
        return "still_listening" if has_listener else "down"
    if has_listener:
        return "active"
    age = forward_age_seconds(created_at, now)
    if last_verified_at is None and age < PENDING_WINDOW.total_seconds():
        return "pending"
    return "unverified"


def validate_bind(bind_addr: str | None, bind_port: int | None) -> str | None:
    if (bind_addr or BIND_PREFIX) != BIND_PREFIX:
        return "bindAddr must be 127.0.0.1"
    if bind_port is None or not (FORWARD_PORT_MIN <= int(bind_port) <= FORWARD_PORT_MAX):
        return f"bindPort must be between {FORWARD_PORT_MIN} and {FORWARD_PORT_MAX}"
    return None


def validate_target(target_port: int | None) -> str | None:
    if target_port is None or not (TARGET_PORT_MIN <= int(target_port) <= TARGET_PORT_MAX):
        return f"targetPort must be between {TARGET_PORT_MIN} and {TARGET_PORT_MAX}"
    return None


def diff_lines(declaration: dict, observed: dict | None, collision: dict | None) -> list[str]:
    direction = declaration.get("direction", "remote")
    line = (
        f"+ add {direction} forward {declaration['bindAddr']}:{declaration['bindPort']} "
        f"-> {declaration['targetHost']}:{declaration['targetPort']}"
    )
    lines = [line]
    if observed:
        lines.append(
            f"= listener {observed['bindAddr']}:{observed['port']} owned by "
            f"{observed.get('sshUser') or 'unknown'} ({observed.get('sessionId') or 'no session'})"
        )
    if collision:
        lines.append(
            f"! collision: {collision.get('reason', 'bind address already in use')} "
            f"({collision.get('kind', 'declared')})"
        )
    return lines
