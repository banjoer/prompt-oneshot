"""ACP JSON-RPC 2.0 stdio client (newline-delimited subset) and permission policy."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from typing import Any, Callable

from . import VERSION
from .forms import has_secret_property


class ProtocolError(RuntimeError):
    pass


class AcpRequestError(RuntimeError):
    def __init__(self, code: Any, message: str, data: Any = None):
        super().__init__(f"ACP error {code}: {message}")
        self.code = code
        self.message = message
        self.data = data


@dataclass
class PromptResult:
    stop_reason: str | None
    text: str
    cancelled: bool = False
    timed_out: bool = False
    error: str | None = None


@dataclass
class _Pending:
    event: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: Any = None
    message: dict[str, Any] | None = None


class PermissionPolicy:
    """Role- and path-aware tool permission policy (Requirement 18)."""

    READ_KINDS = {"read", "search", "list"}
    EDIT_KINDS = {"edit", "write", "delete", "move"}
    GIT_SUBCOMMANDS = {"status", "diff", "log", "show", "add", "commit", "rev-parse", "ls-files"}
    FORBIDDEN_FLAGS = {
        "-c",
        "-C",
        "--git-dir",
        "--exec-path",
        "--work-tree",
        "--no-index",
        "--output",
    }
    WORKER_ROLES = {
        "ticket-breakdown",
        "workstream-plan",
        "implementation",
        "validation",
        "code-review",
    }

    def __init__(self, role: str, root: Path, log: Callable[[dict[str, Any]], None] | None = None):
        self.role = role
        self.root = os.path.realpath(str(root))
        self.log = log
        self.decisions: list[dict[str, Any]] = []

    def _inside(self, p: str, base: str | None = None) -> bool:
        try:
            if not isinstance(p, str) or not p:
                return False
            candidate = p if os.path.isabs(p) else os.path.join(base or self.root, p)
            resolved = os.path.realpath(candidate)
            return os.path.commonpath([self.root, resolved]) == self.root
        except (ValueError, OSError):
            return False

    def _locations(self, tool_call: dict[str, Any]) -> list[str] | None:
        locs = tool_call.get("locations")
        if locs is None:
            return None
        if not isinstance(locs, list):
            return None
        paths: list[str] = []
        for loc in locs:
            if not isinstance(loc, dict):
                return None
            p = loc.get("path")
            if not isinstance(p, str) or not p:
                return None
            paths.append(p)
        return paths

    def _raw_paths(self, raw: Any) -> tuple[bool, list[str]]:
        if raw is None:
            return True, []
        if not isinstance(raw, dict):
            return False, []
        paths: list[str] = []
        for key in ("path", "source", "destination", "from", "to", "target"):
            if key in raw:
                val = raw[key]
                if not isinstance(val, str) or not val:
                    return False, []
                paths.append(val)
        return True, paths

    def _check_execute(self, raw: Any) -> tuple[bool, str]:
        if not isinstance(raw, dict):
            return False, "rawInput missing"
        if raw.get("shell"):
            return False, "shell execution denied"
        argv = raw.get("argv")
        cwd = raw.get("cwd")
        if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a != "" for a in argv):
            return False, "rawInput.argv must be an argv array"
        if not isinstance(cwd, str) or not cwd:
            return False, "rawInput.cwd missing"
        if not self._inside(cwd):
            return False, "cwd outside worktree"
        if argv[0] != "git":
            return False, "only git execute is allowed"
        if len(argv) < 2 or argv[1] not in self.GIT_SUBCOMMANDS:
            return False, "git subcommand denied"
        for arg in argv[2:]:
            if arg in self.FORBIDDEN_FLAGS:
                return False, f"forbidden git flag {arg}"
            if any(arg.startswith(flag + "=") for flag in self.FORBIDDEN_FLAGS):
                return False, f"forbidden git flag {arg}"
            if os.path.isabs(arg) or arg.startswith("/") or "=/" in arg:
                return False, "absolute path operand denied"
            operand = arg.split("=", 1)[-1]
            if ".." in operand.split("/"):
                return False, ".. operand denied"
            if arg.startswith("-"):
                # allow ordinary short/long options such as -m, --oneline, -A
                continue
        return True, "allowed git execute"

    def decide(self, tool_call: dict[str, Any]) -> tuple[bool, str]:
        if not isinstance(tool_call, dict):
            return False, "missing toolCall"
        kind = tool_call.get("kind")
        if self.role in ("orchestrator", "kickoff"):
            return False, "tools denied for this role"
        if self.role not in self.WORKER_ROLES:
            return False, "unknown role"
        if kind == "think":
            return True, "think allowed"
        if kind in self.READ_KINDS:
            locs = self._locations(tool_call)
            if not locs:
                return False, "locations required for filesystem tool"
            if not all(self._inside(p) for p in locs):
                return False, "path outside assigned worktree"
            return True, "read allowed inside worktree"
        if kind in self.EDIT_KINDS:
            if self.role != "implementation":
                return False, "edit tools allowed only for implementation"
            locs = self._locations(tool_call)
            if not locs:
                return False, "locations required for filesystem edit"
            ok_raw, raw_paths = self._raw_paths(tool_call.get("rawInput"))
            if not ok_raw:
                return False, "invalid path fields"
            if not all(self._inside(p) for p in locs):
                return False, "edit path outside worktree"
            if not all(self._inside(p) for p in raw_paths):
                return False, "raw edit path outside worktree"
            return True, "edit allowed inside worktree"
        if kind == "execute":
            if self.role != "implementation":
                return False, "execute allowed only for implementation"
            return self._check_execute(tool_call.get("rawInput"))
        return False, f"unknown or denied tool kind {kind!r}"

    def respond(self, params: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        tool_call = params.get("toolCall") if isinstance(params, dict) else None
        allowed, reason = self.decide(tool_call)
        options = params.get("options") if isinstance(params, dict) else None
        preferred = ["allow_once", "allow_always"] if allowed else ["reject_once", "reject_always"]
        chosen = None
        if isinstance(options, list):
            for want in preferred:
                for opt in options:
                    if isinstance(opt, dict) and opt.get("kind") == want and isinstance(opt.get("optionId"), str):
                        chosen = opt["optionId"]
                        break
                if chosen is not None:
                    break
        if chosen is None:
            result: dict[str, Any] = {"outcome": {"outcome": "cancelled"}}
        else:
            result = {"outcome": {"outcome": "selected", "optionId": chosen}}
        decision = {
            "role": self.role,
            "toolCallId": tool_call.get("toolCallId") if isinstance(tool_call, dict) else None,
            "kind": tool_call.get("kind") if isinstance(tool_call, dict) else None,
            "title": tool_call.get("title") if isinstance(tool_call, dict) else None,
            "allowed": allowed,
            "reason": reason,
            "outcome": result["outcome"].get("outcome"),
            "optionId": chosen,
        }
        self.decisions.append(decision)
        if self.log:
            self.log(decision)
        return result, decision


class AcpClient:
    """Spawns one ACP agent process and speaks newline-delimited JSON-RPC."""

    def __init__(
        self,
        argv: list[str],
        cwd: Path,
        *,
        env: dict[str, str] | None = None,
        stderr_path: Path | None = None,
        transcript_path: Path | None = None,
        on_permission: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        on_elicitation: Callable[[dict[str, Any]], tuple[str, Any]] | None = None,
    ):
        self.argv = list(argv)
        self.cwd = Path(cwd)
        self.env = env or dict(os.environ)
        self.stderr_path = Path(stderr_path) if stderr_path else None
        self.transcript_path = Path(transcript_path) if transcript_path else None
        self.on_permission = on_permission
        self.on_elicitation = on_elicitation
        self.proc: subprocess.Popen | None = None
        self._write_lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: dict[int, _Pending] = {}
        self._next_id = 1
        self._fatal: str | None = None
        self._closed = False
        self._chunks: dict[str, list[str]] = {}
        self.updates: list[dict[str, Any]] = []
        self.messages_log: list[dict[str, Any]] = []
        self.agent_capabilities: dict[str, Any] = {}
        self.agent_info: dict[str, Any] = {}
        self._stderr_fh = None
        self._reader: threading.Thread | None = None
        self._session_id: str | None = None

    # -- process lifecycle ------------------------------------------
    def start(self) -> None:
        if self.stderr_path:
            self.stderr_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(self.stderr_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            self._stderr_fh = os.fdopen(fd, "wb")
        if self.transcript_path:
            self.transcript_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(self.transcript_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.close(fd)
        try:
            self.proc = subprocess.Popen(
                self.argv,
                cwd=str(self.cwd),
                env=self.env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._stderr_fh if self._stderr_fh else subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                shell=False,
            )
        except OSError as exc:
            raise ProtocolError(f"failed to spawn ACP agent: {exc}") from exc
        self._reader = threading.Thread(target=self._reader_loop, daemon=True)
        self._reader.start()

    def _transcript(self, direction: str, obj: dict[str, Any]) -> None:
        if not self.transcript_path:
            return
        safe = obj
        try:
            if (
                obj.get("method") == "elicitation/create"
                and isinstance(obj.get("params"), dict)
                and has_secret_property(obj["params"].get("requestedSchema"))
            ):
                safe = {"jsonrpc": "2.0", "method": "elicitation/create", "params": {"redacted": True}}
            data = json.dumps({"dir": direction, "frame": safe}, sort_keys=True)
        except (TypeError, ValueError):
            data = json.dumps({"dir": direction, "frame": "<unserializable>"})
        with self._log_lock:
            fd = os.open(str(self.transcript_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, (data + "\n").encode("utf-8"))
            finally:
                os.close(fd)
        self.messages_log.append({"dir": direction, "frame": safe})

    def _send(self, obj: dict[str, Any]) -> None:
        if self.proc is None or self.proc.stdin is None:
            raise ProtocolError("ACP process is not running")
        if self._fatal:
            raise ProtocolError(self._fatal)
        line = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
        self._transcript("send", obj)
        try:
            with self._write_lock:
                self.proc.stdin.write(line + "\n")
                self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as exc:
            self._set_fatal(f"cannot write to ACP agent: {exc}")
            raise ProtocolError(self._fatal or str(exc)) from exc

    def _set_fatal(self, reason: str) -> None:
        if self._fatal is None:
            self._fatal = reason
        with self._pending_lock:
            pending = list(self._pending.values())
        for p in pending:
            if p.error is None and p.result is None:
                p.error = ProtocolError(self._fatal)
            p.event.set()
        self._kill_child()

    def _kill_child(self) -> None:
        proc = self.proc
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=1.0)
                    except subprocess.TimeoutExpired:
                        pass
        except Exception:
            pass

    def _reader_loop(self) -> None:
        proc = self.proc
        assert proc is not None and proc.stdout is not None
        try:
            while True:
                line = proc.stdout.readline()
                if line == "":
                    break
                if not line.strip():
                    self._set_fatal("non-JSON stdout line: blank line")
                    return
                try:
                    msg = json.loads(line)
                except ValueError:
                    self._set_fatal(f"non-JSON stdout line: {line[:120]!r}")
                    return
                if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
                    self._set_fatal("malformed JSON-RPC frame")
                    return
                self._transcript("recv", msg)
                if "method" in msg:
                    if "id" in msg:
                        t = threading.Thread(
                            target=self._handle_server_request, args=(msg,), daemon=True
                        )
                        t.start()
                    else:
                        self._handle_notification(msg)
                    continue
                if "id" in msg:
                    if not ("result" in msg) ^ ("error" in msg):
                        self._set_fatal("malformed JSON-RPC response")
                        return
                    with self._pending_lock:
                        pending = self._pending.pop(msg.get("id"), None)
                    if pending is None:
                        self._set_fatal(f"response to unknown id {msg.get('id')!r}")
                        return
                    pending.message = msg
                    if "error" in msg:
                        pending.error = msg["error"]
                    else:
                        pending.result = msg.get("result")
                    pending.event.set()
                    continue
                self._set_fatal("JSON-RPC object with neither method nor id")
                return
        except (OSError, ValueError) as exc:
            self._set_fatal(f"ACP stdout read error: {exc}")
            return
        # EOF
        self._closed = True
        with self._pending_lock:
            has_pending = bool(self._pending)
        if has_pending and not self._fatal:
            self._set_fatal("agent closed stdout before response")

    def _handle_notification(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        params = msg.get("params")
        if method == "session/update" and isinstance(params, dict):
            update = params.get("update")
            if not isinstance(update, dict):
                return
            sid = params.get("sessionId")
            kind = update.get("sessionUpdate")
            if kind not in ("agent_message_chunk", "agent_thought_chunk", "tool_call", "tool_call_update", "plan"):
                return
            self.updates.append(update)
            if kind == "agent_message_chunk":
                content = update.get("content")
                if isinstance(content, dict) and content.get("type") == "text" and isinstance(content.get("text"), str):
                    if isinstance(sid, str):
                        self._chunks.setdefault(sid, []).append(content["text"])

    def _handle_server_request(self, msg: dict[str, Any]) -> None:
        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params")
        try:
            if method == "session/request_permission":
                if self.on_permission is not None:
                    result = self.on_permission(params if isinstance(params, dict) else {})
                else:
                    result = {"outcome": {"outcome": "cancelled"}}
                self._send({"jsonrpc": "2.0", "id": req_id, "result": result})
                return
            if method == "elicitation/create":
                if self.on_elicitation is None:
                    self._send_error(req_id, -32601, "elicitation not supported in this session")
                    return
                kind, payload = self.on_elicitation(params if isinstance(params, dict) else {})
                if kind == "result":
                    self._send({"jsonrpc": "2.0", "id": req_id, "result": payload})
                else:
                    code, message = payload
                    self._send_error(req_id, code, message)
                return
            self._send_error(req_id, -32601, f"method not found: {method}")
        except Exception as exc:  # never let a handler crash the reader
            try:
                self._send_error(req_id, -32603, f"internal error: {exc}")
            except Exception:
                pass

    def _send_error(self, req_id: Any, code: int, message: str) -> None:
        try:
            self._send({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}})
        except ProtocolError:
            pass

    # -- requests ----------------------------------------------------
    def request_async(self, method: str, params: dict[str, Any]) -> tuple[int, _Pending]:
        with self._pending_lock:
            req_id = self._next_id
            self._next_id += 1
            pending = _Pending()
            self._pending[req_id] = pending
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        return req_id, pending

    def request(self, method: str, params: dict[str, Any], timeout: float | None = 60.0) -> Any:
        _, pending = self.request_async(method, params)
        if not pending.event.wait(timeout):
            with self._pending_lock:
                self._pending.pop(_, None)
            self._kill_child()
            raise ProtocolError(f"timeout waiting for {method} response")
        if isinstance(pending.error, ProtocolError):
            raise pending.error
        if isinstance(pending.error, dict):
            raise AcpRequestError(
                pending.error.get("code"), str(pending.error.get("message", "")), pending.error.get("data")
            )
        if self._fatal:
            raise ProtocolError(self._fatal)
        return pending.result

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    # -- ACP methods -------------------------------------------------
    def initialize(self, kickoff: bool = False) -> dict[str, Any]:
        caps: dict[str, Any] = {
            "fs": {"readTextFile": False, "writeTextFile": False},
            "terminal": False,
        }
        if kickoff:
            caps["elicitation"] = {"form": {}}
        result = self.request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": caps,
                "clientInfo": {"name": "switchyard", "version": VERSION},
            },
            timeout=60,
        )
        if not isinstance(result, dict):
            raise ProtocolError("initialize result must be an object")
        if result.get("protocolVersion") != 1:
            raise ProtocolError(f"unsupported protocolVersion {result.get('protocolVersion')!r}")
        ac = result.get("agentCapabilities")
        if not isinstance(ac, dict):
            raise ProtocolError("initialize result missing agentCapabilities")
        self.agent_capabilities = ac
        if isinstance(result.get("agentInfo"), dict):
            self.agent_info = result["agentInfo"]
        return result

    def session_new(self, cwd: Path | str) -> str:
        result = self.request(
            "session/new",
            {"cwd": str(Path(cwd).resolve()), "mcpServers": []},
            timeout=60,
        )
        if not isinstance(result, dict) or not isinstance(result.get("sessionId"), str) or not result["sessionId"]:
            raise ProtocolError("session/new result missing sessionId")
        self._session_id = result["sessionId"]
        return self._session_id

    def session_load(self, session_id: str, cwd: Path | str) -> Any:
        result = self.request(
            "session/load",
            {"sessionId": session_id, "cwd": str(Path(cwd).resolve()), "mcpServers": []},
            timeout=60,
        )
        self._session_id = session_id
        return result

    def prompt(
        self,
        session_id: str,
        text: str,
        *,
        timeout: float = 900.0,
        cancel_grace_seconds: float = 5.0,
        control_poll: Callable[[], str | None] | None = None,
        poll_interval: float = 0.2,
    ) -> PromptResult:
        self._chunks[session_id] = []
        try:
            _, pending = self.request_async(
                "session/prompt",
                {"sessionId": session_id, "prompt": [{"type": "text", "text": text}]},
            )
        except ProtocolError as exc:
            raise exc
        deadline = time.monotonic() + float(timeout)
        cancelled_action: str | None = None
        while True:
            if self._fatal:
                raise ProtocolError(self._fatal)
            if pending.event.wait(timeout=min(poll_interval, max(0.0, deadline - time.monotonic()))):
                break
            now = time.monotonic()
            if now >= deadline:
                cancelled_action = "timeout"
            elif control_poll is not None:
                action = control_poll()
                if action in ("cancel", "pause"):
                    cancelled_action = action
            if cancelled_action:
                try:
                    self.notify("session/cancel", {"sessionId": session_id})
                except ProtocolError:
                    pass
                grace = max(0.0, float(cancel_grace_seconds))
                if not pending.event.wait(timeout=grace):
                    self._kill_child()
                # Do not apply any result from a cancelled session.
                with self._pending_lock:
                    self._pending.pop(_, None)
                text_out = "".join(self._chunks.get(session_id, []))
                return PromptResult(
                    stop_reason="cancelled" if cancelled_action != "timeout" else "timeout",
                    text=text_out,
                    cancelled=cancelled_action in ("cancel", "pause"),
                    timed_out=cancelled_action == "timeout",
                    error=cancelled_action,
                )
        result_text = "".join(self._chunks.get(session_id, []))
        if isinstance(pending.error, ProtocolError):
            raise pending.error
        if isinstance(pending.error, dict):
            return PromptResult(
                stop_reason=None,
                text=result_text,
                error=f"JSON-RPC error {pending.error.get('code')}: {pending.error.get('message')}",
            )
        if self._fatal:
            raise ProtocolError(self._fatal)
        result = pending.result
        if not isinstance(result, dict):
            raise ProtocolError("session/prompt result must be an object")
        stop = result.get("stopReason")
        if not isinstance(stop, str):
            raise ProtocolError("session/prompt result missing stopReason")
        return PromptResult(stop_reason=stop, text=result_text)

    def close(self) -> None:
        proc = self.proc
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.wait(timeout=0.5)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.0)
                except Exception:
                    try:
                        proc.kill()
                        proc.wait(timeout=1.0)
                    except Exception:
                        pass
        if self._reader is not None:
            self._reader.join(timeout=1.0)
        if proc is not None:
            for stream in (proc.stdout, proc.stdin):
                try:
                    if stream is not None:
                        stream.close()
                except Exception:
                    pass
        if self._stderr_fh is not None:
            try:
                self._stderr_fh.close()
            except Exception:
                pass
            self._stderr_fh = None
