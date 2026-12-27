"""SQLite state store helpers (WAL, foreign keys, parameterized queries)."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any, Iterator

from ..clock import Clock
from .migrations import apply_migrations


class Database:
    def __init__(self, repo: Path, clock: Clock | None = None, create: bool = True):
        self.repo = Path(repo)
        self.factory_dir = self.repo / ".factory"
        self.state_dir = self.factory_dir / "state"
        self.path = self.state_dir / "switchyard.db"
        self.clock = clock or Clock()
        self._local = threading.local()
        if create:
            self.ensure()

    def ensure(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.state_dir, 0o700)
        except OSError:
            pass
        new = not self.path.exists()
        conn = self.connect()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            apply_migrations(conn, self.clock.now())
        finally:
            conn.close()
        for p in [self.path, Path(str(self.path) + "-wal"), Path(str(self.path) + "-shm")]:
            if p.exists():
                try:
                    os.chmod(p, 0o600)
                except OSError:
                    pass
        if new:
            self.timeline("state", None, "state_created", "runtime", "State database initialized")

    def connect(self) -> sqlite3.Connection:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        return conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    # -- meta helpers -------------------------------------------------
    def get_meta(self, key: str, default: Any = None, conn: sqlite3.Connection | None = None) -> Any:
        own = conn is None
        conn = conn or self.connect()
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            if row is None:
                return default
            try:
                return json.loads(row["value"])
            except (ValueError, TypeError):
                return row["value"]
        finally:
            if own:
                conn.close()

    def set_meta(self, key: str, value: Any, conn: sqlite3.Connection | None = None) -> None:
        own = conn is None
        conn = conn or self.connect()
        try:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value, sort_keys=True)),
            )
            if own:
                conn.commit()
        finally:
            if own:
                conn.close()

    def timeline(
        self,
        ticket: int | None,
        kind: str,
        actor: str,
        summary: str,
        data: Any = None,
        dedupe_key: str | None = None,
        at: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        own = conn is None
        conn = conn or self.connect()
        try:
            conn.execute(
                "INSERT OR IGNORE INTO timeline(at, ticket, kind, actor, summary, data_json, dedupe_key) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    at or self.clock.now(),
                    ticket,
                    kind,
                    actor,
                    summary,
                    json.dumps(data, sort_keys=True) if data is not None else None,
                    dedupe_key,
                ),
            )
            if own:
                conn.commit()
        finally:
            if own:
                conn.close()

    def get_ticket(self, number: int, conn: sqlite3.Connection | None = None) -> sqlite3.Row | None:
        own = conn is None
        conn = conn or self.connect()
        try:
            return conn.execute("SELECT * FROM tickets WHERE number=?", (number,)).fetchone()
        finally:
            if own:
                conn.close()

    def get_issue(self, number: int, conn: sqlite3.Connection | None = None) -> dict[str, Any] | None:
        return self.get_meta(f"issue:{number}", None, conn)

    def put_issue(self, number: int, issue: dict[str, Any], conn: sqlite3.Connection | None = None) -> None:
        self.set_meta(f"issue:{number}", issue, conn)

    def get_workstream(self, ticket: int, wsid: str, conn: sqlite3.Connection | None = None) -> sqlite3.Row | None:
        own = conn is None
        conn = conn or self.connect()
        try:
            return conn.execute(
                "SELECT * FROM workstreams WHERE ticket=? AND id=?", (ticket, wsid)
            ).fetchone()
        finally:
            if own:
                conn.close()

    def list_workstreams(self, ticket: int, conn: sqlite3.Connection | None = None) -> list[sqlite3.Row]:
        own = conn is None
        conn = conn or self.connect()
        try:
            return list(
                conn.execute(
                    "SELECT * FROM workstreams WHERE ticket=? ORDER BY id", (ticket,)
                ).fetchall()
            )
        finally:
            if own:
                conn.close()

    def list_workstreams_all(self, conn: sqlite3.Connection | None = None) -> list[sqlite3.Row]:
        own = conn is None
        conn = conn or self.connect()
        try:
            return list(conn.execute("SELECT * FROM workstreams ORDER BY ticket, id").fetchall())
        finally:
            if own:
                conn.close()

    def list_events(self, ticket: int | None = None, state: str | None = "pending") -> list[sqlite3.Row]:
        q = "SELECT * FROM events WHERE 1=1"
        params: list[Any] = []
        if ticket is not None:
            q += " AND ticket=?"
            params.append(ticket)
        if state is not None:
            q += " AND state=?"
            params.append(state)
        q += " ORDER BY id"
        with self.read() as conn:
            return list(conn.execute(q, params).fetchall())

    def list_questions(self, ticket: int | None = None, state: str | None = None) -> list[sqlite3.Row]:
        q = "SELECT * FROM questions WHERE 1=1"
        params: list[Any] = []
        if ticket is not None:
            q += " AND ticket=?"
            params.append(ticket)
        if state is not None:
            q += " AND state=?"
            params.append(state)
        q += " ORDER BY asked_at, id"
        with self.read() as conn:
            return list(conn.execute(q, params).fetchall())

    def list_runs(self, state: str | None = None) -> list[sqlite3.Row]:
        q = "SELECT * FROM runs"
        params: list[Any] = []
        if state is not None:
            q += " WHERE state=?"
            params.append(state)
        q += " ORDER BY started_at, id"
        with self.read() as conn:
            return list(conn.execute(q, params).fetchall())

    def list_plans(self, ticket: int | None = None) -> list[sqlite3.Row]:
        q = "SELECT * FROM plans"
        params: list[Any] = []
        if ticket is not None:
            q += " WHERE ticket=?"
            params.append(ticket)
        q += " ORDER BY created_at, id"
        with self.read() as conn:
            return list(conn.execute(q, params).fetchall())

    def list_gates(self, ticket: int | None = None, wsid: str | None = None) -> list[sqlite3.Row]:
        q = "SELECT * FROM gates WHERE 1=1"
        params: list[Any] = []
        if ticket is not None:
            q += " AND ticket=?"
            params.append(ticket)
        if wsid is not None:
            q += " AND workstream_id=?"
            params.append(wsid)
        q += " ORDER BY created_at, id"
        with self.read() as conn:
            return list(conn.execute(q, params).fetchall())

    def write_log(self, name: str, text: str) -> Path:
        logs_dir = self.factory_dir / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(logs_dir, 0o700)
        except OSError:
            pass
        path = logs_dir / name
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        return path

    def append_log(self, name: str, text: str) -> Path:
        logs_dir = self.factory_dir / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(logs_dir, 0o700)
        except OSError:
            pass
        path = logs_dir / name
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, text.encode("utf-8"))
        finally:
            os.close(fd)
        return path
