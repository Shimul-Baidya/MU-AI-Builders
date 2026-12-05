"""The repo-agent guardrail (.claude/hooks/guard.py): blocks what it must, leaves normal work alone."""
import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / ".claude" / "hooks" / "guard.py"
spec = importlib.util.spec_from_file_location("guard", GUARD)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
BEFORE = datetime(2026, 12, 5, 3, 0, tzinfo=guard.BST)
AFTER = guard.FREEZE + timedelta(minutes=1)


@pytest.mark.parametrize("command", [
    "git push --force origin main", "git push -f", "git push origin +main", "git push -fu origin x",
    "git rebase origin/main", "git -C /repo rebase -i HEAD~3", "cd x && git rebase main",
    "bash -c 'git push --force'", "caffeinate -i bash -c 'cd x; git reset --hard'", "git status\ngit push -f",
    "(git rebase main)", "if true; then git clean -fd; fi", "bash -c 'cat .env'",
    "git reset --hard HEAD~1", "git clean -fd", "git clean -xdf",
    "docker compose -f stack/compose.platform.yml down -v", "docker volume rm cha-bagan-platform_platform-data",
    "docker system prune -af", "rm -rf docs", "rm -rf ~", "cd x && rm -fr data/",
    "cat .env", "grep KEY ../.env", "cp .env /tmp/x", "source .env.local",
    "sqlite3 data/platform.db 'delete from events'", "sqlite3 x.db 'DROP TRIGGER events_no_update'",
])
def test_dangerous_commands_are_blocked(command):
    assert guard.decide("Bash", {"command": command}, BEFORE)


@pytest.mark.parametrize("command", [
    "git status", "git push origin dev-ops", "git merge origin/main", "bash scripts/preflight.sh",
    "docker compose -f stack/compose.platform.yml up -d --build",
    "docker compose -f stack/compose.platform.yml down", "bash scripts/kill_one_api.sh --restore",
    "rm -rf frontend/dist", "cat .env.example", "ls -a", "git commit -m 'docs: explain .env handling'",
    "git pull --rebase", "git pull --rebase origin main", "git -C /repo pull -r", "git pull --ff-only",
    "git grep -n rebase", "git log --grep rebase", "git commit -m 'why we never rebase'",
    "git push -u origin dev-ops", "git push --follow-tags",
    "gh pr create --body 'pulls are fine; git rebase stays blocked'", 'git commit -m "a\ngit push -f is refused"',
])
def test_normal_work_is_allowed(command):
    assert guard.decide("Bash", {"command": command}, BEFORE) is None


def test_env_file_is_off_limits_to_file_tools_but_the_example_is_not():
    assert guard.decide("Read", {"file_path": "/repo/.env"}, BEFORE)
    assert guard.decide("Write", {"file_path": ".env.production"}, BEFORE)
    assert guard.decide("Read", {"file_path": "/repo/.env.example"}, BEFORE) is None


def test_code_freeze_blocks_changes_but_not_reading():
    edit = {"file_path": "/repo/backend/core/safety.py"}
    assert guard.decide("Edit", edit, BEFORE) is None
    assert "freeze" in guard.decide("Edit", edit, AFTER)
    assert "freeze" in guard.decide("Bash", {"command": "git push"}, AFTER)
    assert "freeze" in guard.decide("Bash", {"command": "git -C /repo tag v1.0-freeze"}, AFTER)
    assert guard.decide("Bash", {"command": "git status && git pull --ff-only"}, AFTER) is None
    assert guard.decide("Read", edit, AFTER) is None


def test_freeze_time_is_the_confirmed_one():
    # the rulebook prints 08:00; the judges confirmed 09:30 on 5 Dec (ADR-007)
    assert guard.FREEZE == datetime(2026, 12, 5, 9, 30, tzinfo=guard.BST)
    assert guard.decide("Bash", {"command": "git push"}, datetime(2026, 12, 5, 9, 0, tzinfo=guard.BST)) is None


def run_hook(stdin: str):
    return subprocess.run([sys.executable, str(GUARD)], input=stdin, capture_output=True, text=True, timeout=20)


def test_hook_protocol_exit_codes_and_fail_closed():
    blocked = run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push --force"}}))
    assert blocked.returncode == 2 and "force-push" in blocked.stderr
    assert run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})).returncode == 0
    assert run_hook("not json").returncode == 2


def test_settings_wire_the_hook():
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    hooks = settings["hooks"]["PreToolUse"]
    assert any("guard.py" in h["command"] for entry in hooks for h in entry["hooks"])
    assert all(tool in hooks[0]["matcher"] for tool in ("Bash", "Read", "Edit", "Write"))
