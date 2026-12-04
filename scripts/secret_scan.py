#!/usr/bin/env python3
"""Refuse committed credentials (statement: "Do not commit credentials").

Walks the working tree (no git needed) and reports file:line and the kind of secret, never the value.
.env files are skipped: they are git-ignored and are where secrets belong. Exit 1 on any finding.

    python3 scripts/secret_scan.py [root]
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache",
             "dist", "data", "sim", "verbose"}
MAX_BYTES = 5_000_000
PATTERNS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "Google AI Studio key": re.compile(r"\bAQ\.[0-9A-Za-z_\-]{40,}"),
    "OpenAI-style key": re.compile(r"\bsk-(?:proj-)?[0-9A-Za-z_\-]{32,}"),
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[0-9A-Za-z]{36,}|github_pat_[0-9A-Za-z_]{60,})"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private key": re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
}
# NAME_KEY=value assignments: only obvious placeholders are allowed outside .env
ASSIGNED = re.compile(r"^\s*(?:export\s+)?[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)\s*=\s*([^\s#\"'$<{]{16,})")
PLACEHOLDER = re.compile(r"(?i)change_?me|placeholder|example|your[-_]|dummy|fake|test|x{4,}")


def is_env_file(name: str) -> bool:
    return (name == ".env" or name.startswith(".env.")) and name != ".env.example"


def scan_text(text: str) -> list[tuple[int, str]]:
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        kinds = [kind for kind, rx in PATTERNS.items() if rx.search(line)]
        assigned = ASSIGNED.match(line)
        if not kinds and assigned and not PLACEHOLDER.search(assigned.group(1)):
            kinds = ["assigned credential"]
        found += [(number, kind) for kind in kinds]
    return found


def scan(root: Path) -> list[str]:
    findings = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(folder) / name
            if is_env_file(name) or path.is_symlink() or path.stat().st_size > MAX_BYTES:
                continue
            raw = path.read_bytes()
            if b"\0" in raw[:4096]:
                continue
            findings += [f"{path.relative_to(root)}:{n}: {kind}"
                         for n, kind in scan_text(raw.decode("utf-8", "replace"))]
    return findings


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    findings = scan(root)
    for line in findings:
        print(line)
    print(f"secret scan: {len(findings)} finding(s) in {root}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
