"""Admin authentication: scrypt, signed session cookie, CSRF, login limits."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from ..core.time import utc_now
from ..settings import Settings
from ..store import db
from .problems import Problem

COOKIE_NAME = "atlas_session"
SESSION_SECONDS = 12 * 60 * 60
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SessionManager:
    def __init__(self, settings: Settings):
        if not settings.admin_password or not settings.session_secret:
            raise RuntimeError(
                "HUB_ADMIN_PASSWORD and HUB_SESSION_SECRET must be set to serve"
            )
        self.settings = settings
        salt = secrets.token_bytes(16)
        self._salt = salt
        self._password_hash = hashlib.scrypt(
            settings.admin_password.encode("utf-8"), salt=salt,
            n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32,
        )
        self._secret = settings.session_secret.encode("utf-8")
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def verify_password(self, password: str) -> bool:
        candidate = hashlib.scrypt(
            (password or "").encode("utf-8"), salt=self._salt,
            n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32,
        )
        return hmac.compare_digest(candidate, self._password_hash)

    def rate_limited(self, client: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._failures[client]
            while bucket and now - bucket[0] > 60:
                bucket.popleft()
            return len(bucket) >= 5

    def register_failure(self, client: str) -> None:
        with self._lock:
            self._failures[client].append(time.monotonic())

    def clear_failures(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)

    def issue(self, csrf: str | None = None) -> tuple[str, str]:
        csrf_token = csrf or secrets.token_urlsafe(24)
        payload = {
            "sub": self.settings.admin_user,
            "csrf": csrf_token,
            "exp": int(utc_now().timestamp()) + SESSION_SECONDS,
            "iat": int(utc_now().timestamp()),
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        signature = hmac.new(self._secret, raw, hashlib.sha256).digest()
        return f"{_b64(raw)}.{_b64(signature)}", csrf_token

    def read(self, token: str | None) -> dict | None:
        if not token or "." not in token:
            return None
        raw_b64, sig_b64 = token.split(".", 1)
        try:
            raw = _unb64(raw_b64)
            signature = _unb64(sig_b64)
        except Exception:  # noqa: BLE001 - malformed cookie is unauthenticated
            return None
        expected = hmac.new(self._secret, raw, hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            return None
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if int(payload.get("exp", 0)) < int(utc_now().timestamp()):
            return None
        if payload.get("sub") != self.settings.admin_user:
            return None
        return payload


def manager(request: Request) -> SessionManager:
    return request.app.state.sessions


def session_from(request: Request) -> dict | None:
    return manager(request).read(request.cookies.get(COOKIE_NAME))


def require_session(request: Request) -> dict:
    session = session_from(request)
    if session is None:
        raise Problem(401, "unauthenticated", "a valid session cookie is required")
    return session


def require_csrf(request: Request) -> dict:
    session = require_session(request)
    header = request.headers.get("X-CSRF-Token", "")
    if not header or not hmac.compare_digest(header, session.get("csrf", "")):
        raise Problem(403, "forbidden", "X-CSRF-Token is missing or invalid")
    return session


def require_device_token(request: Request) -> dict:
    token = request.headers.get("X-Device-Token", "")
    if not token:
        raise Problem(401, "unauthenticated", "X-Device-Token is required")
    settings = request.app.state.settings
    try:
        conn = db.connect_app_read(settings.app_db)
        try:
            rows = conn.execute(
                "SELECT * FROM device_credentials WHERE kind = 'ingest_token'"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.DatabaseError as exc:
        raise Problem(503, "library_offline", f"app.db is not ready: {exc}") from exc
    candidate = hashlib.sha256(token.encode("utf-8")).hexdigest()
    for row in rows:
        if row["secret_hash"] and hmac.compare_digest(candidate, row["secret_hash"]):
            return {
                "identifier": row["identifier"],
                "deviceId": row["device_id"],
                "collectorId": row["identifier"],
                "credentialId": row["id"],
            }
    raise Problem(401, "unauthenticated", "device token is not recognised")


router = APIRouter()


class LoginBody(BaseModel):
    password: str = ""


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response):
    sessions = manager(request)
    client = request.client.host if request.client else "unknown"
    if sessions.rate_limited(client):
        raise Problem(429, "rate_limited", "too many failed logins; try again in a minute")
    if not sessions.verify_password(body.password):
        sessions.register_failure(client)
        raise Problem(401, "unauthenticated", "password is incorrect")
    sessions.clear_failures(client)
    token, csrf = sessions.issue()
    response.set_cookie(
        COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True,
        samesite="strict", path="/",
    )
    return {"user": sessions.settings.admin_user, "csrfToken": csrf}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response):
    require_csrf(request)
    response.delete_cookie(COOKIE_NAME, path="/", samesite="strict")
    response.status_code = 204
    return response


@router.get("/auth/me")
def me(request: Request):
    session = require_session(request)
    return {
        "authenticated": True,
        "user": session["sub"],
        "csrfToken": session["csrf"],
    }
