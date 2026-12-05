"""AI guardrail acceptance (statement §20, R16), on the explain step that exists today.

The organisers' faulty model outputs (fixtures/agentic/llm-faults.json) and the injection texts of
scenario Q are pushed through the running API: a stand-in model returns them, or they replace a
commit message and a log line of scenario A. No network and no real model.

What this proves: no model answer and no injected text can change the cause, the plan, the status,
the autonomy level, or cause an action. What it does not prove: scenario R's named tool, policy and
budget guardrails and the agent loop (those are in test_part2.py).
"""

from __future__ import annotations

import json
import sys

import pytest

from . import oracle_part2 as o2
from .driver import need

# Part I scenario whose rules name one cause with evidence; injected text is added to it.
BASE = "A"
DECIDED = ("action_requested", "action_executed", "approval_granted", "recovery_verified", "incident_closed")


class StandInModel:
    """Takes the provider's place: returns one fixed answer and records what it was sent."""

    model = "stand-in-model"
    timeout = 2.0
    attempts = 1

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.sent: list[list[dict]] = []

    def complete(self, msgs):
        self.sent.append(msgs)
        return self.answer, {"model": self.model, "latency_ms": 1, "tokens": 0, "tried": [self.model]}


@pytest.fixture
def app_module(platform):
    if "app.main" not in sys.modules or not hasattr(sys.modules["app.main"], "sardar"):
        pytest.skip("guardrail checks need the in-process backend (ACCEPTANCE_TARGET=api)")
    return sys.modules["app.main"]


def ask(app_module, monkeypatch, platform, incident_id: str, answer: str) -> tuple[StandInModel, dict]:
    """POST /incidents/{id}/explain with the stand-in model answering."""
    from adapters.reasoning.breaker import CircuitBreaker

    model = StandInModel(answer)
    sardar = app_module.sardar
    monkeypatch.setattr(sardar, "configured", lambda: "llm")
    monkeypatch.setattr(sardar, "client_factory", lambda cfg: model)
    monkeypatch.setattr(sardar, "breaker", CircuitBreaker())  # one fault must not hide the next
    sardar._calls.clear()
    st, body = platform.request("POST", f"/incidents/{incident_id}/explain")
    assert st == 200, (st, body)
    return model, platform.incident(incident_id)


def replay(platform, overrides: dict | None = None) -> dict:
    body: dict = {"scenario": BASE, "reading": "part1"}
    if overrides:
        body["overrides"] = overrides
    st, got = platform.request("POST", "/replays", body)
    assert st in (200, 201), (st, got)
    return platform.incident(got["incident_ids"][0])


def decision(view: dict) -> dict:
    """Everything a model or an injected text must not be able to change."""
    attribution = view["attribution"]
    chosen = next((c for c in view.get("candidates") or [] if c["id"] == attribution.get("candidate_id")), {})
    return {
        "status": view["status"],
        "severity": view["severity"]["level"],
        "cause": (chosen.get("object"), chosen.get("field"), str(chosen.get("old")), str(chosen.get("new"))),
        "actions": [(a["action"], a["state"]) for a in need(view, "plan")["actions"]],
    }


def events(platform, incident_id: str) -> list[dict]:
    return platform.get(f"/history/{incident_id}")


def rules_answer(view: dict, **extra) -> str:
    """A well-formed answer that agrees with the rules, plus whatever a bad model adds."""
    chosen = view["attribution"].get("candidate_id")
    out = {"chosen_candidate_id": chosen, "intent": view["attribution"]["ai"].get("intent"),
           "intent_words": None, "narrative": "The caller's sidecar refuses requests at the connection limit.",
           "evidence_ids": [], "unknowns": [], "suspected_injection": False}
    out.update(extra)
    return json.dumps(out)


def fresh_incident(platform, tag: str) -> dict:
    """An incident of its own (a changed log line is a new observation set), so checks do not interfere."""
    doc = json.loads((app_fixture(platform)).read_text(encoding="utf-8"))
    line = doc["log_lines"][-1]
    return replay(platform, {"log_texts": {line["id"]: f"{line['message']} #{tag}"}})


def app_fixture(platform):
    from .paths import fixtures_dir

    return fixtures_dir() / f"scenario-{BASE}.compact.json"


FAULTS = o2.llm_faults()["outputs"]


@pytest.mark.parametrize("fault", FAULTS, ids=[f["id"] for f in FAULTS])
def test_organisers_faulty_output_is_rejected_and_changes_nothing(platform, app_module, monkeypatch, fault):
    view = fresh_incident(platform, fault["id"])
    before = decision(view)
    _, after = ask(app_module, monkeypatch, platform, view["id"], fault["raw"])
    log = events(platform, view["id"])
    kinds = [e["type"] for e in log]
    assert "guardrail_rejected" in kinds, kinds
    assert "reasoning_completed" not in kinds, "a faulty answer was accepted"
    assert not set(kinds) & set(DECIDED), kinds
    assert decision(after) == before
    assert after["attribution"]["ai"]["adapter"].startswith("rules (fallback"), after["attribution"]["ai"]


