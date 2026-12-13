"""atlas-ingest seat: read-only resolution, publishes normalized work."""

from __future__ import annotations

import threading

from ..broker import publish
from ..broker.command_log import mark_failed, mark_running, runtime_event
from ..log import get_logger
from ..pipeline.agent import resolve_agent
from ..pipeline.scan import resolve_scan
from ..settings import Settings
from ..store import db
from ..store.migrations import ensure_jobs
from ..broker.topology import ensure_topology

SEAT = "atlas-ingest"


class IngestSeat:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.log = get_logger("seat.atlas-ingest")
        self.stopping = threading.Event()

    def _fail(self, command_id: str | None, detail: str, code: str = "internal_error") -> None:
        if not command_id:
            return
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            mark_failed(conn, command_id, {"code": code, "detail": detail})
            runtime_event(conn, SEAT, "command.failed", {"commandId": command_id, "code": code})
        finally:
            conn.close()

    def _run_resolver(self, message: dict, resolver) -> None:
        payload = message.get("payload") or {}
        command_id = payload.get("commandId")
        conn_jobs = db.connect_jobs(self.settings.jobs_db)
        try:
            if command_id:
                mark_running(conn_jobs, command_id)
        finally:
            conn_jobs.close()
        try:
            app = db.connect_app_read(self.settings.app_db)
            try:
                resolved = resolver(app)
            finally:
                app.close()
            conn_jobs = db.connect_jobs(self.settings.jobs_db)
            try:
                publish.publish_apply(conn_jobs, {
                    "commandId": command_id,
                    "kind": payload.get("kind"),
                    "ops": resolved["ops"],
                    "result": resolved["result"],
                }, command_id)
                runtime_event(conn_jobs, SEAT, "ingest.normalized", {
                    "commandId": command_id, "ops": len(resolved["ops"]),
                })
            finally:
                conn_jobs.close()
        except Exception as exc:  # noqa: BLE001 - a failed sighting must be visible, not fatal
            self.log.error("resolution failed: %s", type(exc).__name__)
            code = "field_invalid" if isinstance(exc, ValueError) else "internal_error"
            self._fail(command_id, str(exc) or "resolution failed", code)

    def handle_scan(self, message: dict) -> None:
        payload = message.get("payload") or {}
        body = payload.get("scan") or {}
        collector_id = payload.get("collectorId") or "home"

        def resolver(app):
            return resolve_scan(app, body, collector_id)

        self._run_resolver(message, resolver)

    def handle_agent(self, message: dict) -> None:
        payload = message.get("payload") or {}
        body = payload.get("heartbeat") or {}
        token = payload.get("token") or {}

        def resolver(app):
            return resolve_agent(app, body, token)

        self._run_resolver(message, resolver)

    def run(self) -> None:
        from ..broker.worker import Worker

        ensure_jobs(self.settings)
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            ensure_topology(conn)
        finally:
            conn.close()
        scan_worker = Worker(self.settings, "atlas.ingest.scan", self.handle_scan, SEAT)
        agent_worker = Worker(self.settings, "atlas.ingest.agent", self.handle_agent, SEAT)
        threads = [
            threading.Thread(target=scan_worker.run_forever, args=(self.stopping.is_set,),
                             name="ingest-scan", daemon=True),
            threading.Thread(target=agent_worker.run_forever, args=(self.stopping.is_set,),
                             name="ingest-agent", daemon=True),
        ]
        for thread in threads:
            thread.start()
        self.stopping.wait()
        for thread in threads:
            thread.join(timeout=5)

    def stop(self) -> None:
        self.stopping.set()


def run_ingest_seat(settings: Settings) -> None:
    seat = IngestSeat(settings)
    seat.run()
