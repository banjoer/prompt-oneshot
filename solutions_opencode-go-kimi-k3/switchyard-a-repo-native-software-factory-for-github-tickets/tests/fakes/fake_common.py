"""Shared helpers for scripted fake executables (no network, no credentials)."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def read_clock(env: dict | None = None) -> str:
    env = os.environ if env is None else env
    path = env.get("SWITCHYARD_CLOCK_FILE")
    if path:
        try:
            val = Path(path).read_text(encoding="utf-8").strip()
            if val:
                return val
        except OSError:
            pass
    return "2026-01-14T10:00:00Z"


class FileLock:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.fd = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
            self.fd = None


def atomic_write_json(path: Path, obj: Any, mode: int = 0o600) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def load_json_locked(path: Path, default: Any = None) -> Any:
    path = Path(path)
    lock = Path(str(path) + ".lock")
    with FileLock(lock):
        if not path.exists():
            return default
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)


def save_json_locked(path: Path, obj: Any) -> None:
    path = Path(path)
    lock = Path(str(path) + ".lock")
    with FileLock(lock):
        atomic_write_json(path, obj)


def append_jsonl_locked(path: Path, obj: Any) -> None:
    path = Path(path)
    lock = Path(str(path) + ".lock")
    with FileLock(lock):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, (json.dumps(obj, sort_keys=True) + "\n").encode("utf-8"))
        finally:
            os.close(fd)


def next_counter(state_dir: Path, key: str) -> int:
    state_dir = Path(state_dir)
    safe = sha256_hex(key)[:24]
    lock_path = state_dir / "locks" / f"counter-{safe}.lock"
    counter_path = state_dir / "counters" / f"{safe}.json"
    with FileLock(lock_path):
        idx = 0
        if counter_path.exists():
            try:
                idx = int(json.loads(counter_path.read_text(encoding="utf-8")).get("n", 0))
            except (ValueError, OSError):
                idx = 0
        atomic_write_json(counter_path, {"key": key, "n": idx + 1})
        return idx
