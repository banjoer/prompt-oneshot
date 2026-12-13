"""Single-admin authentication: scrypt password, signed cookie, CSRF."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from homelab_atlas.api.deps import ApiContext, COOKIE_NAME, get_context
from homelab_atlas.api.problems import Problem
from homelab_atlas.api.schemas import LoginRequest
from homelab_atlas.log import warn

SESSION_TTL_SECONDS = 12 * 60 * 60
MAX_FAILED_LOGINS = 5
FAILED_WINDOW_SECONDS = 60


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


@dataclass(slots=True)
class Session:
    user: str
    csrf: str
    issued_at: int
    expires_at: int


class AuthManager:
    def __init__(self, password: str, secret: str, user: str = "admin"):
        self.user = user
        self._secret = secret.encode("utf-8")
        self._salt = secrets.token_bytes(16)
        self._password_hash = hashlib.scrypt(
            password.encode("utf-8"), salt=self._salt, n=2**14, r=8, p=1, dklen=32
        )
        self._failures: dict[str, list[float]] = {}

    # -- password ---------------------------------------------------------
    def verify_password(self, password: str) -> bool:
        candidate = hashlib.scrypt(
            password.encode("utf-8"), salt=self._salt, n=2**14, r=8, p=1, dklen=32
        )
        return hmac.compare_digest(self._password_hash, candidate)

    def login_allowed(self, client: str) -> bool:
        now = time.time()
        attempts = [t for t in self._failures.get(client, []) if now - t < FAILED_WINDOW_SECONDS]
        self._failures[client] = attempts
        return len(attempts) < MAX_FAILED_LOGINS

    def record_failure(self, client: str) -> None:
        self._failures.setdefault(client, []).append(time.time())

    def clear_failures(self, client: str) -> None:
        self._failures.pop(client, None)

    # -- sessions ---------------------------------------------------------
    def create_session(self) -> tuple[str, Session]:
        now = int(time.time())
        session = Session(
            user=self.user,
            csrf=secrets.token_urlsafe(32),
            issued_at=now,
            expires_at=now + SESSION_TTL_SECONDS,
        )
        payload = {
            "sub": session.user,
            "csrf": session.csrf,
            "iat": session.issued_at,
            "exp": session.expires_at,
        }
        body = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        signature = _b64e(hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest())
        return f"{body}.{signature}", session

    def verify_session(self, token: str | None) -> Session | None:
        if not token or "." not in token:
            return None
        body, signature = token.rsplit(".", 1)
        expected = _b64e(hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, signature):
            return None
        try:
            payload = json.loads(_b64d(body))
            session = Session(
                user=str(payload["sub"]),
                csrf=str(payload["csrf"]),
                issued_at=int(payload["iat"]),
                expires_at=int(payload["exp"]),
            )
        except (ValueError, KeyError, TypeError):
            return None
        if session.expires_at <= int(time.time()) or session.user != self.user:
            return None
        return session


# ---------------------------------------------------------------------------
# dependencies
# ---------------------------------------------------------------------------
def current_session(request: Request) -> Session:
    ctx: ApiContext = request.app.state.ctx
    session = ctx.auth.verify_session(request.cookies.get(COOKIE_NAME))
    if session is None:
        raise Problem(401, "unauthenticated", "Sign in to continue")
    return session


def csrf_session(request: Request, session: Session = Depends(current_session)) -> Session:
    header = request.headers.get("X-CSRF-Token")
    if not header or not hmac.compare_digest(header, session.csrf):
        raise Problem(403, "forbidden", "Missing or invalid X-CSRF-Token")
    return session


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="strict",
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")


router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginRequest, request: Request) -> JSONResponse:
    ctx: ApiContext = request.app.state.ctx
    auth: AuthManager = ctx.auth
    client = request.client.host if request.client else "loopback"
    if not auth.login_allowed(client):
        raise Problem(
            429,
            "rate_limited",
            "Too many failed sign-in attempts; try again in a minute",
            headers={"Retry-After": str(FAILED_WINDOW_SECONDS)},
        )
    password_ok = auth.verify_password(body.password)
    valid = body.username == auth.user and password_ok
    if not valid:
        auth.record_failure(client)
        warn("failed login", client=client)
        raise Problem(401, "unauthenticated", "Invalid username or password")
    auth.clear_failures(client)
    token, session = auth.create_session()
    response = JSONResponse(
        {
            "authenticated": True,
            "user": session.user,
            "csrfToken": session.csrf,
            "expiresAt": session.expires_at,
        }
    )
    _set_session_cookie(response, token)
    return response


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    session: Session = Depends(csrf_session),
) -> Response:
    _clear_session_cookie(response)
    response.status_code = 204
    return response


@router.get("/me")
def me(request: Request, session: Session = Depends(current_session)) -> dict:
    return {"authenticated": True, "user": session.user, "csrfToken": session.csrf}
