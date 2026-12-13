"""Execute write commands inside the atlas-apply seat."""

from __future__ import annotations

import json
import sqlite3

from homelab_atlas.core.time import iso_now
from homelab_atlas.store import repository as repo


class CommandFailure(Exception):
    def __init__(self, code: str, detail: str, status: int = 422):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status = status

    def problem(self) -> dict:
        return {
            "type": f"https://homelab-atlas.local/problems/{self.code}",
            "title": {
                "field_invalid": "Validation failed",
                "not_found": "Not found",
                "conflict": "Conflict",
                "internal_error": "Internal error",
            }.get(self.code, "Command failed"),
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }


def mark_running(jobs: sqlite3.Connection, command_id: str) -> None:
    at = iso_now()
    jobs.execute(
        "UPDATE commands SET status = 'running', updated_at = ? WHERE id = ? AND status = 'queued'",
        (at, command_id),
    )
    jobs.commit()


def mark_applied(jobs: sqlite3.Connection, command_id: str, result: dict | None) -> None:
    at = iso_now()
    jobs.execute(
        "UPDATE commands SET status = 'applied', result_json = ?, problem_json = NULL, "
        "updated_at = ? WHERE id = ?",
        (
            json.dumps(result, separators=(",", ":"), sort_keys=True) if result is not None else None,
            at,
            command_id,
        ),
    )
    jobs.commit()


def mark_failed(
    jobs: sqlite3.Connection, command_id: str, problem: dict, *, status: str = "failed"
) -> None:
    at = iso_now()
    jobs.execute(
        "UPDATE commands SET status = ?, problem_json = ?, updated_at = ? WHERE id = ?",
        (status, json.dumps(problem, separators=(",", ":"), sort_keys=True), at, command_id),
    )
    jobs.commit()


def reload_command(jobs: sqlite3.Connection, command_id: str) -> sqlite3.Row | None:
    return jobs.execute("SELECT * FROM commands WHERE id = ?", (command_id,)).fetchone()


def execute(
    conn: sqlite3.Connection,
    jobs: sqlite3.Connection,
    *,
    command_id: str,
    kind: str,
    request: dict,
    actor: str = "admin",
) -> dict:
    mark_running(jobs, command_id)
    try:
        result = _dispatch(conn, jobs, kind=kind, request=request, actor=actor)
    except CommandFailure as exc:
        mark_failed(jobs, command_id, exc.problem())
        raise
    except LookupError as exc:
        failure = CommandFailure("not_found", str(exc), 404)
        mark_failed(jobs, command_id, failure.problem())
        raise failure
    except repo.Conflict as exc:
        failure = CommandFailure("conflict", str(exc), 409)
        mark_failed(jobs, command_id, failure.problem())
        raise failure
    except ValueError as exc:
        failure = CommandFailure("field_invalid", str(exc), 422)
        mark_failed(jobs, command_id, failure.problem())
        raise failure
    except Exception as exc:  # noqa: BLE001
        failure = CommandFailure("internal_error", str(exc), 500)
        mark_failed(jobs, command_id, failure.problem())
        raise failure
    mark_applied(jobs, command_id, result)
    return result


def _dispatch(
    conn: sqlite3.Connection,
    jobs: sqlite3.Connection,
    *,
    kind: str,
    request: dict,
    actor: str,
) -> dict:
    if kind == "device.update":
        return repo.update_device(
            conn,
            device_id=request["deviceId"],
            name=request.get("name"),
            ignored=request.get("ignored"),
            actor=actor,
        )
    if kind == "device.merge":
        return repo.merge_devices(
            conn,
            target_id=request["targetId"],
            source_id=request["sourceId"],
            actor=actor,
        )
    if kind == "device.split":
        name = (request.get("name") or "").strip()
        if not name:
            raise CommandFailure("field_invalid", "name is required")
        return repo.split_interface(
            conn,
            source_id=request["sourceId"],
            interface_id=request["interfaceId"],
            name=name,
            kind=request.get("kind"),
            actor=actor,
        )
    if kind == "forward.create":
        return repo.create_forward(conn, payload=request, actor=actor)
    if kind == "forward.verify":
        return repo.verify_forward(conn, request["forwardId"], actor=actor)
    if kind == "forward.disable":
        return repo.disable_forward(conn, request["forwardId"], actor=actor)
    if kind == "forward.delete":
        return repo.delete_forward(conn, request["forwardId"], actor=actor)
    if kind == "lab.listener":
        action = request.get("action")
        if action == "attach":
            return repo.attach_listener(conn, request, actor=actor)
        if action == "detach":
            return repo.detach_listener(conn, request, actor=actor)
        raise CommandFailure("field_invalid", "action must be attach or detach")
    if kind == "lab.clock":
        if request.get("reset"):
            return repo.advance_clock(conn, reset=True)
        try:
            seconds = int(request.get("advanceSeconds", 0))
        except (TypeError, ValueError):
            raise CommandFailure("field_invalid", "advanceSeconds must be an integer")
        if seconds < 0 or seconds > 7 * 24 * 3600:
            raise CommandFailure("field_invalid", "advanceSeconds must be between 0 and 604800")
        return repo.advance_clock(conn, advance_seconds=seconds)
    raise CommandFailure("field_invalid", f"unknown command kind {kind}")
