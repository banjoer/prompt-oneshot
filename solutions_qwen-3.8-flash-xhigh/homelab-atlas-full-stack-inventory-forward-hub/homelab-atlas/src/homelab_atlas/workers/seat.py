"""Seat runtime: atlas-ingest and atlas-apply.

The ingest seat reads app.db read-only and publishes normalized work.
The apply seat is the only writer of app.db and also owns presence.
"""

from __future__ import annotations

import json
import threading
import time

from homelab_atlas.broker.claim import Claim
from homelab_atlas.broker.publish import publish
from homelab_atlas.broker.topology import ensure_topology
from homelab_atlas.broker.worker import Consumer
from homelab_atlas.core.presence import recompute_presence
from homelab_atlas.core.time import iso, iso_now, utc_now_ms
from homelab_atlas.log import get_logger
from homelab_atlas.pipeline.agent import apply_agent, normalize_agent
from homelab_atlas.pipeline.commands import dispatch
from homelab_atlas.pipeline.scan import apply_scan, normalize_scan
from homelab_atlas.pipeline.verify import CommandProblem, verify_forward
from homelab_atlas.settings import Settings
from homelab_atlas.store.db import connect_app_rw, connect_jobs

log = get_logger("workers.seat")

SEAT_INGEST = "atlas-ingest"
SEAT_APPLY = "atlas-apply"


def update_seat(jobs_conn, seat: str, state: str, *, pid: int | None = None, detail: str | None = None) -> None:
    now = iso_now()
    existing = jobs_conn.execute("SELECT seat FROM seat_state WHERE seat = ?", (seat,)).fetchone()
    if existing is None:
        jobs_conn.execute(
            "INSERT INTO seat_state(seat, state, pid, since, restarts, detail, heartbeat_at)"
            " VALUES(?, ?, ?, ?, 0, ?, ?)",
            (seat, state, pid, now, detail, now),
        )
    else:
        jobs_conn.execute(
            "UPDATE seat_state SET state = ?, pid = COALESCE(?, pid), detail = ?, heartbeat_at = ?"
            " WHERE seat = ?",
            (state, pid, detail, now, seat),
        )


def mark_command(
    jobs_conn,
    command_id: str | None,
    status: str,
    *,
    result: dict | None = None,
    problem: dict | None = None,
) -> None:
    if not command_id:
        return
    jobs_conn.execute(
        "UPDATE commands SET status = ?, result_json = ?, problem_json = ?, updated_at = ?"
        " WHERE id = ?",
        (
            status,
            json.dumps(result, separators=(",", ":")) if result is not None else None,
            json.dumps(problem, separators=(",", ":")) if problem is not None else None,
            iso_now(),
            command_id,
        ),
    )


def _command_id(claim_obj: Claim) -> str | None:
    payload = claim_obj.payload or {}
    return payload.get("commandId")


class _Seat:
    seat_name = "seat"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.stop_event = threading.Event()
        self.jobs_path = settings.jobs_db
        self._last_heartbeat = 0.0

    def heartbeat(self, jobs_conn) -> None:
        now = time.monotonic()
        if now - self._last_heartbeat < 5.0:
            return
        self._last_heartbeat = now
        update_seat(jobs_conn, self.seat_name, "running", pid=__import__("os").getpid())

    def run(self) -> None:
        import signal

        def _stop(signum, frame):
            self.stop_event.set()

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)

        bootstrap = connect_jobs(self.jobs_path)
        try:
            ensure_topology(bootstrap)
            update_seat(
                bootstrap,
                self.seat_name,
                "running",
                pid=__import__("os").getpid(),
                detail="started",
            )
        finally:
            bootstrap.close()

        try:
            self.consume()
        finally:
            final = connect_jobs(self.jobs_path)
            try:
                update_seat(final, self.seat_name, "stopped", detail="graceful shutdown")
            finally:
                final.close()


