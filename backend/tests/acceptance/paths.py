"""Where the acceptance suite finds its inputs.

Override with environment variables to run the same tests on a regenerated seed:
  FIXTURES_DIR       fixtures root (scenario-*.compact.json and corrected/); default <repo>/fixtures
  CASES_DIR          holds cases-part1.json and cases-part2.json; default <repo>/tests/acceptance
  STRICT_ACCEPTANCE  set to 1 to turn "not built yet" skips into failures (use from Checkpoint 2 on)
"""

from __future__ import annotations

import json
import os
from functools import cache
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


def fixtures_dir() -> Path:
    return Path(os.environ.get("FIXTURES_DIR") or REPO_ROOT / "fixtures")


def cases_dir() -> Path:
    return Path(os.environ.get("CASES_DIR") or REPO_ROOT / "tests" / "acceptance")


def fixture_file(name: str, reading: str = "part1") -> Path:
    """Part I files live in the root; the Section 17 corrected ones in corrected/."""
    base = fixtures_dir()
    return base / "corrected" / name if reading == "corrected" else base / name


def strict() -> bool:
    return os.environ.get("STRICT_ACCEPTANCE", "").lower() not in ("", "0", "false", "no")


def not_ready(reason: str) -> None:
    """Skip a check whose feature is not built yet, or fail it in strict mode."""
    if strict():
        pytest.fail(f"STRICT_ACCEPTANCE: {reason}")
    pytest.skip(reason)


@cache
def load_cases(part: int = 1) -> dict:
    path = cases_dir() / f"cases-part{part}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def cases(part: int = 1) -> list[dict]:
    return list(load_cases(part).get("cases", []))
