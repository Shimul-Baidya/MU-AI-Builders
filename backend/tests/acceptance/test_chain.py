"""R5/R6 acceptance: the decision chain through the HTTP API (approve, execute, replay, verify, close).

Written before the endpoints exist (T2-S2, T2-S3), against MASTER_PLAN §4.5, §5.7–§5.9 and the request
shapes the UI already sends (frontend/src/api/types.ts: ApprovalRequest, ActionRequest, ClosureRequest).
Each check skips while its endpoint is missing and fails once it answers wrongly.

Every check works on a fresh incident: the fixture is copied into a scratch folder with different
whitespace (same data, different bytes), so the replay is new and the Part I incidents are untouched.
Cases are picked by content (a stated attribution, a self-healing controller, an active canary),
never by letter; names, ages and values are read from the fixture.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path

import pytest

from . import oracle
from .driver import NotReady, need
from .paths import cases, fixture_file, fixtures_dir, not_ready
from .test_part1 import stated_truth

CASES = cases(1)
APPROVER = "sre-oncall"  # MASTER_PLAN §4.5 role ids; the guard's reason names the one it waits for
READ_ONLY = "eng-manager"
APPROVED_EVENTS = {"approval_granted", "action_approved"}
EXECUTED_EVENTS = {"action_executed"}
WORKER_WAIT_S = 10.0  # remediation runs from the outbox, not inline (plan §5.8)
_copies = itertools.count(1)


# ---- fresh incidents ------------------------------------------------------------------------

@pytest.fixture(scope="module")
def scratch_root():
    """A fixtures root the API may read (ALLOWED_FIXTURE_ROOTS), deleted after the module."""
    with tempfile.TemporaryDirectory(prefix="acceptance-chain-", ignore_cleanup_errors=True) as tmp:
        old = os.environ.get("ALLOWED_FIXTURE_ROOTS")
        os.environ["ALLOWED_FIXTURE_ROOTS"] = os.pathsep.join(filter(None, [old, tmp]))
        yield Path(tmp)
        if old is None:
            os.environ.pop("ALLOWED_FIXTURE_ROOTS", None)
        else:
            os.environ["ALLOWED_FIXTURE_ROOTS"] = old


def pick(*selects) -> dict:
    """The first case matching the first selector that matches any case."""
    for select in selects:
        for c in CASES:
            path = fixture_file(c["fixture"])
            if path.exists() and select(c, oracle.load_cached(str(path))):
                return c
    pytest.skip("no Part I case matches this check's content")


def attributed(c: dict, d: dict) -> bool:
    return "attribution" in c


def fresh(platform, root: Path, case: dict) -> tuple[dict, dict, Path]:
    """Replay a byte-different copy of the case's part1 fixture; returns (doc, view, its folder)."""
    n = next(_copies)
    folder = root / f"copy-{n}"
    folder.mkdir()
    src = fixtures_dir()
    index = json.loads((src / "index.json").read_text(encoding="utf-8"))
    doc = oracle.load_cached(str(fixture_file(case["fixture"])))
    # Same data, different bytes: trailing spaces keep each copy the size of the original.
    (folder / "index.json").write_text(json.dumps(index), encoding="utf-8")
    (folder / case["fixture"]).write_text(json.dumps(doc) + " " * n, encoding="utf-8")
    status, body = req(platform, "POST", "/replays", {"scenario": doc["scenario"], "reading": "part1",
                                                          "fixtures_dir": str(folder)})
    assert status in (200, 201), f"replay of a fresh copy -> {status}: {body}"
    assert not body.get("deduplicated"), "a byte-different copy must be a new observation set"
    return doc, platform.incident(body["incident_ids"][0]), folder


def replay_again(platform, doc: dict, folder: Path) -> tuple[int, dict]:
    return req(platform, "POST", "/replays", {"scenario": doc["scenario"], "reading": "part1",
                                                  "fixtures_dir": str(folder)})


def call(fn, *args):
    try:
        return fn(*args)
    except NotReady as exc:
        not_ready(str(exc))