class IngestSeat(_Seat):
    seat_name = SEAT_INGEST

    def consume(self) -> None:
        consumer = Consumer(
            self.jobs_path,
            ["atlas.ingest.scan", "atlas.ingest.agent"],
            self.handle,
            self.stop_event,
            name=SEAT_INGEST,
            on_idle=self.idle,
            on_dead=self.handle_dead,
        )
        consumer.run()

    def handle_dead(self, claim_obj: Claim, reason: str) -> None:
        jobs_conn = connect_jobs(self.jobs_path)
        try:
            mark_command(
                jobs_conn,
                _command_id(claim_obj),
                "failed",
                problem={"code": "internal_error", "detail": reason[:500]},
            )
        finally:
            jobs_conn.close()

    def idle(self) -> None:
        conn = connect_jobs(self.jobs_path)
        try:
            self.heartbeat(conn)
        finally:
            conn.close()

    def handle(self, claim_obj: Claim) -> None:
        payload = claim_obj.payload or {}
        command_id = payload.get("commandId")
        body = payload.get("body") or {}
        received_at = payload.get("receivedAt") or iso_now()
        credential = payload.get("credential") or {}
        jobs_conn = connect_jobs(self.jobs_path)
        try:
            mark_command(jobs_conn, command_id, "running")
            if claim_obj.queue_name == "atlas.ingest.scan":
                work = normalize_scan(body)
                kind = "scan"
            else:
                work = normalize_agent(body)
                kind = "agent"
            publish(
                jobs_conn,
                "ingest.apply",
                {
                    "commandId": command_id,
                    "kind": kind,
                    "work": work,
                    "receivedAt": received_at,
                    "credentialIdentifier": credential.get("identifier"),
                    "tokenDeviceId": credential.get("deviceId"),
                },
            )
        finally:
            jobs_conn.close()


class ApplySeat(_Seat):
    seat_name = SEAT_APPLY

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self._last_presence = 0.0

    def consume(self) -> None:
        self.recompute_now()
        self._last_presence = time.monotonic()
        consumer = Consumer(
            self.jobs_path,
            ["atlas.ingest.apply", "atlas.command.apply", "atlas.forward.verify"],
            self.handle,
            self.stop_event,
            name=SEAT_APPLY,
            on_idle=self.idle,
            on_dead=self.handle_dead,
        )
        consumer.run()

    def recompute_now(self) -> list[dict]:
        conn = connect_app_rw(self.settings.app_db)
        try:
            return recompute_presence(conn)
        finally:
            conn.close()

    def idle(self) -> None:
        now = time.monotonic()
        jobs_conn = connect_jobs(self.jobs_path)
        try:
            self.heartbeat(jobs_conn)
        finally:
            jobs_conn.close()
        if now - self._last_presence >= 15.0:
            self._last_presence = now
            try:
                self.recompute_now()
            except Exception:
                log.exception("presence recompute failed")

    def handle(self, claim_obj: Claim) -> None:
        payload = claim_obj.payload or {}
        command_id = payload.get("commandId")
        jobs_conn = connect_jobs(self.jobs_path)
        try:
            mark_command(jobs_conn, command_id, "running")
            try:
                result = self._dispatch(claim_obj, payload)
            except CommandProblem as problem:
                mark_command(
                    jobs_conn,
                    command_id,
                    "failed",
                    problem={"code": problem.code, "detail": problem.detail},
                )
                return
            mark_command(jobs_conn, command_id, "applied", result=result)
        finally:
            jobs_conn.close()

    def _dispatch(self, claim_obj: Claim, payload: dict) -> dict:
        conn = connect_app_rw(self.settings.app_db)
        try:
            if claim_obj.queue_name == "atlas.ingest.apply":
                kind = payload.get("kind")
                work = payload.get("work") or {}
                received_at = payload.get("receivedAt") or iso_now()
                if kind == "scan":
                    result = apply_scan(conn, work, received_at=received_at)
                else:
                    result = apply_agent(
                        conn,
                        work,
                        received_at=received_at,
                        token_device_id=payload.get("tokenDeviceId"),
                    )
                recompute_presence(conn, touched=result.get("touchedDeviceIds"))
                return result
            if claim_obj.queue_name == "atlas.forward.verify":
                result = verify_forward(
                    conn,
                    payload.get("forwardId"),
                    actor=payload.get("actor") or "admin",
                    reason="command",
                )
                return result
            result = dispatch(
                conn,
                payload.get("kind"),
                payload.get("request") or {},
                payload.get("actor") or "admin",
            )
            recompute_presence(conn)
            return result
        finally:
            conn.close()

    def handle_dead(self, claim_obj: Claim, reason: str) -> None:
        jobs_conn = connect_jobs(self.jobs_path)
        try:
            mark_command(
                jobs_conn,
                _command_id(claim_obj),
                "failed",
                problem={"code": "internal_error", "detail": reason[:500]},
            )
        finally:
            jobs_conn.close()


def run_seat(settings: Settings, name: str) -> None:
    seat: _Seat
    if name == "ingest":
        seat = IngestSeat(settings)
    elif name == "apply":
        seat = ApplySeat(settings)
    else:
        raise SystemExit(f"unknown seat {name}")
    seat.run()
