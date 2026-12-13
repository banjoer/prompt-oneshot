"""atlas-ingest seat: read-only normalization and publish."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from homelab_atlas.broker.claim import Claim
from homelab_atlas.broker.publish import publish
from homelab_atlas.broker.topology import (
    QUEUE_AGENT,
    QUEUE_SCAN,
    ROUTING_APPLY,
    ROUTING_AGENT,
    ROUTING_SCAN,
)
from homelab_atlas.broker.worker import BrokerWorker
from homelab_atlas.log import error
from homelab_atlas.pipeline.agent import normalize_agent
from homelab_atlas.pipeline.commands import CommandFailure, mark_failed, mark_running
from homelab_atlas.pipeline.scan import normalize_scan
from homelab_atlas.store.db import connect_app
from homelab_atlas.store.paths import Paths


class IngestSeat:
    def __init__(self, paths: Paths, stop: threading.Event):
        self.paths = paths
        self.stop = stop
        self.worker = BrokerWorker(
            "atlas-ingest",
            paths.jobs_db,
            [QUEUE_SCAN, QUEUE_AGENT],
            self.handle,
            stop,
        )

    def run(self) -> None:
        self.worker.run()

    def handle(self, job: Claim, jobs: sqlite3.Connection) -> None:
        command_id = job.payload.get("commandId")
        request = job.payload.get("request") or {}
        try:
            if command_id:
                mark_running(jobs, command_id)
            conn = connect_app(self.paths.app_db, readonly=True)
            try:
                if job.routing_key == ROUTING_SCAN:
                    ops = normalize_scan(
                        conn,
                        request,
                        command_id=command_id,
                        collector_id=request.get("collectorId") or "home",
                    )
                elif job.routing_key == ROUTING_AGENT:
                    ops = normalize_agent(
                        conn,
                        request,
                        command_id=command_id,
                        device_id=request["deviceId"],
                        collector_id=request.get("collectorId") or "macbook-agent",
                    )
                else:
                    raise CommandFailure("field_invalid", f"unexpected ingest route {job.routing_key}")
            finally:
                conn.close()
            publish(
                jobs,
                ROUTING_APPLY,
                {
                    "commandId": command_id,
                    "kind": "ingest.apply",
                    "request": ops,
                },
            )
        except Exception as exc:  # noqa: BLE001
            error("ingest normalization failed", queue=job.queue_name, error=str(exc))
            if command_id:
                problem = (
                    exc.problem()
                    if isinstance(exc, CommandFailure)
                    else {
                        "type": "https://homelab-atlas.local/problems/internal_error",
                        "title": "Internal error",
                        "status": 500,
                        "code": "internal_error",
                        "detail": str(exc),
                    }
                )
                mark_failed(jobs, command_id, problem)
