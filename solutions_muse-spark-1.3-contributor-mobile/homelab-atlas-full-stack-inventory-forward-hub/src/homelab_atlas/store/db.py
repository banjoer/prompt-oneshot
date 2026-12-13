"""SQLite connections.

``app.db`` is opened read-only by the API. Only the apply seat (and the
documented offline migrate/seed/reset commands) open it for writing.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from urllib.parse import quote


class LibraryOffline(RuntimeError):
    """The library root or app.db is missing/corrupt."""


def _chmod600(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def connect_app(path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    path = Path(path)
    if readonly and not path.exists():
        raise LibraryOffline(f"app.db is missing at {path}")
    mode = "ro" if readonly else "rwc"
    uri = f"file:{quote(str(path))}?mode={mode}"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=15.0, check_same_thread=False)
    except sqlite3.Error as exc:
        raise LibraryOffline(f"cannot open app.db: {exc}") from exc
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("PRAGMA foreign_keys=ON")
        if readonly:
            conn.execute("PRAGMA query_only=ON")
        else:
            conn.execute("PRAGMA journal_mode=WAL")
            _chmod600(path)
    except sqlite3.Error as exc:
        conn.close()
        raise LibraryOffline(f"cannot use app.db: {exc}") from exc
    return conn


def connect_jobs(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    uri = f"file:{quote(str(path))}?mode=rwc"
    conn = sqlite3.connect(uri, uri=True, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=8000")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    _chmod600(path)
    return conn


def integrity_ok(path: Path) -> tuple[bool, str]:
    if not path.exists():
        return False, "missing"
    try:
        conn = sqlite3.connect(f"file:{quote(str(path))}?mode=ro", uri=True, timeout=5.0)
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            return (row is not None and row[0] == "ok"), (row[0] if row else "empty result")
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, str(exc)
