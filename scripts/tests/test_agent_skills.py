"""Repo-agent skills: valid front matter, and every file they point to exists."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SKILLS = sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md"))
REFERENCE = re.compile(r"(?<![\w/.])((?:scripts|stack|tools|docs|config|tests|\.github)/[\w./-]*\w)")


def test_skills_exist():
    assert len(SKILLS) >= 4


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_front_matter_and_references(path):
    text = path.read_text(encoding="utf-8")
    head = re.match(r"---\nname: ([a-z0-9-]+)\ndescription: (.{40,})\n---\n", text)
    assert head, "needs name and description front matter"
    assert head.group(1) == path.parent.name
    bases = (ROOT, ROOT / "backend")  # backend skills name paths relative to backend/
    missing = [ref for ref in REFERENCE.findall(text) if not any((base / ref).exists() for base in bases)]
    assert missing == []
