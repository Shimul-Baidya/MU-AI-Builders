"""Configuration adapter: config/*.yaml on disk. Read on every use, so edits apply without restart."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import yaml


class ConfigBusy(RuntimeError):
    """The file could not be replaced (Windows: another request had it open). Nothing was changed."""


class YamlConfig:
    def __init__(self, directory: str | Path, replace_attempts: int = 20, retry_seconds: float = 0.05) -> None:
        self.dir = Path(directory)
        self.replace_attempts = replace_attempts
        self.retry_seconds = retry_seconds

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
        # Windows refuses to replace a file another request is reading (#48): wait briefly and retry
        for attempt in range(self.replace_attempts):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt + 1 < self.replace_attempts:
                    time.sleep(self.retry_seconds)
        try:
            os.unlink(tmp)  # leave no temp file behind
        except OSError:
            pass
        raise ConfigBusy(f"{path.name} is in use by another request; nothing was changed, try again")
