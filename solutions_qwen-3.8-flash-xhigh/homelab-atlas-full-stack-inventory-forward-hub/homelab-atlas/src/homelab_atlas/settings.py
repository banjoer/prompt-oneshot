"""Layer settings: CLI flag > HUB_* environment variable > default."""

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


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else None


@dataclass
class Settings:
    library_root: Path
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    web_dist: Path = Path(DEFAULT_WEB_DIST)
    admin_password: str | None = None
    session_secret: str | None = None
    vps_host: str = DEFAULT_VPS_HOST
    ssh_user: str = DEFAULT_SSH_USER
    project_root: Path = field(default_factory=lambda: Path.cwd())

    @property
    def app_db(self) -> Path:
        return self.library_root / "app.db"

    @property
    def jobs_db(self) -> Path:
        return self.library_root / "jobs.db"

    @property
    def lock_path(self) -> Path:
        return self.library_root / ".lock"

    @property
    def web_index(self) -> Path:
        return self.web_dist / "index.html"

    def resolve_web_dist(self) -> Path:
        path = self.web_dist
        if path.is_absolute():
            return path
        candidate = (self.project_root / path).resolve()
        if candidate.exists():
            return candidate
        return path.resolve()


def load_settings(
    *,
    library_root: str | None = None,
    host: str | None = None,
    port: int | None = None,
    web_dist: str | None = None,
    project_root: Path | None = None,
) -> Settings:
    root = library_root or _env("HUB_LIBRARY_ROOT") or DEFAULT_LIBRARY_ROOT
    env_host = _env("HUB_HOST") or DEFAULT_HOST
    env_port = _env("HUB_PORT")
    env_dist = _env("HUB_WEB_DIST") or DEFAULT_WEB_DIST
    resolved_root = Path(root).expanduser().resolve()
    resolved_dist = Path(web_dist or env_dist).expanduser()
    return Settings(
        library_root=resolved_root,
        host=host or env_host,
        port=port if port is not None else int(env_port) if env_port else DEFAULT_PORT,
        web_dist=resolved_dist,
        admin_password=_env("HUB_ADMIN_PASSWORD"),
        session_secret=_env("HUB_SESSION_SECRET"),
        vps_host=_env("HUB_VPS_HOST") or DEFAULT_VPS_HOST,
        ssh_user=_env("HUB_SSH_USER") or DEFAULT_SSH_USER,
        project_root=project_root or Path.cwd(),
    )
