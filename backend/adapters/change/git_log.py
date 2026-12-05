"""ChangeEvent port over a real local Git repository: recent commits on the main line.

Selected by `ports.change_event: git` in config/adapters.yaml. Commit messages, authors and paths
are data: they are returned marked untrusted and scanned by the injection detector. A repository
that cannot be read is a gap, never "nothing changed".
"""

from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

from core.agent import injection

FORMAT = "%x1e%H%x1f%an%x1f%cI%x1f%B%x1f"


class GitChangeLog:
    name = "git"

    def __init__(self, repo: Path) -> None:
        self.repo = Path(repo)

    def recent(self, start: datetime, end: datetime, limit: int = 20) -> dict:
        """{adapter, ok, changes: [{commit_sha, author, committed_at, message, files, ...}], error}."""
        base = {"adapter": self.name, "ok": False, "changes": [], "error": None}
        if not (self.repo / ".git").is_dir():  # never let git walk up into an enclosing repository
            return {**base, "error": f"no git repository at {self.repo.name}"}
        try:
            done = subprocess.run(
                ["git", "-C", str(self.repo), "-c", "core.hooksPath=/dev/null", "log", "--first-parent",
                 "--diff-merges=first-parent", "--name-only", f"--format={FORMAT}", f"--since={start.isoformat()}",
                 f"--until={end.isoformat()}", f"--max-count={int(limit)}"],
                capture_output=True, text=True, errors="replace", timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            return {**base, "error": type(exc).__name__}
        if done.returncode != 0:
            return {**base, "error": done.stderr.strip()[:200]}
        changes = []
        for record in done.stdout.split("\x1e"):
            parts = record.split("\x1f")
            if len(parts) < 5:
                continue
            sha, author, at, message, files = parts[:5]
            changes.append({"commit_sha": sha, "author": author, "committed_at": at, "message": message.strip(),
                            "files": [f for f in files.splitlines() if f.strip()], "untrusted": True,
                            "injection_markers": injection.scan(message)})
        return {**base, "ok": True, "changes": changes}
