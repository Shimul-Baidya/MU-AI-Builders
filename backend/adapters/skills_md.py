"""Reads the agent's runbooks: skills/<name>/SKILL.md, YAML front matter + a markdown body.

The files are ours (version-controlled, reviewed), so their body is trusted guidance for the model;
untrusted text (commits, logs, spans) never comes from here.
"""

from __future__ import annotations

from pathlib import Path

import yaml


def parse(text: str, path: str) -> dict:
    """{front matter..., body, path}; a file without front matter becomes a skill with problems."""
    if not text.startswith("---"):
        return {"path": path, "body": text}
    _, front, body = text.split("---", 2)
    meta = yaml.safe_load(front) or {}
    if not isinstance(meta, dict):
        meta = {}
    return {**meta, "body": body.strip(), "path": path}


def load(root: Path) -> list[dict]:
    if not root.is_dir():
        return []
    out = []
    for f in sorted(root.glob("*/SKILL.md")):
        try:
            out.append(parse(f.read_text(encoding="utf-8"), f"{root.name}/{f.parent.name}/SKILL.md"))
        except (yaml.YAMLError, ValueError) as exc:
            out.append({"path": f"{root.name}/{f.parent.name}/SKILL.md", "error": str(exc)})
    return out
