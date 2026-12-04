"""Configuration adapter: config/*.yaml on disk. Read on every use, so edits apply without restart."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import yaml


class YamlConfig:
    def __init__(self, directory: str | Path) -> None:
        self.dir = Path(directory)

    def load(self, name: str) -> dict:
        path = self.dir / f"{name}.yaml"
        if not path.exists():
            return {}
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    def save(self, name: str, data: dict) -> None:
        """Atomic write: a reader never sees a half-written file."""
        path = self.dir / f"{name}.yaml"
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=f".{name}.", suffix=".yaml")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(f"# written by PUT /api/config/{name}; see git history for the commented original\n")
            yaml.safe_dump(data, fh, sort_keys=False, allow_unicode=True)
        os.replace(tmp, path)
