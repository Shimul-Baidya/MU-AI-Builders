"""Architecture test (statement Section 19): the domain core imports no adapter or framework.

backend/core/** may import only the Python standard library and other core modules.
Even inside the standard library, database drivers, HTTP clients, sockets and process
spawning are adapter concerns, so they are refused here too.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"

# Standard-library modules that are still adapter concerns (database, network, processes).
FORBIDDEN_STDLIB = {
    "sqlite3", "dbm", "shelve", "urllib", "http", "socket", "ssl",
    "subprocess", "smtplib", "ftplib", "imaplib", "poplib",
}
# Our own outer layers.
FORBIDDEN_LOCAL = {"adapters", "app", "worker"}
ALLOWED_LOCAL = {"core"}


def _top(name: str) -> str:
    return name.split(".", 1)[0]


def violations(core_dir: Path) -> list[str]:
    """Return 'file:line module' for every import in core_dir that breaks the boundary."""
    found: list[str] = []
    for path in sorted(core_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:  # relative import stays inside core
                    continue
                names = [node.module or ""]
            else:
                continue
            for name in names:
                top = _top(name)
                if top == "__future__" or top in ALLOWED_LOCAL:
                    continue
                stdlib_ok = top in sys.stdlib_module_names and top not in FORBIDDEN_STDLIB
                if top in FORBIDDEN_LOCAL or not stdlib_ok:
                    found.append(f"{path.relative_to(core_dir.parent)}:{node.lineno} {name}")
    return found


def test_core_imports_only_stdlib_and_core():
    assert CORE.is_dir(), f"missing {CORE}"
    bad = violations(CORE)
    assert not bad, "core must not import frameworks, drivers or adapters:\n" + "\n".join(bad)


def test_checker_catches_violations(tmp_path: Path):
    core = tmp_path / "core"
    core.mkdir()
    (core / "ok.py").write_text(
        "from __future__ import annotations\nimport json\nfrom datetime import datetime\n"
        "from core.model import X\nfrom . import sibling\n",
        encoding="utf-8",
    )
    (core / "bad.py").write_text(
        "import fastapi\nimport sqlite3\nfrom yaml import safe_load\nfrom adapters.store import S\n"
        "import urllib.request\n",
        encoding="utf-8",
    )
    bad = violations(core)
    assert [b.split()[-1] for b in bad] == ["fastapi", "sqlite3", "yaml", "adapters.store", "urllib.request"]
