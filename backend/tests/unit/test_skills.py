"""Skills (SKILL.md runbooks): parsed, checked, shown on every plan action, and enforced by the tool
guardrail as least privilege. Scenarios are replayed; assertions use behaviour, never record ids."""

from __future__ import annotations

import json
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="skills-tests-"), "import.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from adapters import skills_md  # noqa: E402
from adapters.remediation.simulated_cluster import SimulatedCluster  # noqa: E402
from adapters.store.sqlite import SqliteStore  # noqa: E402
from core.agent import loop  # noqa: E402
from core.agent import skills as rules  # noqa: E402


@pytest.fixture()
def api(tmp_path, monkeypatch):
    store = SqliteStore(tmp_path / "skills.db")
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "cluster", SimulatedCluster(store))
    monkeypatch.setattr(main.sardar, "schedule", lambda *a, **k: None)
    return TestClient(main.app)


def test_every_runbook_in_the_repo_parses_with_no_problems(api):
    body = api.get("/api/skills").json()
    assert body["problems"] == [] and len(body["skills"]) >= 5
    assert all(s["name"] and s["description"] and s["tools"] for s in body["skills"])
    one = api.get(f"/api/skills/{body['skills'][0]['name']}").json()
    assert one["body"].startswith("#")
    assert api.get("/api/skills/no-such-runbook").status_code == 404


def test_every_plan_action_of_A_to_H_is_covered_by_a_runbook(api):
    for scenario in "ABCDEFGH":
        r = api.post("/api/replays", json={"scenario": scenario, "reading": "part1"})
        view = api.get(f"/api/incidents/{r.json()['incident_ids'][0]}").json()
        for a in (view.get("plan") or {}).get("actions") or []:
            assert a["skill"] and a["skill"]["name"], f"{scenario}: {a['action']} has no runbook"


def test_the_git_path_and_the_live_path_get_different_runbooks(api):
    skills = main.skills()
    assert rules.for_action(skills, "open_revert_pr", "git")["name"] != rules.for_action(skills, "roll_back",
                                                                                          "out_of_band")["name"]


def test_the_agents_steps_name_the_runbook_they_ran_under(api):
    r = api.post("/api/replays", json={"scenario": "A", "reading": "part1"})
    iid = r.json()["incident_ids"][0]
    api.post(f"/api/incidents/{iid}/agent/run", json={"adapter": "rules"})
    steps = api.get(f"/api/incidents/{iid}/trajectory").json()
    assert all(s["skill"] for s in steps if not s["rejected"])
    write = steps[-1]
    plan = {a["action"]: a for a in api.get(f"/api/incidents/{iid}").json()["plan"]["actions"]}
    assert write["skill"] == plan[write["tool"]]["skill"]["name"]


SKILLS = [{"name": "investigate", "description": "read", "tools": ["query_metrics"], "applies_to": {"phase": "x"}},
          {"name": "revert", "description": "git", "tools": ["list_changes"],  # does NOT list open_revert_pr
           "applies_to": {"actions": ["open_revert_pr"]}}]
TOOLS = {"read": ["query_metrics", "list_changes"], "propose": [], "write": ["open_revert_pr"]}
PLAN = [{"id": "X-1", "action": "open_revert_pr", "target": "Kind/thing", "args": {"to": "10"}, "state": "HELD",
         "channel": "git", "safety": []}]


def ctx() -> loop.AgentContext:
    return loop.AgentContext("INC-X", {"E-1"}, PLAN, TOOLS, {}, lambda: None, lambda: 0.0, SKILLS)


def test_a_write_its_runbook_does_not_list_is_rejected_by_the_tool_layer():
    raw = json.dumps({"tool": "open_revert_pr", "args": {"target": "Kind/thing", "to_value": "10",
                                                        "idempotency_key": "k"}, "evidence": ["E-1"]})
    decisions, match, _, _ = loop.check_step(raw, ctx())
    rejected = [d for d in decisions if d["decision"] == "REJECT"]
    assert match is None and rejected[0]["layer"] == "tool" and "least privilege" in rejected[0]["reason"]


def test_a_read_tool_no_runbook_lists_is_rejected():
    decisions, _, _, _ = loop.check_step(json.dumps({"tool": "list_changes", "args": {}}),
                                         loop.AgentContext("INC-X", set(), PLAN, TOOLS, {}, lambda: None,
                                                           lambda: 0.0, SKILLS[:1]))
    assert [d["layer"] for d in decisions if d["decision"] == "REJECT"] == ["tool"]


def test_problems_are_named_and_a_file_without_front_matter_is_caught(tmp_path):
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "SKILL.md").write_text("# no front matter\n", encoding="utf-8")
    (tmp_path / "odd").mkdir()
    (tmp_path / "odd" / "SKILL.md").write_text("---\nname: odd\ndescription: d\ntools: [rm_rf]\n---\nbody\n",
                                               encoding="utf-8")
    found = skills_md.load(tmp_path)
    found_problems = rules.problems(found, {"query_metrics"})
    assert any("missing name" in p for p in found_problems)
    assert any("odd: tools not in the allowlist ['rm_rf']" in p for p in found_problems)
