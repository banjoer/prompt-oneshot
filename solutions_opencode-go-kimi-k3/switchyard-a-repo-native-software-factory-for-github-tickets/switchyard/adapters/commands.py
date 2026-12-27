"""External command runners and adapter argv resolution (always shell=False)."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Any


class CommandError(RuntimeError):
    pass


@dataclass
class ProcResult:
    argv: list[str]
    returncode: int | None
    stdout: bytes
    stderr: bytes
    timed_out: bool = False
    duration_ms: int | None = None

    @property
    def stdout_text(self) -> str:
        return self.stdout.decode("utf-8", errors="replace")

    @property
    def stderr_text(self) -> str:
        return self.stderr.decode("utf-8", errors="replace")

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


def resolve_adapter_argv(default_argv: list[str], env_name: str, repo: Path, env: dict | None = None) -> list[str]:
    env = os.environ if env is None else env
    raw = env.get(env_name)
    if raw:
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise CommandError(f"{env_name} must be a JSON argv array: {exc}") from exc
        if not isinstance(parsed, list) or not parsed or not all(isinstance(x, str) and x for x in parsed):
            raise CommandError(f"{env_name} must be a non-empty JSON array of strings")
        argv = list(parsed)
    else:
        argv = list(default_argv)
    resolved: list[str] = []
    for i, token in enumerate(argv):
        if i == 0 and ("/" in token) and not os.path.isabs(token):
            resolved.append(str((Path(repo) / token).resolve()))
        elif i > 0 and not os.path.isabs(token) and ("/" in token) and (Path(repo) / token).exists():
            resolved.append(str((Path(repo) / token).resolve()))
        else:
            resolved.append(token)
    return resolved


def run_process(
    argv: list[str],
    cwd: Path | str,
    *,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    input_bytes: bytes | None = None,
    input_text: str | None = None,
) -> ProcResult:
    if input_bytes is None and input_text is not None:
        input_bytes = input_text.encode("utf-8")
    try:
        cp = subprocess.run(
            list(argv),
            cwd=str(cwd),
            env=env,
            input=input_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            shell=False,
        )
        return ProcResult(list(argv), cp.returncode, cp.stdout or b"", cp.stderr or b"", False)
    except subprocess.TimeoutExpired as exc:
        return ProcResult(
            list(argv),
            None,
            exc.stdout or b"",
            exc.stderr or b"",
            True,
        )
    except FileNotFoundError as exc:
        return ProcResult(list(argv), 127, b"", str(exc).encode("utf-8"), False)


def strip_secrets_env(base: dict | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    for key in list(env):
        if key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
            env.pop(key, None)
    return env


def validation_env(base: dict | None = None) -> dict[str, str]:
    env = strip_secrets_env(base)
    for key in list(env):
        if key.startswith("SWITCHYARD_"):
            env.pop(key, None)
    env["CI"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def worker_env(base: dict | None = None, hooks_dir: Path | None = None) -> dict[str, str]:
    """Environment for ACP worker processes.

    Strips GitHub tokens and points git core.hooksPath at an empty hooks dir so
    an allowed ``git commit`` cannot execute repository hooks.
    """
    env = strip_secrets_env(base)
    if hooks_dir is not None:
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "core.hooksPath"
        env["GIT_CONFIG_VALUE_0"] = str(hooks_dir)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def truncate_bytes(data: bytes, limit: int = 65536) -> tuple[bytes, bool, str]:
    digest = hashlib.sha256(data).hexdigest()
    if len(data) <= limit:
        return data, False, digest
    return data[:limit], True, digest


def ensure_no_secrets(obj: Any, secrets: list[str]) -> Any:
    """Best-effort recursive check used by tests/report (no runtime token storage)."""
    if not secrets:
        return obj
    if isinstance(obj, str):
        out = obj
        for s in secrets:
            if s:
                out = out.replace(s, "[redacted]")
        return out
    if isinstance(obj, list):
        return [ensure_no_secrets(x, secrets) for x in obj]
    if isinstance(obj, dict):
        return {k: ensure_no_secrets(v, secrets) for k, v in obj.items()}
    return obj
