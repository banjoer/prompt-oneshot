"""Layered settings: CLI flag > HUB_* environment variable > default."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _default_web_dist() -> Path:
    candidate = PROJECT_ROOT / "src" / "web" / "dist"
    if candidate.exists():
        return candidate
    return (Path.cwd() / "src" / "web" / "dist").resolve()


DEFAULT_WEB_DIST = _default_web_dist()
DEFAULT_LIBRARY = Path("~/.homelab-atlas")


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None or value == "":
        return None
    return value


def _env_int(name: str) -> int | None:
    raw = _env(name)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


@dataclass(slots=True)
class Settings:
    library_root: Path
    host: str
    port: int
    web_dist: Path
    admin_password: str | None
    session_secret: str | None
    vps_host: str
    ssh_user: str
    admin_user: str = "admin"

    def with_overrides(
        self,
        *,
        library_root: str | None = None,
        host: str | None = None,
        port: int | None = None,
        web_dist: str | None = None,
    ) -> "Settings":
        root = Path(library_root).expanduser() if library_root else self.library_root
        dist = Path(web_dist).expanduser() if web_dist else self.web_dist
        if web_dist and not dist.is_absolute():
            dist = (Path.cwd() / dist).resolve()
        return Settings(
            library_root=root,
            host=host or self.host,
            port=port or self.port,
            web_dist=dist,
            admin_password=self.admin_password,
            session_secret=self.session_secret,
            vps_host=self.vps_host,
            ssh_user=self.ssh_user,
            admin_user=self.admin_user,
        )


def load_settings(
    *,
    library_root: str | None = None,
    host: str | None = None,
    port: int | None = None,
    web_dist: str | None = None,
) -> Settings:
    root_raw = library_root or _env("HUB_LIBRARY_ROOT")
    root = Path(root_raw).expanduser() if root_raw else DEFAULT_LIBRARY.expanduser()

    dist_raw = web_dist or _env("HUB_WEB_DIST")
    dist = Path(dist_raw).expanduser() if dist_raw else DEFAULT_WEB_DIST
    if dist_raw and not dist.is_absolute():
        dist = (Path.cwd() / dist).resolve()

    settings = Settings(
        library_root=root.resolve(),
        host=host or _env("HUB_HOST") or "127.0.0.1",
        port=port if port is not None else (_env_int("HUB_PORT") or 8742),
        web_dist=dist.resolve(),
        admin_password=_env("HUB_ADMIN_PASSWORD"),
        session_secret=_env("HUB_SESSION_SECRET"),
        vps_host=_env("HUB_VPS_HOST") or "vps.local",
        ssh_user=_env("HUB_SSH_USER") or "pedro",
        admin_user=_env("HUB_ADMIN_USER") or "admin",
    )
    return settings
