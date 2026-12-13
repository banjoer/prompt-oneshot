"""Layered settings: CLI flag, HUB_* environment variable, then default."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent.parent


def _first(*values: object) -> object | None:
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return None
    return value


@dataclass(frozen=True)
class Settings:
    library_root: Path
    host: str
    port: int
    web_dist: Path
    admin_password: str | None
    session_secret: str | None
    vps_host: str
    ssh_user: str
    allow_non_loopback: bool = False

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
    def is_unlocked(self) -> bool:
        return bool(self.admin_password and self.session_secret)

    @classmethod
    def load(
        cls,
        library_root: str | None = None,
        host: str | None = None,
        port: int | None = None,
        web_dist: str | None = None,
        admin_password: str | None = None,
        session_secret: str | None = None,
        vps_host: str | None = None,
        ssh_user: str | None = None,
    ) -> "Settings":
        env_port = _env("HUB_PORT")
        root_value = _first(library_root, _env("HUB_LIBRARY_ROOT"), "~/.homelab-atlas")
        host_value = _first(host, _env("HUB_HOST"), "127.0.0.1")
        port_value = _first(port, env_port, "8742")
        dist_value = _first(web_dist, _env("HUB_WEB_DIST"), str(PROJECT_ROOT / "src" / "web" / "dist"))
        password_value = _first(admin_password, _env("HUB_ADMIN_PASSWORD"))
        secret_value = _first(session_secret, _env("HUB_SESSION_SECRET"))
        vps_value = _first(vps_host, _env("HUB_VPS_HOST"), "vps.local")
        ssh_value = _first(ssh_user, _env("HUB_SSH_USER"), "pedro")
        allow_flag = str(_env("HUB_ALLOW_NON_LOOPBACK") or "").lower() in ("1", "true", "yes")

        dist_path = Path(str(dist_value)).expanduser()
        if not dist_path.is_absolute():
            dist_path = (PROJECT_ROOT / dist_path).resolve()

        try:
            parsed_port = int(str(port_value))
        except (TypeError, ValueError):
            parsed_port = 8742

        return cls(
            library_root=Path(str(root_value)).expanduser().resolve(),
            host=str(host_value),
            port=parsed_port,
            web_dist=dist_path,
            admin_password=str(password_value) if password_value else None,
            session_secret=str(secret_value) if secret_value else None,
            vps_host=str(vps_value),
            ssh_user=str(ssh_value),
            allow_non_loopback=allow_flag,
        )
