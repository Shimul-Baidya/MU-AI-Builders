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
# Code freeze 09:30: moved from the 08:00 printed in docs/RULEBOOK.md, confirmed by the judges as reported by the
# team on the morning of 5 Dec. Nothing in code, prompts or config may change after it (statement §15).
FREEZE = datetime(2026, 12, 5, 9, 30, tzinfo=BST)
WRITE_TOOLS = {"Edit", "Write", "NotebookEdit"}
FROZEN_PATHS = re.compile(r"(^|/)(backend|frontend|config|stack|scripts|tools|skills|\.github|\.claude)/")
ENV_FILE = re.compile(r"(^|/)\.env(\.(?!example$)[\w.-]+)?$")
GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
WRAPPERS = {"sudo", "command", "time", "env", "nohup", "exec", "caffeinate", "xargs", "then", "do", "else", "{"}
SHELLS = {"bash", "sh", "zsh"}
COMMITTING = {"commit", "push", "tag", "merge", "cherry-pick", "revert", "am"}

SHELL_RULES = [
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


def segments(command: str) -> list[list[str]]:
    """Each simple command of a shell line, as words. Quoted text stays one word, even with ; or newlines in it.
    What a `bash -c '...'` runs is read as commands too."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    try:
        tokens = list(lexer)
    except ValueError:  # unbalanced quotes: fall back to the stricter plain split
        tokens = re.sub(r"[;&|()\n]+", " ; ", command).split()
    out: list[list[str]] = [[]]
    for token in tokens:
        if token and not token.strip(";&|()\n"):
            out.append([])
        else:
            out[-1].append(token)
    for words in list(out):
        for i, word in enumerate(words[:-2]):
            if word.rsplit("/", 1)[-1] in SHELLS and re.fullmatch(r"-\w*c", words[i + 1]):
                out += segments(words[i + 2])
    return [words for words in out if words]


def git_calls(command: str) -> list[tuple[str, list[str]]]:
    """(subcommand, arguments) for every git invocation, so words inside a message or a search never count."""
    calls = []
    for words in segments(command):
        i = 0
        while i < len(words) and (words[i] in WRAPPERS or "=" in words[i] or words[i].startswith("-")):
            i += 1
        if i == len(words) or words[i].lstrip("(").rsplit("/", 1)[-1] != "git":
            continue
        rest, j = words[i + 1:], 0
        while j < len(rest) and rest[j].startswith("-"):
            j += 2 if rest[j] in GIT_OPTIONS_WITH_VALUE else 1
        if j < len(rest):
            calls.append((rest[j], rest[j + 1:]))
    return calls


def short_flag(args: list[str], letter: str) -> bool:
    return any(a.startswith("-") and not a.startswith("--") and letter in a[1:] for a in args)


def git_rule(sub: str, args: list[str]) -> str | None:
    if sub == "push" and (short_flag(args, "f") or any(a.startswith("--force") or a.startswith("+") for a in args)):
        return "never force-push (CLAUDE.md, Workflow)"
    if sub == "rebase":
        return ("git rebase can rewrite a pushed branch; use git merge origin/main, "
                "or git pull --rebase before a push (CLAUDE.md)")
    if sub == "reset" and "--hard" in args:
        return "git reset --hard discards work"
    if sub == "clean" and (short_flag(args, "f") or "--force" in args):
        return "git clean -f deletes untracked files"
    return None


def reads_env_file(command: str) -> bool:
    for words in segments(command):
        if words and words[0].rsplit("/", 1)[-1] in READERS:
            if any(ENV_FILE.search(w.lstrip("@<")) for w in words[1:]):
                return True
    return False


def decide(tool: str, tool_input: dict, now: datetime) -> str | None:
    """The reason to block this call, or None to let the normal permission flow continue."""
    if tool == "Bash":
        command = str(tool_input.get("command", ""))
        calls = git_calls(command)
        for sub, args in calls:
            reason = git_rule(sub, args)
            if reason:
                return reason
        for pattern, reason in SHELL_RULES:
            if re.search(pattern, command, re.I if "events" in pattern else 0):
                return reason
        if reads_env_file(command):
            return "reading .env would put secrets into the agent's context; use .env.example"
        if now >= FREEZE and any(sub in COMMITTING for sub, _ in calls):
            return "code freeze (5 Dec 09:30 BST): no commits, tags or pushes"
        return None
    path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path") or "")
    if ENV_FILE.search(path):
        return "secrets live in .env; agents do not read or write it"
    if tool in WRITE_TOOLS and now >= FREEZE and FROZEN_PATHS.search(path):
        return "code freeze (5 Dec 09:30 BST): no code, prompt or config changes"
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
