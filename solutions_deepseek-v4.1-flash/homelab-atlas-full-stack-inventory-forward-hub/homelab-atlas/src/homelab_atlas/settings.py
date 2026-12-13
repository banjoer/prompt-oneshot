"""Layered settings: CLI flag > HUB_* environment variable > default."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_LIBRARY_ROOT = "~/.homelab-atlas"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8742
DEFAULT_WEB_DIST = "src/web/dist"
DEFAULT_VPS_HOST = "vps.local"
DEFAULT_SSH_USER = "pedro"
DEFAULT_ADMIN_USER = "admin"


@dataclass(slots=True)
class Settings:
    library_root: Path
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    web_dist: Path = field(default_factory=lambda: Path(DEFAULT_WEB_DIST))
    admin_password: str | None = None
    session_secret: str | None = None
    vps_host: str = DEFAULT_VPS_HOST
    ssh_user: str = DEFAULT_SSH_USER
    admin_user: str = DEFAULT_ADMIN_USER
    allow_any_bind: bool = False

    @property
    def app_db(self) -> Path:
        return self.library_root / "app.db"

    @property
    def jobs_db(self) -> Path:
        return self.library_root / "jobs.db"

    @property
    def lock_file(self) -> Path:
        return self.library_root / ".lock"

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def require_secrets(self) -> list[str]:
        missing = []
        if not self.admin_password:
            missing.append("HUB_ADMIN_PASSWORD")
        if not self.session_secret:
            missing.append("HUB_SESSION_SECRET")
        return missing


def _value(cli: dict, key: str, env_key: str, default):
    raw = cli.get(key)
    if raw is not None:
        return raw
    raw = os.environ.get(env_key)
    if raw is not None and raw != "":
        return raw
    return default


def load_settings(cli: dict | None = None) -> Settings:
    cli = cli or {}
    root = Path(str(_value(cli, "library_root", "HUB_LIBRARY_ROOT", DEFAULT_LIBRARY_ROOT))).expanduser()
    host = str(_value(cli, "host", "HUB_HOST", DEFAULT_HOST))
    port_raw = _value(cli, "port", "HUB_PORT", DEFAULT_PORT)
    try:
        port = int(port_raw)
    except (TypeError, ValueError):
        raise SystemExit(f"invalid port: {port_raw!r} (expected an integer)")
    if not (1 <= port <= 65535):
        raise SystemExit(f"invalid port: {port} (expected 1-65535)")
    web_dist = Path(str(_value(cli, "web_dist", "HUB_WEB_DIST", DEFAULT_WEB_DIST))).expanduser()
    return Settings(
        library_root=root,
        host=host,
        port=port,
        web_dist=web_dist,
        admin_password=_value(cli, "admin_password", "HUB_ADMIN_PASSWORD", None),
        session_secret=_value(cli, "session_secret", "HUB_SESSION_SECRET", None),
        vps_host=str(_value(cli, "vps_host", "HUB_VPS_HOST", DEFAULT_VPS_HOST)),
        ssh_user=str(_value(cli, "ssh_user", "HUB_SSH_USER", DEFAULT_SSH_USER)),
        admin_user=str(_value(cli, "admin_user", "HUB_ADMIN_USER", DEFAULT_ADMIN_USER)),
        allow_any_bind=os.environ.get("HUB_ALLOW_ANY_BIND", "").lower() in ("1", "true", "yes"),
    )
