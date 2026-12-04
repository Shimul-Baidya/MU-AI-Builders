#!/usr/bin/env python3
"""Pre-tool guardrail for coding and ops agents working in this repository.

Wired up in .claude/settings.json as a PreToolUse hook. It reads the proposed tool call as JSON on
stdin and blocks it (exit 2, reason on stderr) when it breaks a repo rule from CLAUDE.md or could
destroy demo data. Same principle as the product (ADR-003): the rule is code, not a line in a prompt.

Limits, stated honestly: it matches command text, so it stops mistakes, not a determined attacker.
It does not replace the permission prompt, code review or branch protection. It is not the product's
runtime guardrail; that is in backend/core.
"""
from __future__ import annotations

import json
import re
import shlex
import sys
from datetime import datetime, timedelta, timezone

BST = timezone(timedelta(hours=6))
FREEZE = datetime(2026, 12, 5, 8, 0, tzinfo=BST)  # code freeze
TAG_AT = FREEZE - timedelta(minutes=10)
WRITE_TOOLS = {"Edit", "Write", "NotebookEdit"}
FROZEN_PATHS = re.compile(r"(^|/)(backend|frontend|config|stack|scripts|tools|skills|\.github|\.claude)/")
ENV_FILE = re.compile(r"(^|/)\.env(\.(?!example$)[\w.-]+)?$")

SHELL_RULES = [
    (r"\bgit\b[^;&|]*\bpush\b[^;&|]*(\s--force(-with-lease)?\b|\s-f\b|\s\+\S)",
     "never force-push (CLAUDE.md, Workflow)"),
    (r"\bgit\b[^;&|]*\brebase\b", "never rebase a pushed branch; use git merge origin/main (CLAUDE.md)"),
    (r"\bgit\b[^;&|]*\breset\b[^;&|]*\s--hard\b", "git reset --hard discards work"),
    (r"\bgit\b[^;&|]*\bclean\b[^;&|]*\s-\w*f", "git clean -f deletes untracked files"),
    (r"\bdocker[ -]compose\b[^;&|]*\bdown\b[^;&|]*(\s-v\b|\s--volumes\b)",
     "down -v deletes the platform database (incident history is evidence)"),
    (r"\bdocker\b[^;&|]*\b(volume\s+(rm|prune)|system\s+prune)\b", "this deletes Docker volumes or data"),
    (r"\brm\b[^;&|]*\s-\w*[rR]\w*[^;&|]*\s(/|~|\$HOME|\.git|data|fixtures|docs|backend|frontend|config)/?(\s|$)",
     "recursive delete of a project or system folder"),
    (r"\b(DELETE\s+FROM\s+events\b|UPDATE\s+events\b|DROP\s+(TABLE|TRIGGER)\s+(IF\s+EXISTS\s+)?events\w*)",
     "events are append-only (CLAUDE.md: preserve history)"),
]
READERS = {"cat", "head", "tail", "less", "more", "grep", "rg", "sed", "awk", "cp", "scp", "base64", "xxd",
           "source", ".", "curl", "open"}


def reads_env_file(command: str) -> bool:
    for part in re.split(r"[;&|\n]+", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        if words and words[0].rsplit("/", 1)[-1] in READERS:
            if any(ENV_FILE.search(w.lstrip("@<")) for w in words[1:]):
                return True
    return False


def decide(tool: str, tool_input: dict, now: datetime) -> str | None:
    """The reason to block this call, or None to let the normal permission flow continue."""
    if tool == "Bash":
        command = str(tool_input.get("command", ""))
        for pattern, reason in SHELL_RULES:
            if re.search(pattern, command, re.I if "events" in pattern else 0):
                return reason
        if reads_env_file(command):
            return "reading .env would put secrets into the agent's context; use .env.example"
        if now >= FREEZE and re.search(r"\bgit\b[^;&|]*\b(commit|push|tag|merge)\b", command):
            return "code freeze (5 Dec 08:00 BST): no commits, tags or pushes"
        return None
    path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path") or "")
    if ENV_FILE.search(path):
        return "secrets live in .env; agents do not read or write it"
    if tool in WRITE_TOOLS and now >= FREEZE and FROZEN_PATHS.search(path):
        return "code freeze (5 Dec 08:00 BST): no code or config changes"
    return None


def main() -> int:
    try:
        call = json.load(sys.stdin)
        reason = decide(str(call.get("tool_name", "")), call.get("tool_input") or {}, datetime.now(BST))
    except Exception as exc:  # fail closed: a guard that cannot judge a call does not wave it through
        print(f"guardrail could not read this tool call ({type(exc).__name__}); refused", file=sys.stderr)
        return 2
    if reason:
        print(f"blocked by repo guardrail: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
