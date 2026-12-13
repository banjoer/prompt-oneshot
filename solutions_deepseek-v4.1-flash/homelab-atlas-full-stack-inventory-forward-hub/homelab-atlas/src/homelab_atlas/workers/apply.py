"""atlas-apply seat: the only writer of app.db."""

from __future__ import annotations

import time

from ..broker import claim
from ..broker.command_log import (
    get_command, mark_applied, mark_failed, mark_running, runtime_event,
)
from ..broker.topology import ensure_topology
from ..log import get_logger
from ..pipeline.commands import apply_ops, command_problem, execute_command
from ..settings import Settings
from ..store import db, repository
from ..store.migrations import ensure_jobs

SEAT = "atlas-apply"
LEASE_SECONDS = 30
PRESENCE_SECONDS = 15


class ApplySeat:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.log = get_logger("seat.atlas-apply")
        self.stop = False
        self._last_presence = 0.0

    # -- command status (jobs.db) ------------------------------------------
    def _command(self, command_id: str) -> dict | None:
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            return get_command(conn, command_id)
        finally:
            conn.close()

    def _running(self, command_id: str) -> None:
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            mark_running(conn, command_id)
        finally:
            conn.close()

    def _applied(self, command_id: str, result: dict | None) -> None:
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            mark_applied(conn, command_id, result)
            runtime_event(conn, SEAT, "command.applied", {"commandId": command_id})
        finally:
            conn.close()

    def _failed(self, command_id: str, problem: dict) -> None:
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            mark_failed(conn, command_id, problem)
            runtime_event(conn, SEAT, "command.failed", {
                "commandId": command_id, "code": problem.get("code"),
            })
        finally:
            conn.close()

    # -- message handlers ---------------------------------------------------
    def handle_command(self, message: dict) -> None:
        payload = message.get("payload") or {}
        command_id = payload.get("commandId")
        if not command_id:
            return
        command = self._command(command_id)
        if command is None:
            raise RuntimeError("command row missing")
        if command["status"] in ("applied", "failed"):
            return
        self._running(command_id)
        conn = db.connect_app_write(self.settings.app_db)
        try:
            conn.execute("BEGIN IMMEDIATE")
            result = execute_command(
                conn, command_id, payload.get("kind") or command["kind"],
                payload.get("data") or {}, actor="admin",
            )
            conn.commit()
        except Exception as exc:  # noqa: BLE001 - surface the failure on the command
            conn.rollback()
            self._failed(command_id, command_problem(exc))
            return
        finally:
            conn.close()
        self._applied(command_id, result)

    def handle_verify(self, message: dict) -> None:
        self.handle_command(message)

    def handle_apply_ops(self, message: dict) -> None:
        payload = message.get("payload") or {}
        command_id = payload.get("commandId")
        command = self._command(command_id) if command_id else None
        if command_id and command and command["status"] in ("applied", "failed"):
            return
        ops = payload.get("ops") or []
        conn = db.connect_app_write(self.settings.app_db)
        try:
            conn.execute("BEGIN IMMEDIATE")
            touched = apply_ops(conn, ops)
            transitions = repository.recompute_presence(conn, only_ids=touched)
            conn.commit()
        except Exception as exc:  # noqa: BLE001
            conn.rollback()
            if command_id:
                self._failed(command_id, command_problem(exc))
            return
        finally:
            conn.close()
        if command_id:
            result = dict(payload.get("result") or {})
            result["transitions"] = len(transitions)
            self._applied(command_id, result)

    # -- main loop ----------------------------------------------------------
    def _drain(self, queue_name: str, handler) -> int:
        processed = 0
        while not self.stop:
            conn = db.connect_jobs(self.settings.jobs_db)
            try:
                claimed = claim.claim(conn, queue_name, lease_seconds=LEASE_SECONDS)
            finally:
                conn.close()
            if claimed is None:
                return processed
            token = claimed["claimToken"]
            message = claimed["message"]
            from ..broker.worker import LeaseKeeper

            try:
                with LeaseKeeper(self.settings, token):
                    if queue_name == "atlas.command.apply":
                        handler({
                            "payload": message["payload"],
                        })
                    else:
                        handler({"payload": message["payload"]})
            except Exception as exc:  # noqa: BLE001
                self.log.error("apply handler error: %s", type(exc).__name__)
                conn = db.connect_jobs(self.settings.jobs_db)
                try:
                    claim.reject(conn, token, reason=type(exc).__name__)
                finally:
                    conn.close()
                processed += 1
                continue
            conn = db.connect_jobs(self.settings.jobs_db)
            try:
                claim.ack(conn, token)
            finally:
                conn.close()
            processed += 1
        return processed

    def _presence(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_presence < PRESENCE_SECONDS:
            return
        self._last_presence = now
        try:
            conn = db.connect_app_write(self.settings.app_db)
            try:
                conn.execute("BEGIN IMMEDIATE")
                transitions = repository.recompute_presence(conn)
                conn.commit()
            finally:
                conn.close()
            if transitions:
                jconn = db.connect_jobs(self.settings.jobs_db)
                try:
                    runtime_event(jconn, SEAT, "presence.transitions",
                                  {"count": len(transitions)})
                finally:
                    jconn.close()
        except Exception as exc:  # noqa: BLE001 - db may be temporarily unavailable
            self.log.error("presence recompute failed: %s", type(exc).__name__)

    def run(self) -> None:
        ensure_jobs(self.settings)
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            ensure_topology(conn)
        finally:
            conn.close()
        self.log.info("seat %s started", SEAT)
        self._presence(force=True)
        while not self.stop:
            try:
                worked = 0
                worked += self._drain("atlas.command.apply", self.handle_command)
                worked += self._drain("atlas.forward.verify", self.handle_verify)
                worked += self._drain("atlas.ingest.apply", self.handle_apply_ops)
                self._presence()
                if worked == 0:
                    time.sleep(0.2)
            except Exception as exc:  # noqa: BLE001 - keep the seat alive
                self.log.error("apply loop error: %s", type(exc).__name__)
                time.sleep(1.0)
        self.log.info("seat %s stopped", SEAT)

    def shutdown(self) -> None:
        self.stop = True


def run_apply_seat(settings: Settings) -> None:
    seat = ApplySeat(settings)
    seat.run()
