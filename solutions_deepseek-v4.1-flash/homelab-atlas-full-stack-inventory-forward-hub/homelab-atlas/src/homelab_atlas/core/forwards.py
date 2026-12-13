"""Forward declaration status derivation, snippets and Termius fields."""

from __future__ import annotations


def ssh_snippet(
    bind_port: int,
    target_host: str,
    target_port: int,
    ssh_user: str,
    vps_host: str,
) -> str:
    return (
        "ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 "
        "-o ServerAliveCountMax=3 -R "
        f"127.0.0.1:{bind_port}:{target_host}:{target_port} {ssh_user}@{vps_host}"
    )


def termius(bind_port: int, target_host: str, target_port: int, vps_host: str) -> dict:
    return {
        "host": vps_host,
        "port": 22,
        "remoteForward": f"{bind_port} → {target_host}:{target_port}",
    }


def status_of(forward: dict, listener: dict | None, now_ts: float) -> str:
    """Derive a forward status; never optimistic.

    desired=down + listener      -> still_listening
    desired=down, no listener    -> down
    disabled + listener          -> conflict
    listener present             -> active
    never verified, young        -> pending
    otherwise                    -> unverified
    """
    from ..core.time import parse_iso

    if forward["desired_state"] == "down":
        return "still_listening" if listener else "down"
    if listener:
        return "conflict" if not forward["enabled"] else "active"
    if not forward.get("last_verified_at"):
        created = parse_iso(forward["created_at"]).timestamp()
        return "pending" if now_ts - created < 120 else "unverified"
    return "unverified"


def diff_lines(declaration: dict, listener: dict | None, collision: dict | None) -> list[str]:
    direction = declaration.get("direction", "remote")
    line = (
        f"add {direction} forward {declaration.get('bindAddr')}:{declaration.get('bindPort')}"
        f" -> {declaration.get('targetHost')}:{declaration.get('targetPort')}"
    )
    lines: list[str] = []
    if collision:
        lines.append(f"! collision {collision.get('kind')} on "
                     f"{declaration.get('bindAddr')}:{declaration.get('bindPort')}")
        lines.append(f"! {line}")
    else:
        lines.append(f"+ {line}")
    if listener:
        lines.append(
            f"= listener {listener.get('bindAddr')}:{listener.get('port')} "
            f"owned by {listener.get('sshUser') or 'unknown'}"
        )
    else:
        lines.append("= listener none observed")
    return lines
