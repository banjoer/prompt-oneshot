"""High-level ACP session runner used by orchestrator and workers."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import Any, Callable

from ..acp import AcpClient, PermissionPolicy, ProtocolError
from ..clock import Clock
from .commands import worker_env


@dataclass
class AcpOutcome:
    run_id: str
    role: str
    session_id: str | None = None
    cwd: str | None = None
    text: str = ""
    stop_reason: str | None = None
    cancelled: bool = False
    timed_out: bool = False
    error: str | None = None
    protocol_error: bool = False
    session_reused: bool = False
    updates: list[dict[str, Any]] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    prompt_log: str | None = None
    transcript_log: str | None = None
    stderr_log: str | None = None


def ensure_hooks_dir(repo: Path) -> Path:
    path = Path(repo) / ".factory" / "tmp" / "hooks-empty"
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_acp_session(
    *,
    repo: Path,
    factory_dir: Path,
    db: Any,
    cfg: dict[str, Any],
    acp_argv: list[str],
    clock: Clock,
    role: str,
    ticket: int | None,
    workstream_id: str | None,
    cwd: Path,
    run_id: str,
    prompt_text: str,
    policy: PermissionPolicy,
    on_elicitation: Callable[[dict[str, Any]], tuple[str, Any]] | None = None,
    control_poll: Callable[[], str | None] | None = None,
    allow_resume: bool = True,
    env_extra: dict[str, str] | None = None,
    client: AcpClient | None = None,
) -> AcpOutcome:
    """Run one ACP session (initialize, optional load/new, prompt) and log it."""
    logs_dir = factory_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(logs_dir, 0o700)
    except OSError:
        pass
    prompt_log = logs_dir / f"{run_id}.prompt.log"
    transcript_log = logs_dir / f"{run_id}.transcript.log"
    stderr_log = logs_dir / f"{run_id}.stderr.log"
    db.write_log(f"{run_id}.prompt.log", prompt_text)

    hooks_dir = ensure_hooks_dir(repo)
    env = worker_env(dict(os.environ), hooks_dir)
    if env_extra:
        env.update(env_extra)
    decisions: list[dict[str, Any]] = []

    def on_permission(params: dict[str, Any]) -> dict[str, Any]:
        result, decision = policy.respond(params)
        decisions.append(decision)
        return result

    outcome = AcpOutcome(
        run_id=run_id,
        role=role,
        cwd=str(cwd),
        prompt_log=str(prompt_log),
        transcript_log=str(transcript_log),
        stderr_log=str(stderr_log),
    )
    if client is None:
        client = AcpClient(
            acp_argv,
            cwd,
            env=env,
            stderr_path=stderr_log,
            transcript_path=transcript_log,
            on_permission=on_permission,
            on_elicitation=on_elicitation,
        )
        try:
            client.start()
            client.initialize(kickoff=False)
            sid = None
            stored = None
            if allow_resume:
                with db.read() as conn:
                    row = conn.execute(
                        "SELECT * FROM sessions WHERE role=? AND ticket=? AND workstream_id=?",
                        (role, -1 if ticket is None else ticket, workstream_id or ""),
                    ).fetchone()
                if row is not None and os.path.realpath(row["cwd"]) == os.path.realpath(str(cwd)):
                    stored = row
            if stored is not None and client.agent_capabilities.get("loadSession") is True:
                try:
                    client.session_load(stored["session_id"], cwd)
                    sid = stored["session_id"]
                    outcome.session_reused = True
                except Exception:
                    sid = None
            if sid is None:
                sid = client.session_new(cwd)
            outcome.session_id = sid
            with db.tx() as conn:
                conn.execute(
                    "INSERT INTO sessions(role, ticket, workstream_id, session_id, cwd, agent_info_json, last_used_at) "
                    "VALUES (?,?,?,?,?,?,?) ON CONFLICT(role, ticket, workstream_id) DO UPDATE SET "
                    "session_id=excluded.session_id, cwd=excluded.cwd, agent_info_json=excluded.agent_info_json, "
                    "last_used_at=excluded.last_used_at",
                    (
                        role,
                        -1 if ticket is None else ticket,
                        workstream_id or "",
                        sid,
                        str(cwd),
                        json.dumps(client.agent_info, sort_keys=True),
                        clock.now(),
                    ),
                )
            res = client.prompt(
                sid,
                prompt_text,
                timeout=float(cfg.get("limits", {}).get("worker_timeout_seconds", 900)),
                cancel_grace_seconds=float(cfg.get("limits", {}).get("cancel_grace_seconds", 5)),
                control_poll=control_poll,
            )
            outcome.text = res.text
            outcome.stop_reason = res.stop_reason
            outcome.cancelled = res.cancelled
            outcome.timed_out = res.timed_out
            outcome.error = res.error
            outcome.updates = list(client.updates)
        except ProtocolError as exc:
            outcome.protocol_error = True
            outcome.error = str(exc)
        except Exception as exc:
            outcome.protocol_error = True
            outcome.error = f"{type(exc).__name__}: {exc}"
        finally:
            outcome.decisions = decisions
            try:
                client.close()
            except Exception:
                pass
    return outcome
