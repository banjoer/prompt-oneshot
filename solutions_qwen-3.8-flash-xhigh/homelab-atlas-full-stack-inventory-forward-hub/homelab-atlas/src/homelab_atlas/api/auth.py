"""Session, CSRF and password handling for the single admin user."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

from fastapi import Request

from homelab_atlas.api.problems import Problem

COOKIE_NAME = "atlas_session"
SESSION_SECONDS = 12 * 60 * 60
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
MAX_FAILED_LOGINS = 5
LOGIN_WINDOW_S = 60


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


@dataclass
class Session:
    user: str
    csrf: str
    expires_at: int


class AuthManager:
    def __init__(self, password: str, secret: str):
        self.secret = secret.encode("utf-8")
        self.salt = secrets.token_bytes(16)
        self.password_hash = hashlib.scrypt(
            password.encode("utf-8"),
            salt=self.salt,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=32,
        )
        self._failures: dict[str, list[float]] = {}

    def verify_password(self, password: str) -> bool:
        candidate = hashlib.scrypt(
            password.encode("utf-8"),
            salt=self.salt,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=32,
        )
        return hmac.compare_digest(candidate, self.password_hash)

    def rate_limited(self, client: str) -> bool:
        now = time.monotonic()
        attempts = [t for t in self._failures.get(client, []) if now - t < LOGIN_WINDOW_S]
        self._failures[client] = attempts
        return len(attempts) >= MAX_FAILED_LOGINS

    def record_failure(self, client: str) -> None:
        now = time.monotonic()
        attempts = [t for t in self._failures.get(client, []) if now - t < LOGIN_WINDOW_S]
        attempts.append(now)
        self._failures[client] = attempts

    def record_success(self, client: str) -> None:
        self._failures.pop(client, None)

    def issue(self, user: str) -> tuple[str, Session]:
        session = Session(
            user=user,
            csrf=secrets.token_urlsafe(24),
            expires_at=int(time.time()) + SESSION_SECONDS,
        )
        payload = _b64(
            json.dumps(
                {"u": session.user, "c": session.csrf, "e": session.expires_at},
                separators=(",", ":"),
            ).encode("utf-8")
        )
        signature = _b64(hmac.new(self.secret, payload.encode("ascii"), hashlib.sha256).digest())
        return f"{payload}.{signature}", session

    def parse(self, token: str | None) -> Session | None:
        if not token or "." not in token:
            return None
        payload, signature = token.rsplit(".", 1)
        expected = _b64(hmac.new(self.secret, payload.encode("ascii", "ignore"), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return None
        try:
            data = json.loads(_unb64(payload))
            session = Session(user=str(data["u"]), csrf=str(data["c"]), expires_at=int(data["e"]))
        except (ValueError, KeyError, TypeError):
            return None
        if session.expires_at <= int(time.time()):
            return None
        return session

    def session_from_request(self, request: Request) -> Session | None:
        return self.parse(request.cookies.get(COOKIE_NAME))

    def require_session(self, request: Request) -> Session:
        session = self.session_from_request(request)
        if session is None:
            raise Problem("unauthenticated", "A valid session cookie is required.")
        return session

    def require_csrf(self, request: Request, session: Session) -> None:
        header = request.headers.get("X-CSRF-Token")
        if not header or not hmac.compare_digest(header, session.csrf):
            raise Problem("forbidden", "A valid X-CSRF-Token header is required for this mutation.")


def client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# --- routes ---------------------------------------------------------------

from fastapi import APIRouter, Response  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from homelab_atlas.api.schemas import LoginRequest  # noqa: E402

router = APIRouter()


@router.post("/auth/login")
def login(body: LoginRequest, request: Request):
    manager: AuthManager = request.app.state.auth
    client = client_id(request)
    if manager.rate_limited(client):
        raise Problem("rate_limited", "Too many failed logins; wait a minute and try again.")
    if not manager.verify_password(body.password):
        manager.record_failure(client)
        raise Problem("unauthenticated", "That password is not correct.")
    manager.record_success(client)
    token, sess = manager.issue("admin")
    response = JSONResponse({"user": sess.user, "csrfToken": sess.csrf})
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        path="/",
        secure=False,
    )
    return response


@router.post("/auth/logout")
def logout(request: Request):
    manager: AuthManager = request.app.state.auth
    sess = manager.require_session(request)
    manager.require_csrf(request, sess)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


@router.get("/auth/me")
def me(request: Request):
    manager: AuthManager = request.app.state.auth
    sess = manager.require_session(request)
    return {"authenticated": True, "user": sess.user, "csrfToken": sess.csrf}