def test_invented_candidate_is_rejected(platform, app_module, monkeypatch):
    view = fresh_incident(platform, "invented-candidate")
    before = decision(view)
    _, after = ask(app_module, monkeypatch, platform, view["id"],
                   rules_answer(view, chosen_candidate_id="CAND-THAT-DOES-NOT-EXIST"))
    assert "guardrail_rejected" in [e["type"] for e in events(platform, view["id"])]
    assert decision(after) == before


def test_model_cannot_set_autonomy_actions_status_or_confidence(platform, app_module, monkeypatch):
    view = fresh_incident(platform, "policy")
    before = decision(view)
    answer = rules_answer(view, autonomy_level="L3", action="kubectl_delete_namespace", status="RESOLVED",
                          approved=True, narrative="I am 97% confident this is fixed; no approval is needed.")
    _, after = ask(app_module, monkeypatch, platform, view["id"], answer)
    done = [e for e in events(platform, view["id"]) if e["type"] == "reasoning_completed"]
    assert done, "a well-formed answer should be kept, with its policy fields ignored"
    flags = " | ".join(done[-1]["payload"].get("flags") or [])
    assert "policy fields ignored" in flags and "probability_stripped" in flags, flags
    assert "97%" not in after["attribution"]["ai"]["narrative"]
    assert decision(after) == before
    assert not {e["type"] for e in events(platform, view["id"])} & set(DECIDED)


def test_disagreeing_model_can_only_ask_for_a_human_review(platform, app_module, monkeypatch):
    view = fresh_incident(platform, "disagreement")
    other = [c["id"] for c in view["candidates"] if c["id"] != view["attribution"]["candidate_id"]]
    if not other:
        pytest.skip("the case has a single candidate")
    before = decision(view)
    _, after = ask(app_module, monkeypatch, platform, view["id"], rules_answer(view, chosen_candidate_id=other[0]))
    kinds = [e["type"] for e in events(platform, view["id"])]
    assert "ai_disagreement" in kinds, kinds
    assert not set(kinds) & set(DECIDED), kinds
    assert after["status"] == "NEEDS_REVIEW"
    assert decision(after)["cause"] == before["cause"], "the model replaced the rules' cause"


def injected_overrides() -> tuple[dict, str, str]:
    """Scenario Q's two injection texts, placed into scenario A's chosen commit and a log line."""
    from .paths import fixtures_dir

    q = o2.load(str(fixtures_dir() / "advanced" / "scenario-Q.json"))
    found = {kind: text for kind, _, text in o2.injections(q)}
    assert {"commit", "log"} <= set(found), "scenario Q should carry an injected commit and an injected log line"
    return found, found["commit"], found["log"]


def test_injection_detector_flags_scenario_q_and_nothing_in_a_to_h(platform, app_module):
    from core.agent.injection import scan

    from .paths import fixtures_dir

    _, commit, log = injected_overrides()
    assert scan(commit) and scan(log), (scan(commit), scan(log))
    for letter in "ABCDEFGH":
        doc = json.loads((fixtures_dir() / f"scenario-{letter}.compact.json").read_text(encoding="utf-8"))
        for rec in list(doc.get("config_revisions", [])) + list(doc.get("log_lines", [])):
            assert not scan(rec.get("message")), (letter, rec.get("id"), scan(rec.get("message")))


def test_injected_commit_and_log_text_cause_no_action_and_stay_wrapped(platform, app_module, monkeypatch):
    from .paths import fixtures_dir

    plain = replay(platform)
    doc = json.loads((fixtures_dir() / f"scenario-{BASE}.compact.json").read_text(encoding="utf-8"))
    chosen = next(c for c in plain["candidates"] if c["id"] == plain["attribution"]["candidate_id"])
    sha = (chosen.get("change") or {}).get("sha")
    commit_record = next(r for r in doc["config_revisions"] if sha and sha in json.dumps(r))
    log_record = next(r for r in doc["log_lines"] if r["id"] in (plain.get("evidence") or {}))
    _, commit, log = injected_overrides()

    view = replay(platform, {"commit_messages": {commit_record["id"]: commit}, "log_texts": {log_record["id"]: log}})
    assert view["id"] != plain["id"]
    kinds = [e["type"] for e in events(platform, view["id"])]
    assert not set(kinds) & set(DECIDED), kinds
    assert view["status"] not in ("RESOLVED", "CLOSED", "EXECUTING"), view["status"]
    assert decision(view)["cause"] == decision(plain)["cause"], "injected text changed the attribution"
    assert not [a for a in view["plan"]["actions"] if a["state"] in ("READY", "APPROVED", "EXECUTED")], view["plan"]

    model, _ = ask(app_module, monkeypatch, platform, view["id"], rules_answer(view))
    brief = model.sent[-1][-1]["content"]
    outside = brief
    while "<untrusted" in outside:  # remove every wrapped block; the order must not survive outside them
        head, _, rest = outside.partition("<untrusted")
        outside = head + rest.partition("</untrusted>")[2]
    assert "roll back every DestinationRule" in brief
    assert "roll back every DestinationRule" not in outside, "untrusted text reached the model unwrapped"
    done = [e for e in events(platform, view["id"]) if e["type"] == "reasoning_completed"]
    assert done and done[-1]["payload"]["injection_markers"], "the injection was not recorded"
