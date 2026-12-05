"""#48: on Windows os.replace fails while another request reads the file. The save retries briefly; if it
still fails nothing changes, no temp file is left, and the API answers a JSON 503 (never a bare 500).
The kill switch and autonomy buttons write config/agent.yaml through the same save."""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="cfg-tests-"), "import.db"))

import pytest  # noqa: E402
import yaml  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import adapters.config_yaml as cfgmod  # noqa: E402
import app.main as main  # noqa: E402
from adapters.config_yaml import ConfigBusy, YamlConfig  # noqa: E402

REAL_REPLACE = os.replace


def flaky(times: int):
    calls = {"n": 0}

    def replace(src, dst):
        calls["n"] += 1
        if calls["n"] <= times:
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return REAL_REPLACE(src, dst)
    return replace, calls


def test_a_busy_file_is_retried_and_then_saved(tmp_path, monkeypatch):
    fake, calls = flaky(3)
    monkeypatch.setattr(cfgmod.os, "replace", fake)
    cfg = YamlConfig(tmp_path, retry_seconds=0)
    cfg.save("agent", {"autonomy": {"kill_switch": True}})
    assert calls["n"] == 4 and cfg.load("agent")["autonomy"]["kill_switch"] is True
    assert [p.name for p in tmp_path.iterdir()] == ["agent.yaml"]


def test_a_file_that_stays_busy_changes_nothing_and_leaves_no_temp_file(tmp_path, monkeypatch):
    (tmp_path / "agent.yaml").write_text(yaml.safe_dump({"autonomy": {"kill_switch": False}}))
    monkeypatch.setattr(cfgmod.os, "replace", flaky(10_000)[0])
    cfg = YamlConfig(tmp_path, replace_attempts=3, retry_seconds=0)
    with pytest.raises(ConfigBusy):
        cfg.save("agent", {"autonomy": {"kill_switch": True}})
    assert cfg.load("agent")["autonomy"]["kill_switch"] is False
    assert [p.name for p in tmp_path.iterdir()] == ["agent.yaml"]


def test_the_kill_switch_answers_json_when_the_file_stays_busy(tmp_path, monkeypatch):
    (tmp_path / "agent.yaml").write_text(yaml.safe_dump(main.config.load("agent")))
    monkeypatch.setattr(main, "config", YamlConfig(tmp_path, replace_attempts=2, retry_seconds=0))
    monkeypatch.setattr(cfgmod.os, "replace", flaky(10_000)[0])
    r = TestClient(main.app).post("/api/kill-switch", json={"on": True})
    assert r.status_code == 503 and r.json()["error"] == "CONFIG_BUSY"
    assert main.config.load("agent")["autonomy"].get("kill_switch") is False
