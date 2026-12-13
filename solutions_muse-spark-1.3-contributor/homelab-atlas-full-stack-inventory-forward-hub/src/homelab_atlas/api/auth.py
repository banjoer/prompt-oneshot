"""Session authentication: scrypt password check, signed HttpOnly cookie, CSRF."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass

from fastapi import APIRouter, Depends, Request, Response

from ..settings import Settings
from .problems import Problem, unauthenticated
from .schemas import LoginRequest

COOKIE_NAME = "atlas_session"
SESSION_TTL_S = 12 * 60 * 60
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
MAX_FAILURES = 5
FAILURE_WINDOW_S = 60


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


@dataclass(frozen=True)
class Session:
    user: str
    sid: str
    csrf: str
    expires_at: int


class Auth:
    def __init__(self, settings: Settings):
        if not settings.admin_password or not settings.session_secret:
            raise RuntimeError("HUB_ADMIN_PASSWORD and HUB_SESSION_SECRET are required")
        self.settings = settings
        self.user = "admin"
        self.secret = settings.session_secret.encode("utf-8")
        self.salt = os.urandom(16)
        self.password_hash = self._derive(settings.admin_password)
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _derive(self, password: str) -> bytes:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=self.salt,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=32,
        )

    def verify_password(self, password: str) -> bool:
        candidate = self._derive(password)
        return hmac.compare_digest(candidate, self.password_hash)

    def rate_limited(self, client: str) -> bool:
        now = time.monotonic()
        with self._lock:
            attempts = [t for t in self._failures.get(client, []) if now - t < FAILURE_WINDOW_S]
            self._failures[client] = attempts
            return len(attempts) >= MAX_FAILURES

    def record_failure(self, client: str) -> None:
        now = time.monotonic()
        with self._lock:
            attempts = [t for t in self._failures.get(client, []) if now - t < FAILURE_WINDOW_S]
            attempts.append(now)
            self._failures[client] = attempts

    def clear_failures(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)

    def _sign(self, payload: bytes) -> str:
        return hmac.new(self.secret, payload, hashlib.sha256).hexdigest()

    def issue(self, response: Response) -> Session:
        now = int(time.time())
        session = Session(
            user=self.user,
            sid=secrets.token_urlsafe(18),
            csrf=secrets.token_urlsafe(24),
            expires_at=now + SESSION_TTL_S,
        )
        payload = json.dumps(
            {"u": session.user, "sid": session.sid, "csrf": session.csrf, "exp": session.expires_at},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        token = f"{_b64(payload)}.{self._sign(payload)}"
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=SESSION_TTL_S,
            httponly=True,
            samesite="strict",
            path="/",
            secure=False,
        )
        response.headers["Cache-Control"] = "no-store"
        return session

    def read(self, request: Request) -> Session | None:
        raw = request.cookies.get(COOKIE_NAME)
        if not raw or "." not in raw:
            return None
        encoded, signature = raw.rsplit(".", 1)
        try:
            payload = _unb64(encoded)
        except Exception:
            return None
        expected = self._sign(payload)
        if not hmac.compare_digest(expected, signature):
            return None
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return None
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        if data.get("u") != self.user:
            return None
        return Session(
            user=str(data["u"]),
            sid=str(data.get("sid", "")),
            csrf=str(data.get("csrf", "")),
            expires_at=int(data["exp"]),
        )

    def clear(self, response: Response) -> None:
        response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")


def install_state(app, settings: Settings) -> Auth:
    auth = Auth(settings)
    app.state.auth = auth
    return auth


def require_session(request: Request) -> Session:
    auth: Auth | None = getattr(request.app.state, "auth", None)
    if auth is None:
        raise unauthenticated("Authentication is not configured.")
    session = auth.read(request)
    if session is None:
        raise unauthenticated(instance=str(request.url.path))
    return session


def require_csrf(request: Request, session: Session = Depends(require_session)) -> Session:
    supplied = request.headers.get("X-CSRF-Token")
    if not supplied or not hmac.compare_digest(supplied, session.csrf):
        raise Problem(
            403,
            "forbidden",
            "A valid X-CSRF-Token header is required for this mutation.",
            instance=str(request.url.path),
        )
    return session


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginRequest, request: Request) -> Response:
    from fastapi.responses import JSONResponse

    auth: Auth = request.app.state.auth
    client = client_key(request)
    if auth.rate_limited(client):
        raise Problem(
            429,
            "rate_limited",
            "At most five failed logins are allowed per minute. Try again shortly.",
            instance=str(request.url.path),
        )
    if not auth.verify_password(body.password):
        auth.record_failure(client)
        raise unauthenticated("Incorrect password.", instance=str(request.url.path))
    auth.clear_failures(client)
    seed = Response()
    session = auth.issue(seed)
    response = JSONResponse(
        {"user": session.user, "csrfToken": session.csrf},
        headers={"Cache-Control": "no-store"},
    )
    response.headers["set-cookie"] = seed.headers["set-cookie"]
    return response


@router.post("/logout", status_code=204)
def logout(request: Request, session_obj: Session = Depends(require_csrf)) -> Response:
    auth: Auth = request.app.state.auth
    response = Response(status_code=204)
    auth.clear(response)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/me")
def me(request: Request, session_obj: Session = Depends(require_session)) -> Response:
    from fastapi.responses import JSONResponse

    return JSONResponse(
        {
            "authenticated": True,
            "user": session_obj.user,
            "csrfToken": session_obj.csrf,
        },
        headers={"Cache-Control": "no-store"},
    )

