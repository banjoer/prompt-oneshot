"""Runtime paths for one library root."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Paths:
    root: Path

    @property
    def app_db(self) -> Path:
        return self.root / "app.db"

    @property
    def jobs_db(self) -> Path:
        return self.root / "jobs.db"

    @property
    def lock_file(self) -> Path:
        return self.root / ".lock"

    def ensure(self) -> "Paths":
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.root, 0o700)
        except OSError:
            pass
        return self


def paths_for(root: Path) -> Paths:
    return Paths(root=Path(root).expanduser().resolve())