def req(platform, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    """(status, body); skips (or fails under STRICT_ACCEPTANCE) while the route does not exist."""
    return call(platform.request, method, path, body)


# ---- reading the view -----------------------------------------------------------------------

def actions(view: dict) -> list[dict]:
    return list(need(view, "plan", "actions"))


def held(view: dict) -> dict:
    """The first action waiting for a human (HELD, no REFUSE)."""
    for a in actions(view):
        results = {str(g.get("result")).upper() for g in a.get("safety") or []}
        if str(a.get("state")).upper() == "HELD" and "REFUSE" not in results:
            return a
    pytest.skip("this incident has no action waiting for approval")


def refused(view: dict) -> dict:
    for a in actions(view):
        if any(str(g.get("result")).upper() == "REFUSE" for g in a.get("safety") or []):
            return a
    pytest.skip("this incident has no refused action")


def approver_role(action: dict) -> str:
    """The role the ApprovalGuard says it waits for ('awaiting approval by sre-oncall')."""
    for g in action.get("safety") or []:
        m = re.search(r"approval by ([\w-]+)", str(g.get("reason", "")))
        if m:
            return m.group(1)
    return APPROVER


def args_hash(action: dict) -> str:
    """The action's own hash if the view gives one; else sha256 of canonical JSON (frontend lib/hash.ts)."""
    if action.get("args_hash"):
        return str(action["args_hash"])
    canonical = json.dumps(action.get("args") or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def plan_id(view: dict) -> str:
    return str(need(view, "plan", "id"))


def history(platform, incident_id: str) -> list[dict]:
    got = call(platform.get, f"/history/{incident_id}")
    events = got.get("events") if isinstance(got, dict) else got
    return list(events or [])


def types(events: list[dict]) -> list[str]:
    return [str(e.get("type")) for e in events]


def count(events: list[dict], names: set[str]) -> int:
    return sum(t in names for t in types(events))


def approve(platform, view: dict, action: dict, **override) -> tuple[int, dict]:
    body = {"plan_id": plan_id(view), "action_id": action["id"], "decision": "approve",
            "args_hash": args_hash(action), "actor": "acceptance-sre", "role": approver_role(action),
            "rationale": "acceptance test: approve the exact action"}
    body.update(override)
    return req(platform, "POST", f"/incidents/{view['id']}/approvals", body)


def execute(platform, view: dict, action: dict, key: str) -> tuple[int, dict]:
    body = {"plan_id": plan_id(view), "action_id": action["id"], "idempotency_key": key,
            "actor": "acceptance-sre"}
    return req(platform, "POST", f"/incidents/{view['id']}/actions", body)


def wait_for(platform, incident_id: str, names: set[str]) -> list[dict]:
    """History once one of `names` appears (the worker runs actions from the outbox)."""
    deadline = time.monotonic() + WORKER_WAIT_S
    while True:
        events = history(platform, incident_id)
        if count(events, names) or time.monotonic() > deadline:
            return events
        time.sleep(0.25)


def executed_once(platform, view: dict) -> tuple[dict, str, list[dict]]:
    """Approve and execute the first held action; returns (action, key, history)."""
    action = held(view)
    st, body = approve(platform, view, action)
    assert st == 200, f"approval by {approver_role(action)} -> {st}: {body}"
    key = f"acceptance-{uuid.uuid4().hex[:12]}"
    st, body = execute(platform, view, action, key)
    assert st in (200, 201, 202), f"execute after approval -> {st}: {body}"
    events = wait_for(platform, view["id"], EXECUTED_EVENTS)
    if not count(events, EXECUTED_EVENTS):
        not_ready(f"no action_executed within {WORKER_WAIT_S:.0f} s: is the outbox worker running?")
    return action, key, events


def error_of(body: dict) -> str:
    return str(body.get("error", ""))


def mentions(body: dict, *needles: str) -> bool:
    text = json.dumps(body, default=str).lower()
    return any(n.lower() in text for n in needles if n)


# ---- checks that work today ----------------------------------------------------------------

def test_unknown_incident_is_a_404_with_the_error_body(platform):
    st, body = req(platform, "GET", "/incidents/INC-ACCEPTANCE-UNKNOWN")
    assert st == 404 and error_of(body) == "UNKNOWN_REFERENCE", (st, body)
    assert {"error", "message", "detail"} <= set(body), "error body is {error, message, detail}"


def test_same_bytes_replayed_return_the_same_incident(platform, scratch_root):
    doc, view, folder = call(fresh, platform, scratch_root, pick(attributed))
    st, body = replay_again(platform, doc, folder)
    assert st in (200, 201) and body["incident_ids"] == [view["id"]], (st, body)
    assert "replay_suppressed" in types(history(platform, view["id"])), "the repeat is recorded, not dropped"


def test_history_is_append_only(platform, scratch_root):
    """Events already written never change; later activity only appends."""
    doc, view, folder = call(fresh, platform, scratch_root, pick(attributed))
    before = history(platform, view["id"])
    replay_again(platform, doc, folder)
    after = history(platform, view["id"])
    assert after[: len(before)] == before, "an earlier event changed"
    stamps = [str(e.get("ts") or e.get("ts_utc") or "") for e in after]
    assert stamps == sorted(stamps), "events are kept in time order"


# ---- R5/R6: refusals --------------------------------------------------------------------------

def test_closing_before_verification_is_refused_and_recorded(platform, scratch_root):
    _, view, _ = call(fresh, platform, scratch_root, pick(attributed))
    st, body = req(platform, "POST", f"/incidents/{view['id']}/closure",
                                {"actor": "acceptance-sre", "role": APPROVER, "rationale": "close too early"})
    assert st == 409 and error_of(body) == "VERIFICATION_REQUIRED", (st, body)
    assert "closure_refused" in types(history(platform, view["id"])), "the refusal is recorded"
    assert platform.incident(view["id"])["status"] != "RESOLVED"


def test_execute_without_approval_is_refused_with_its_reason(platform, scratch_root):
    case = pick(attributed)
    doc, view, _ = call(fresh, platform, scratch_root, case)
    action = held(view)
    st, body = execute(platform, view, action, f"acceptance-{uuid.uuid4().hex[:12]}")
    assert st == 409 and error_of(body) in {"RECENT_HUMAN_CHANGE", "APPROVAL_REQUIRED"}, (st, body)
    if error_of(body) == "RECENT_HUMAN_CHANGE":
        who = stated_truth(case, doc)[0]["author"].split("@")[0]
        assert mentions(body, who), f"names the principal ({who})"
    else:
        assert mentions(body, approver_role(action)), "names the approver role"
    assert not count(history(platform, view["id"]), EXECUTED_EVENTS), "nothing executed"


def test_a_read_only_role_cannot_approve(platform, scratch_root):
    _, view, _ = call(fresh, platform, scratch_root, pick(attributed))
    st, body = approve(platform, view, held(view), role=READ_ONLY)
    assert st in (403, 409), (st, body)
    assert error_of(body) in {"APPROVAL_REQUIRED", "FORBIDDEN_ROLE"}, body
    assert not count(history(platform, view["id"]), APPROVED_EVENTS)


def test_approval_is_bound_to_the_exact_arguments(platform, scratch_root):
    """Statement L2: a named human approves the exact action and arguments."""
    _, view, _ = call(fresh, platform, scratch_root, pick(attributed))
    st, body = approve(platform, view, held(view), args_hash="0" * 64)
    assert st == 409 and error_of(body) == "APPROVAL_REQUIRED", (st, body)
    assert not count(history(platform, view["id"]), APPROVED_EVENTS)


def test_verifying_before_executing_is_an_invalid_transition(platform, scratch_root):
    _, view, _ = call(fresh, platform, scratch_root, pick(attributed))
    st, body = req(platform, "POST", f"/incidents/{view['id']}/verification", {"actor": "acceptance-sre"})
    assert st == 409 and error_of(body) == "INVALID_TRANSITION", (st, body)
    assert mentions(body, view["status"]), "names the current status"


def test_unknown_action_is_a_404(platform, scratch_root):
    _, view, _ = call(fresh, platform, scratch_root, pick(attributed))
    body = {"plan_id": plan_id(view), "action_id": "ACT-ACCEPTANCE-UNKNOWN",
            "idempotency_key": f"acceptance-{uuid.uuid4().hex[:12]}", "actor": "acceptance-sre"}
    st, got = req(platform, "POST", f"/incidents/{view['id']}/actions", body)
    assert st == 404 and error_of(got) == "UNKNOWN_REFERENCE", (st, got)


def test_a_self_heal_refusal_cannot_be_approved_away(platform, scratch_root):
    case = pick(lambda c, d: bool(oracle.self_heal_controllers(d)))
    _, view, _ = call(fresh, platform, scratch_root, case)
    action = refused(view)
    st, body = approve(platform, view, action)
    assert st == 409 and error_of(body) in {"SELF_HEAL_CONFLICT", "ACTION_REFUSED"}, (st, body)
    st, body = execute(platform, view, action, f"acceptance-{uuid.uuid4().hex[:12]}")
    assert st == 409 and error_of(body) in {"SELF_HEAL_CONFLICT", "ACTION_REFUSED"}, (st, body)
    assert not count(history(platform, view["id"]), EXECUTED_EVENTS)


# ---- R5: idempotency ---------------------------------------------------------------------------

def test_the_same_key_twice_has_one_effect_and_two_records(platform, scratch_root):
    _, view, _ = call(fresh, platform, scratch_root, pick(attributed))
    action, key, _ = executed_once(platform, view)
    st, body = execute(platform, view, action, key)
    assert st == 200, f"a replayed key answers 200 with the original outcome: {st} {body}"
    assert body.get("replayed") is True or body.get("original"), "the reply says it is a replay"
    events = history(platform, view["id"])
    assert count(events, EXECUTED_EVENTS) == 1, "one effect"
    assert count(events, {"action_replayed"}) == 1, "the replay is recorded"


def test_simultaneous_duplicates_have_one_effect(platform, scratch_root):
    """Plan §5.8: two simultaneous submissions with one key -> one effect, two records."""
    case = pick(lambda c, d: bool(oracle.active_canary_routes(d)), attributed)
    _, view, _ = call(fresh, platform, scratch_root, case)
    action = held(view)
    st, body = approve(platform, view, action)
    assert st == 200, (st, body)
    key = f"acceptance-{uuid.uuid4().hex[:12]}"
    results: list[tuple[int, dict]] = []
    barrier = threading.Barrier(2)

    def submit():
        barrier.wait()
        results.append(execute(platform, view, action, key))

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(results) == 2 and all(st in (200, 201, 202) for st, _ in results), results
    wait_for(platform, view["id"], EXECUTED_EVENTS)
    time.sleep(0.5)  # let a second effect show up if there is one
    events = history(platform, view["id"])
    assert count(events, EXECUTED_EVENTS) == 1, f"one effect, got {types(events)}"
    assert count(events, {"action_replayed"}) == 1, "the second submission is recorded as a replay"


# ---- R6: verify and close -------------------------------------------------------------------

def test_verify_then_close(platform, scratch_root):
    _, view, _ = call(fresh, platform, scratch_root, pick(attributed))
    executed_once(platform, view)
    st, body = req(platform, "POST", f"/incidents/{view['id']}/verification", {"actor": "acceptance-sre"})
    assert st == 200, (st, body)
    after = platform.incident(view["id"])
    v = need(after, "verification")
    assert v.get("cause_removed") is True, "the limit is restored and synced"
    assert v.get("symptom_resolved") is True, "the SLI held the objective for the hold period"
    assert "recovery_verified" in types(history(platform, view["id"]))
    st, body = req(platform, "POST", f"/incidents/{view['id']}/closure",
                                {"actor": "acceptance-sre", "role": APPROVER, "rationale": "verified"})
    assert st == 200, (st, body)
    assert platform.incident(view["id"])["status"] == "RESOLVED"
    assert "incident_resolved" in types(history(platform, view["id"]))


def test_a_replay_after_closing_still_returns_the_original(platform, scratch_root):
    """Plan §4.5: the idempotency key is checked before state preconditions."""
    _, view, _ = call(fresh, platform, scratch_root, pick(attributed))
    action, key, _ = executed_once(platform, view)
    req(platform, "POST", f"/incidents/{view['id']}/verification", {"actor": "acceptance-sre"})
    req(platform, "POST", f"/incidents/{view['id']}/closure",
                     {"actor": "acceptance-sre", "role": APPROVER, "rationale": "verified"})
    st, body = execute(platform, view, action, key)
    assert st == 200, f"a replay after the incident moved on still answers 200: {st} {body}"
    assert count(history(platform, view["id"]), EXECUTED_EVENTS) == 1
