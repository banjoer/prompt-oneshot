"""Process locks and DB-backed leases."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import socket
import time
from typing import Iterator

from .clock import Clock


class LockBusy(RuntimeError):
    pass


@contextmanager
def file_lock(repo: Path, name: str, nonblocking: bool = True) -> Iterator[None]:
    locks_dir = Path(repo) / ".factory" / "locks"
    locks_dir.mkdir(parents=True, exist_ok=True)
    path = locks_dir / f"{name}.lock"
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        flags = fcntl.LOCK_EX
        if nonblocking:
            flags |= fcntl.LOCK_NB
        try:
            fcntl.flock(fd, flags)
        except BlockingIOError as exc:
            raise LockBusy(f"{name} lock is held by another process") from exc
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def execution_lock(repo: Path, nonblocking: bool = True):
    return file_lock(repo, "exec", nonblocking=nonblocking)


def state_lock(repo: Path):
    return file_lock(repo, "state", nonblocking=False)


# -- leases -------------------------------------------------------------
def owner_token() -> str:
    return f"pid:{os.getpid()}:{socket.gethostname()}"


def owner_alive(owner: str) -> bool:
    if not owner.startswith("pid:"):
        return False
    parts = owner.split(":")
    if len(parts) < 3:
        return False
    try:
        pid = int(parts[1])
    except ValueError:
        return False
    host = parts[2]
    if host != socket.gethostname():
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def acquire_lease(conn, name: str, clock: Clock, ttl_seconds: int = 300) -> str:
    owner = owner_token()
    now = clock.now()
    expires = clock.after(ttl_seconds)
    conn.execute(
        "INSERT INTO leases(name, owner, acquired_at, expires_at) VALUES (?,?,?,?) "
        "ON CONFLICT(name) DO UPDATE SET owner=excluded.owner, acquired_at=excluded.acquired_at, expires_at=excluded.expires_at",
        (name, owner, now, expires),
    )
    return owner


def renew_lease(conn, name: str, owner: str, clock: Clock, ttl_seconds: int = 300) -> None:
    conn.execute(
        "UPDATE leases SET expires_at=? WHERE name=? AND owner=?",
        (clock.after(ttl_seconds), name, owner),
    )


def release_lease(conn, name: str, owner: str) -> None:
    conn.execute("DELETE FROM leases WHERE name=? AND owner=?", (name, owner))


def lease_live(row, clock: Clock) -> bool:
    if row is None:
        return False
    try:
        expires = row["expires_at"]
    except Exception:
        return False
    if expires < clock.now():
        return False
    return owner_alive(row["owner"])
