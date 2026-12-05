"""Remediation adapter: revert a mesh change through a real local Git repository (R11, ADR-002).

The repository (sim/infra-mesh) and the controller are local stand-ins; the branch, commit, check
and merge are real Git operations. Only the fields named by the action are changed. A merge carries
the idempotency key, so a redelivered message finds it and changes nothing. Every action other than
open_revert_pr goes to the simulated cluster unchanged.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
from pathlib import Path

from core.model import Bundle
from core.saga import Step, run_saga

IDENTITY = ["-c", "user.name=cha-bagan-sardar", "-c", "user.email=sardar@cha-bagan.invalid",
            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]


class GitPrRemediation:
    name = "git_pr"

    def __init__(self, cluster, repo: Path) -> None:
        self.cluster, self.repo, self.lock = cluster, Path(repo), threading.Lock()

    def read(self, incident_id: str, object_ref: str, field: str) -> str | None:
        return self.cluster.read(incident_id, object_ref, field)

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.repo), *IDENTITY, *args], capture_output=True, text=True,
                              timeout=30)
        if done.returncode != 0:
            raise RuntimeError(f"git {args[0]}: {done.stderr.strip()[:200]}")
        return done.stdout.strip()

    def ensure_repo(self) -> None:
        if (self.repo / ".git").is_dir():
            return
        self.repo.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git("commit", "-q", "--allow-empty", "-m", "initial: simulated infra repository")

    @staticmethod
    def file_for(incident_id: str, target: str) -> str:
        """Object names come from telemetry (untrusted): reduce them to a safe file name."""
        safe = lambda text: re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-")[:80] or "object"  # noqa: E731
        return f"mesh/{safe(incident_id)}/{safe(target)}.json"

    def apply(self, incident_id: str, bundle: Bundle, action: dict) -> dict:
        if action["action"] != "open_revert_pr":
            return self.cluster.apply(incident_id, bundle, action)
        with self.lock:
            return self._revert(incident_id, bundle, action)

    def _revert(self, incident_id: str, bundle: Bundle, action: dict) -> dict:
        self.ensure_repo()
        self.cluster.seed(incident_id, bundle)
        target, args = action["target"], action.get("args") or {}
        changes = {args["field"]: args.get("to"), **(args.get("also") or {})}
        before = {f: self.cluster.read(incident_id, target, f) for f in changes}
        key = hashlib.sha256(f"{incident_id}:{action.get('idempotency_key')}".encode()).hexdigest()[:12]
        branch, path = f"revert-{key}", self.file_for(incident_id, target)
        merged = self.git("log", "main", "--format=%h", f"--grep=Idempotency-Key: {key}")
        if merged:
            records = [{"step": "merged", "state": "done", "ref": merged.split()[0]}]
        else:
            records = run_saga(self._steps(branch, path, key, before, changes, action))
        effect = self.cluster.apply(incident_id, bundle, action)  # the (simulated) controller syncs the merge
        synced = effect["steps"][-1] if effect["steps"] else {"step": "synced", "state": "done", "ref": None}
        return {**effect, "before": before, "steps": [*records, synced], "adapter": self.name}

    def _steps(self, branch: str, path: str, key: str, before: dict, changes: dict, action: dict) -> list[Step]:
        file = self.repo / path
        approval = action.get("approval") or {}

        def open_pr() -> str:
            self.git("checkout", "-q", "main")
            if not file.exists():  # first sight of this object: record what is live today
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(json.dumps(before, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                self.git("add", path)
                self.git("commit", "-q", "-m", f"observed live state of {path}")
            self.git("checkout", "-q", "-B", branch)
            state = json.loads(file.read_text(encoding="utf-8"))
            state.update(changes)  # field-level: everything else in the file stays as it is
            file.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            self.git("add", path)
            self.git("commit", "-q", "--allow-empty", "-m", f"revert: {action['target']}")
            return f"{branch}@{self.git('rev-parse', '--short', 'HEAD')}"

        def drop_branch() -> None:
            self.git("checkout", "-q", "-f", "main")
            self.git("branch", "-q", "-D", branch)

        def check() -> str:
            touched = self.git("diff", "--name-only", f"main...{branch}").split()
            state = json.loads(file.read_text(encoding="utf-8"))
            if any(t != path for t in touched) or any(state.get(f) != v for f, v in changes.items()):
                raise RuntimeError(f"unexpected diff: {touched}")
            return "only the named fields in one file"

        def approved() -> str | None:
            return "{actor} ({role})".format(**approval) if approval else None

        def merge() -> str:
            self.git("checkout", "-q", "main")
            self.git("merge", "-q", "--no-ff", branch, "-m", f"merge {branch}\n\nIdempotency-Key: {key}")
            return self.git("rev-parse", "--short", "HEAD")

        return [Step("pr_opened", open_pr, drop_branch), Step("ci_passed", check),
                Step("approved", approved), Step("merged", merge)]
