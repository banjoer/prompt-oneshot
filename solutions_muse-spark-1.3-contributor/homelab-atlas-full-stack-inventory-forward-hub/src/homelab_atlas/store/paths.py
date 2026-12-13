"""Filesystem layout for the runtime library root."""

from __future__ import annotations

from pathlib import Path

from ..settings import Settings


class Paths:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = settings.library_root
        self.app_db = settings.app_db
        self.jobs_db = settings.jobs_db
        self.lock = settings.lock_path

    def ensure(self) -> "Paths":
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            self.root.chmod(0o700)
        except OSError:
            pass
        return self

    def summary(self) -> dict[str, str]:
        return {
            "libraryRoot": str(self.root),
            "appDb": str(self.app_db),
            "jobsDb": str(self.jobs_db),
        }


def resolve(settings: Settings) -> Paths:
    return Paths(settings)
