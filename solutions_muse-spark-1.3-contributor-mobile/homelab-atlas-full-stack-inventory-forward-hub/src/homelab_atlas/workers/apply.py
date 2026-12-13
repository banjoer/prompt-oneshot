"""atlas-apply seat: the only writer of app.db."""

from __future__ import annotations

import sqlite3
import threading
import time

from homelab_atlas.broker.claim import Claim
from homelab_atlas.broker.topology import (
    QUEUE_APPLY,
    QUEUE_COMMAND,
    QUEUE_VERIFY,
    ROUTING_APPLY,
    ROUTING_COMMAND,
    ROUTING_VERIFY,
)
from homelab_atlas.broker.worker import BrokerWorker
from homelab_atlas.log import error
from homelab_atlas.pipeline import commands as command_pipeline
from homelab_atlas.store import repository as repo
from homelab_atlas.store.db import connect_app
from homelab_atlas.store.paths import Paths


class ApplySeat:
    def __init__(self, paths: Paths, stop: threading.Event):
        self.paths = paths
        self.stop = stop
        self.last_presence = 0.0
        self.worker = BrokerWorker(
            "atlas-apply",
            paths.jobs_db,
            [QUEUE_APPLY, QUEUE_COMMAND, QUEUE_VERIFY],
            self.handle,
            stop,
            on_idle=self.presence_tick,
        )

    def run(self) -> None:
        self.worker.run()

    def presence_tick(self) -> None:
        now = time.monotonic()
        if now - self.last_presence < 15 and self.last_presence != 0.0:
            return
        self.last_presence = now
        conn = connect_app(self.paths.app_db, readonly=False)
        try:
            repo.recompute_presence(conn)
        finally:
            conn.close()

    def handle(self, job: Claim, jobs: sqlite3.Connection) -> None:
        conn = connect_app(self.paths.app_db, readonly=False)
        try:
            if job.routing_key == ROUTING_APPLY:
                self._apply_ingest(conn, jobs, job)
            elif job.routing_key == ROUTING_COMMAND:
                self._run_command(conn, jobs, job)
            elif job.routing_key == ROUTING_VERIFY:
                self._verify(conn, jobs, job)
            else:
                error("unexpected apply route", route=job.routing_key)
        finally:
            conn.close()

    def _apply_ingest(self, conn: sqlite3.Connection, jobs: sqlite3.Connection, job: Claim) -> None:
        command_id = job.payload.get("commandId")
        request = job.payload.get("request") or {}
        if command_id:
            existing = command_pipeline.reload_command(jobs, command_id)
            if existing is not None and existing["status"] == "applied":
                return
        try:
            result = repo.apply_normalized(conn, request)
            if command_id:
                command_pipeline.mark_applied(jobs, command_id, result)
        except Exception as exc:  # noqa: BLE001
            error("apply ingest failed", error=str(exc))
            if command_id:
                command_pipeline.mark_failed(
                    jobs,
                    command_id,
                    {
                        "type": "https://homelab-atlas.local/problems/internal_error",
                        "title": "Internal error",
                        "status": 500,
                        "code": "internal_error",
                        "detail": str(exc),
                    },
                )

    def _run_command(self, conn: sqlite3.Connection, jobs: sqlite3.Connection, job: Claim) -> None:
        command_id = job.payload.get("commandId")
        kind = job.payload.get("kind") or ""
        request = job.payload.get("request") or {}
        if not command_id:
            return
        existing = command_pipeline.reload_command(jobs, command_id)
        if existing is not None and existing["status"] == "applied":
            return
        try:
            command_pipeline.execute(
                conn,
                jobs,
                command_id=command_id,
                kind=kind,
                request=request,
            )
        except command_pipeline.CommandFailure:
            # execute() already persisted a failed command; do not retry writes.
            return
        except Exception as exc:  # noqa: BLE001
            error("command execution failed", kind=kind, error=str(exc))

    def _verify(self, conn: sqlite3.Connection, jobs: sqlite3.Connection, job: Claim) -> None:
        command_id = job.payload.get("commandId")
        forward_id = job.payload.get("forwardId") or (job.payload.get("request") or {}).get("forwardId")
        if command_id:
            existing = command_pipeline.reload_command(jobs, command_id)
            if existing is not None and existing["status"] == "applied":
                return
        try:
            result = repo.verify_forward(conn, forward_id, actor="admin")
            if command_id:
                command_pipeline.mark_applied(jobs, command_id, result)
        except Exception as exc:  # noqa: BLE001
            error("forward verification failed", error=str(exc))
            if command_id:
                command_pipeline.mark_failed(
                    jobs,
                    command_id,
                    {
                        "type": "https://homelab-atlas.local/problems/not_found",
                        "title": "Not found",
                        "status": 404,
                        "code": "not_found",
                        "detail": str(exc),
                    },
                    status="failed",
                )
