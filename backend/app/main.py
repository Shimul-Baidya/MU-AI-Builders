"""HTTP API (driving adapter) and wiring. All routes live under /api (MASTER_PLAN 4.5, 6.1).

Run:  cd backend && .venv/bin/uvicorn app.main:app --port 8001
Errors use one body shape: {"error": CODE, "message": text, "detail": {...}}.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from adapters.config_yaml import YamlConfig
from adapters.fixtures import FixtureSource, UnknownScenario, parse
from adapters.reasoning.rules import RulesReasoner
from adapters.remediation.simulated_cluster import SimulatedCluster
from adapters.store.sqlite import SqliteStore, StoreUnavailable, db_path_from_env
from app.ai import Sardar, load_env
from core import commands, lifecycle, verify
from core.model import Bundle
from core.pipeline import Result, args_hash, run
from core.slo.exclusions import ConfigError, rules_from_config
from core.timeutil import duration_seconds

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = Path(os.environ.get("CONFIG_DIR") or REPO_ROOT / "config")
FIXTURES_DIR = Path(os.environ.get("FIXTURES_DIR") or REPO_ROOT / "fixtures")
READINGS = ("part1", "corrected")
JsonBody = Annotated[dict, Body(...)]
INSTANCE = os.environ.get("INSTANCE_ID") or f"{socket.gethostname()}-{os.getpid()}"  # two instances, two names
VERSION = "0.2.0-cp2"


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        self.status, self.error, self.message, self.detail = status, error, message, detail or {}


config = YamlConfig(CONFIG_DIR)
load_env(REPO_ROOT / ".env")  # secrets only from the git-ignored .env; real environment variables win
store = SqliteStore(db_path_from_env(REPO_ROOT / "data" / "ops.db"))
cluster = SimulatedCluster(store)
sardar = Sardar(lambda: store, lambda name: config.load(name))
REASONERS = {"rules": RulesReasoner()}


def reasoner():
    """Reasoning adapter chosen by config/agent.yaml; unknown or unavailable -> rules, labelled."""
    name = str((config.load("agent").get("reasoning") or {}).get("adapter", "rules"))
    return REASONERS.get(name, REASONERS["rules"])


@lru_cache(maxsize=64)
def bundle_for(observation_id: str) -> Bundle:
    row = store.observations(observation_id)
    return parse(json.loads(row["raw"]), source=row["source"])


def allowed_fixture_root(requested: str | None) -> Path:
    """Only directories we were configured with: a client must not make us read arbitrary paths."""
    if not requested:
        return FIXTURES_DIR
    path = Path(requested).resolve()
    roots = [FIXTURES_DIR.resolve(), (REPO_ROOT / "fixtures").resolve()]
    roots += [Path(p).resolve() for p in os.environ.get("ALLOWED_FIXTURE_ROOTS", "").split(os.pathsep) if p]
    if not any(path == r or r in path.parents for r in roots) or not path.is_dir():
        raise ApiError(422, "VALIDATION_ERROR", "fixtures_dir is not an allowed fixtures directory",
                       {"fixtures_dir": requested})
    return path


def approvals_from(events: list[dict]) -> dict[str, str]:
    """action id -> args hash of the standing human approval (a later rejection withdraws it)."""
    out: dict[str, str] = {}
    for e in events:
        if e["type"] == "approval_granted":
            out[e["payload"]["action_id"]] = e["payload"]["args_hash"]
        elif e["type"] == "approval_rejected":
            out.pop(e["payload"]["action_id"], None)
    return out


def analyse(incident_id: str) -> tuple[Any, Bundle, list[dict], Result]:
    row = store.incident(incident_id)
    if row is None:
        raise ApiError(404, "UNKNOWN_REFERENCE", f"incident {incident_id} does not exist",
                       {"incident_id": incident_id})
    bundle = bundle_for(row["observation_set_id"])
    events = store.stream(incident_id)
    result = run(bundle, config.load("slo"), config.load("agent"), row["reading"], reasoner(),
                 approvals=approvals_from(events))
    return row, bundle, events, result


def state_of(incident_id: str, events: list[dict], result: Result) -> commands.IncidentState:
    autonomy = config.load("agent").get("autonomy") or {}
    return commands.IncidentState(incident_id, lifecycle.fold(events) or result.view["status"], events, result.plan,
                                  bool(autonomy.get("kill_switch")),
                                  result.view["indicator"]["budget"]["consumed_pct"])


def overlay(view: dict, events: list[dict]) -> dict:
    """Decision state from the event store on top of the recomputed analysis (Section 9: kept separate)."""
    by_action: dict[str, dict] = {}
    for e in events:
        p = e["payload"]
        aid = p.get("action_id")
        if e["type"] == "action_requested":
            by_action[aid] = {"state": "EXECUTING", "requested_at": e["ts"], "actor": p.get("actor")}
        elif e["type"] == "action_executed":
            by_action[aid] = {"state": "EXECUTED", "executed_at": e["ts"], "before": p.get("before"),
                              "after": p.get("after"), "reverted_by": p.get("reverted_by"), "actor": p.get("actor")}
    for a in (view.get("plan") or {}).get("actions", []):
        if a["id"] in by_action:
            a.update(by_action[a["id"]])
    human = next((e for e in reversed(events) if e["type"] in ("attribution_confirmed", "correction_recorded",
                                                               "attribution_declined")), None)
    if human:
        p = human["payload"]
        view["attribution"]["human"] = {"decision": p.get("decision"), "actor": p.get("actor"), "role": p.get("role"),
                                        "ts": human["ts"], "rationale": p.get("rationale"),
                                        "correction": {k: p.get(k) for k in ("object", "field", "previous_value",
                                                                             "current_value") if p.get(k)} or None}
    ver = next((e for e in reversed(events) if e["type"] in ("recovery_verified", "verification_failed")), None)
    if ver:
        view["verification"] = {**ver["payload"], "verified_at": ver["ts"]}
    view["saga"] = [{**e["payload"], "ts": e["ts"]} for e in events if e["type"] == "saga_step"]
    closure = next((e for e in reversed(events) if e["type"] == "incident_resolved"), None)
    view["closure"] = {**closure["payload"], "ts": closure["ts"]} if closure else None
    return view


def emergency_pattern(bundle: Bundle) -> str | None:
    return bundle.context.get("declared_emergency_pattern") or (config.load("slo").get("safety") or {}).get(
        "emergency_pattern")


def view_of(incident_id: str) -> dict[str, Any]:
    row, bundle, events, result = analyse(incident_id)
    view = overlay(result.view, events)
    sardar.overlay(view, events, emergency_pattern(bundle))
    view.update({"id": incident_id, "created_at": row["created_at"], "observation_set_id": row["observation_set_id"],
                 "status": lifecycle.fold(events) or view["status"], "history_count": len(events)})
    return view


# ---- routes -----------------------------------------------------------------------------
api = APIRouter(prefix="/api")


@api.get("/healthz")
def healthz():
    return {"status": "ok", "instance": INSTANCE}


def worker_cfg() -> dict:
    return config.load("agent").get("worker") or {}


def worker_health() -> dict:
    """Dispatcher heartbeats (R17): the separate worker, or the in-process one in development."""
    stale_after = float(worker_cfg().get("stale_after_seconds", 15))
    now = datetime.now(timezone.utc)
    beats = []
    for name, ts in sorted(store.heartbeats().items()):
        if not (name.startswith("worker@") or name.startswith("api-inline@")):
            continue
        age = (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds()
        beats.append({"name": name, "last_seen": ts, "age_seconds": round(age, 1), "fresh": age <= stale_after})
    inline = os.environ.get("DISPATCH_INLINE", "1") != "0"
    return {"mode": "in-process" if inline else "separate worker", "stale_after_seconds": stale_after,
            "dispatchers": beats, "healthy": any(b["fresh"] for b in beats)}


def queue_health() -> dict:
    q = store.outbox_stats()
    age = None
    if q["oldest_created_ts"]:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(
            q["oldest_created_ts"].replace("Z", "+00:00"))).total_seconds()
    return {**q, "oldest_age_seconds": round(age, 1) if age is not None else None,
            "age_alert_seconds": float(worker_cfg().get("queue_age_alert_seconds", 60))}


@api.get("/readyz")
def readyz():
    """Ready = this instance can serve: the shared store answers and accepts a write, the config loads.

    A stalled worker makes the platform 'degraded', not unready: the API keeps serving reads and
    accepting actions (they wait in the outbox), so the balancer must not take every instance out.
    """
    try:
        store.ping()
        store.beat(f"api@{INSTANCE}")  # proves the shared store is writable from this instance
        config.load("slo")
        config.load("agent")
    except Exception as exc:  # readiness reports the failure instead of raising
        raise ApiError(503, "NOT_READY", f"dependency unavailable: {exc}", {"instance": INSTANCE}) from exc
    worker, queue = worker_health(), queue_health()
    stalled = not worker["healthy"] and (queue["pending"] > 0 or os.environ.get("DISPATCH_INLINE", "1") == "0")
    return {"status": "degraded" if stalled else "ready", "instance": INSTANCE,
            "checks": {"store": "ok", "config": "ok", "worker": "ok" if worker["healthy"] else "stale",
                       "llm": sardar.status()["breaker"]}}


def platform_alerts() -> list[dict]:
    """R13 alert 2 on the platform itself: the worker stalls, or the action queue grows old."""
    w, q = worker_health(), queue_health()
    alerts = []
    if not w["healthy"] and (q["pending"] or w["mode"] == "separate worker"):
        alerts.append({"name": "worker_stalled", "firing": True,
                       "condition": f"no dispatcher heartbeat within {w['stale_after_seconds']:g} s",
                       "recovery": "a dispatcher heartbeat is fresh again"})
    if q["oldest_age_seconds"] is not None and q["oldest_age_seconds"] > q["age_alert_seconds"]:
        alerts.append({"name": "action_queue_age", "firing": True,
                       "condition": f"oldest queued action older than {q['age_alert_seconds']:g} s "
                                    f"(now {q['oldest_age_seconds']:g} s)",
                       "recovery": "the queue drains below the threshold"})
    return alerts


@api.get("/platform/status")
def platform_status():
    slo = config.load("slo")
    return {"instance": INSTANCE, "version": VERSION, "api": "ok", "store": {"adapter": store.name, "ok": store.ping()},
            "reasoning": sardar.status(), "worker": worker_health(), "queue": queue_health(),
            "actions": store.count_events(("action_requested", "action_executed", "action_refused",
                                           "action_replayed", "recovery_verified", "verification_failed")),
            "alerts": platform_alerts(),
            "telemetry": {"adapter": "fixtures", "dir": str(FIXTURES_DIR)}, "reading": slo.get("reading", "part1"),
            "incidents": len(store.incidents())}


@api.post("/replays", status_code=201)
def replay(body: JsonBody):
    scenario = body.get("scenario")
    reading = body.get("reading") or config.load("slo").get("reading", "part1")
    if not scenario:
        raise ApiError(422, "VALIDATION_ERROR", "scenario is required", {"field": "scenario"})
    if reading not in READINGS:
        raise ApiError(422, "VALIDATION_ERROR", f"reading must be one of {READINGS}", {"reading": reading})
    source = FixtureSource(allowed_fixture_root(body.get("fixtures_dir")))
    try:
        bundle, raw = source.load(str(scenario), reading)
    except UnknownScenario as exc:
        raise ApiError(404, "UNKNOWN_REFERENCE", str(exc), {"scenario": scenario}) from exc
    if body.get("overrides"):
        raw = apply_overrides(raw, body["overrides"])
        bundle = parse(json.loads(raw), source=bundle.source + " (with overrides)")
    oid, seen = store.put_observations(bundle.scenario, reading, bundle.source, raw)
    existing = store.incidents_for(oid)
    if seen and existing:  # R5: the same observations replayed again raise no duplicate incident
        store.append(existing[0], "replay_suppressed", {"observation_set_id": oid}, "cha-bagan-ops", "platform")
        return JSONResponse({"replay_id": oid, "incident_ids": existing, "deduplicated": True}, status_code=200)
    incident_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
    store.create_incident(incident_id, oid, bundle.scenario, reading)
    store.append(incident_id, "observations_ingested",
                 {"observation_set_id": oid, "requests": len(bundle.requests), "metrics": len(bundle.metrics),
                  "logs": len(bundle.logs), "spans": len(bundle.spans), "changes": len(bundle.changes),
                  "source": "fixtures"}, "cha-bagan-ops", "platform")
    result = run(bundle, config.load("slo"), config.load("agent"), reading, reasoner())
    for type_, payload in result.events:
        store.append(incident_id, type_, payload, "cha-bagan-ops", "platform")
    sardar.schedule(incident_id, lambda: (analyse(incident_id)[3].view, emergency_pattern(bundle)))
    return {"replay_id": oid, "incident_ids": [incident_id], "deduplicated": False}


def apply_overrides(raw: bytes, overrides: dict) -> bytes:
    """Rephrase commit messages / log texts by record id. Unknown ids are refused, never guessed."""
    doc = json.loads(raw)
    for key, records, field in (("commit_messages", "config_revisions", "message"),
                                ("log_texts", "log_lines", "message")):
        wanted = overrides.get(key) or {}
        by_id = {r["id"]: r for r in doc.get(records, [])}
        unknown = sorted(set(wanted) - set(by_id))
        if unknown:
            raise ApiError(404, "UNKNOWN_REFERENCE", f"{key}: no such record", {"ids": unknown})
        for rid, text in wanted.items():
            by_id[rid][field] = str(text)
    return json.dumps(doc).encode()


@api.get("/incidents")
def incidents():
    out = []
    for row in store.incidents():
        events = store.stream(row["id"])
        first = next((e["payload"] for e in events if e["type"] == "incident_detected"), {})
        sev = next((e["payload"] for e in reversed(events) if e["type"] == "severity_changed"), {})
        out.append({"id": row["id"], "title": first.get("title"), "status": lifecycle.fold(events),
                    "severity": sev, "decision_time": first.get("decision_time"), "scenario": row["scenario"],
                    "reading": row["reading"], "created_at": row["created_at"]})
    return out


@api.get("/incidents/{incident_id}")
def incident(incident_id: str):
    return view_of(incident_id)


@api.get("/incidents/{incident_id}/history")
@api.get("/history/{incident_id}")
def history(incident_id: str):
    row = store.incident(incident_id)
    if row is None:
        raise ApiError(404, "UNKNOWN_REFERENCE", f"incident {incident_id} does not exist")
    config_events = [e for e in store.stream("config") if e["ts"] >= row["created_at"]]
    return sorted(store.stream(incident_id) + config_events, key=lambda e: e["seq"])


@api.get("/services")
def services():
    slo = config.load("slo")
    default = (slo.get("defaults") or {}).get("objective")
    overrides = slo.get("services") or {}
    known: dict[str, dict] = {}
    for oid in store.all_observation_ids():
        for s in bundle_for(oid).context.get("services", []):
            objective = (overrides.get(s["id"]) or {}).get("objective", default)
            known.setdefault(s["id"], {**s, "name": s["id"], "objective": objective})
    return sorted(known.values(), key=lambda s: s["id"])


@api.get("/revisions")
def revisions(object: str | None = None):  # noqa: A002 - the API's query parameter name
    out, seen = [], set()
    for oid in store.all_observation_ids():
        for c in bundle_for(oid).changes:
            if (object is None or c.object_ref == object) and c.id not in seen:
                seen.add(c.id)
                out.append({"id": c.id, "object": c.object_ref, "field": c.field, "old": c.previous_value,
                            "new": c.current_value, "sha": c.commit_sha, "author": c.author, "source": c.source,
                            "committed_at": c.committed_at.isoformat() if c.committed_at else None})
    if object is not None and not out:
        raise ApiError(404, "UNKNOWN_REFERENCE", f"no revisions for {object}", {"object": object})
    return out


@api.get("/config/slo")
def get_slo():
    return config.load("slo")


def validate_slo(cfg: dict) -> None:
    d = cfg.get("defaults") or {}
    objectives = [d.get("objective")] + [s.get("objective") for s in (cfg.get("services") or {}).values() if s]
    for o in objectives:
        if o is not None and not (isinstance(o, (int, float)) and 0 < o < 1):
            raise ApiError(422, "VALIDATION_ERROR", "objective must be a number between 0 and 1", {"objective": o})
    if not (isinstance(d.get("window_days", 30), (int, float)) and d.get("window_days", 30) > 0):
        raise ApiError(422, "VALIDATION_ERROR", "window_days must be positive")
    try:
        rules_from_config(cfg.get("exclusions") or [])
        for t in cfg.get("burn_rate_ladder") or []:
            duration_seconds(t["long"]), duration_seconds(t["short"]), float(t["factor"])
    except (ConfigError, KeyError, ValueError, TypeError) as exc:
        raise ApiError(422, "VALIDATION_ERROR", f"invalid SLO configuration: {exc}") from exc


@api.put("/config/slo")
def put_slo(body: JsonBody, request: Request):
    validate_slo(body)
    before = config.load("slo")
    config.save("slo", body)
    actor = request.headers.get("x-actor", "operator")
    store.append("config", "config_changed",
                 {"name": "slo", "objective": {"from": (before.get("defaults") or {}).get("objective"),
                                               "to": (body.get("defaults") or {}).get("objective")},
                  "note": "every incident view recomputes from its stored observations"}, actor, "operator")
    return body


@api.get("/config/agent")
def get_agent():
    return config.load("agent")


def _set_autonomy(change: dict, actor: str) -> dict:
    agent = config.load("agent")
    autonomy = agent.setdefault("autonomy", {})
    before = {k: autonomy.get(k) for k in change}
    autonomy.update(change)
    config.save("agent", agent)
    store.append("config", "autonomy_changed", {"from": before, "to": change}, actor, "operator")
    return {"autonomy": autonomy.get("default"), "kill_switch": bool(autonomy.get("kill_switch")),
            "effective": "L0" if autonomy.get("kill_switch") else autonomy.get("default")}


@api.post("/autonomy")
def set_autonomy(body: JsonBody, request: Request):
    level = body.get("level")
    if level not in ("L0", "L1", "L2", "L3"):
        raise ApiError(422, "VALIDATION_ERROR", "level must be one of L0, L1, L2, L3", {"level": level})
    return _set_autonomy({"default": level}, request.headers.get("x-actor", "operator"))


@api.post("/kill-switch")
def kill_switch(body: JsonBody, request: Request):
    on = body.get("on")
    if not isinstance(on, bool):
        raise ApiError(422, "VALIDATION_ERROR", "on must be true or false", {"on": on})
    return _set_autonomy({"kill_switch": on}, request.headers.get("x-actor", "operator"))

# ---- commands (R4-R6): attribution review, approvals, actions, verification, closure -------
def who(body: dict, request: Request) -> tuple[str, str]:
    actor = str(body.get("actor") or request.headers.get("x-actor") or "operator")
    role = str(body.get("role") or request.headers.get("x-role") or "")
    return actor, role


def commit(incident_id: str, outcome: commands.Outcome, actor: str, role: str, status_code: int = 200):
    """Append the outcome's events (and outbox rows) atomically; then answer or raise its error."""
    with store.transaction():
        for type_, payload in outcome.events:
            store.append(incident_id, type_, payload, actor, role or "operator")
        for msg in outcome.outbox:
            store.outbox_add(incident_id, msg["topic"], msg)
    if outcome.outbox:
        _wake.set()
    if outcome.error:
        status, code, message, detail = outcome.error
        raise ApiError(status, code, message, detail)
    return JSONResponse(outcome.result or {}, status_code=status_code)


@api.post("/incidents/{incident_id}/attribution")
def review_attribution(incident_id: str, body: JsonBody, request: Request):
    _, bundle, events, result = analyse(incident_id)
    actor, role = who(body, request)
    known = {c.object_ref for c in bundle.changes} | {f"Service/{s}" for s in bundle.known_services()}
    known |= {c["object"] for c in result.view["candidates"]}
    return commit(incident_id, commands.attribution(state_of(incident_id, events, result), body, actor, role, known),
                  actor, role)


@api.post("/incidents/{incident_id}/approvals")
def approvals(incident_id: str, body: JsonBody, request: Request):
    _, _, events, result = analyse(incident_id)
    actor, role = who(body, request)
    return commit(incident_id, commands.approve(state_of(incident_id, events, result), body, actor, role, args_hash),
                  actor, role)


@api.post("/incidents/{incident_id}/actions")
def actions(incident_id: str, body: JsonBody, request: Request):
    _, _, events, result = analyse(incident_id)  # 404 for an unknown incident comes first
    actor, role = who(body, request)
    state = state_of(incident_id, events, result)
    key = body.get("idempotency_key")
    if key:  # idempotency is checked before approval and state (statement Section 12)
        seen = store.idem_get(str(key))
        if seen:
            return commit(incident_id, commands.replayed(state, key, seen["result"], actor), actor, role)
    outcome = commands.execute(state, body, actor, role)
    if outcome.ok and outcome.outbox:
        request_hash = args_hash({k: body.get(k) for k in ("plan_id", "action_id")})
        with store.transaction():
            if not store.idem_claim(str(key), incident_id, request_hash, outcome.result or {}):
                won = False
            else:
                won = True
                for type_, payload in outcome.events:
                    store.append(incident_id, type_, payload, actor, role or "operator")
                for msg in outcome.outbox:
                    store.outbox_add(incident_id, msg["topic"], msg)
        if not won:  # a simultaneous twin won the race: one effect, two records
            seen = store.idem_get(str(key))
            return commit(incident_id, commands.replayed(state, key, seen["result"], actor), actor, role)
        _wake.set()
        return JSONResponse(outcome.result or {}, status_code=202)
    return commit(incident_id, outcome, actor, role)


@api.post("/incidents/{incident_id}/verification")
def verification(incident_id: str, request: Request, body: Annotated[dict | None, Body()] = None):
    body = body or {}
    _, bundle, events, result = analyse(incident_id)
    actor, role = who(body, request)
    state = state_of(incident_id, events, result)
    executed = next((e["payload"] for e in reversed(events) if e["type"] == "action_executed"), None)
    att = result.attribution
    if state.status != "VERIFYING" or executed is None or att is None or att.chosen is None:
        return commit(incident_id, commands._invalid(state, "VERIFYING", "verify"), actor, role)
    slo = config.load("slo")
    vcfg = slo.get("verification") or {}
    intended = executed.get("intended") or {}
    live_ok = bool(intended) and all(cluster.read(incident_id, executed["target"], f) == v
                                     for f, v in intended.items())
    ind = result.view["indicator"]
    upstream = att.chosen.object.split("/", 1)[-1] if att.chosen.object else None
    ver = verify.evaluate(mechanism=att.chosen.mechanism, signals=result.signals, upstream=upstream,
                          user_errors=ind["user_visible"]["errors"], total=ind["user_visible"]["total"],
                          objective=ind["objective"], hold_minutes=float(vcfg.get("hold_minutes", 5)),
                          live_matches_intended=live_ok, sli_before=ind["user_visible"]["sli"] or 0.0,
                          start=bundle.window_end)
    outcome = commands.verification_outcome(state, ver.as_dict(), actor, int(vcfg.get("max_remediation_attempts", 1)))
    return commit(incident_id, outcome, actor, role)


@api.post("/incidents/{incident_id}/closure")
def closure(incident_id: str, body: JsonBody, request: Request):
    _, _, events, result = analyse(incident_id)
    actor, role = who(body, request)
    return commit(incident_id, commands.close(state_of(incident_id, events, result), body, actor, role), actor, role)


@api.post("/incidents/{incident_id}/resume")
def resume(incident_id: str, request: Request, body: Annotated[dict | None, Body()] = None):
    body = body or {}
    _, _, events, result = analyse(incident_id)
    actor, role = who(body, request)
    return commit(incident_id, commands.resume(state_of(incident_id, events, result), actor, role,
                                               body.get("rationale")), actor, role)


@api.post("/incidents/{incident_id}/explain")
def explain(incident_id: str, request: Request):
    """Ask the model again (R7). Advisory: it can request a review, never change the decision."""
    _, bundle, _, result = analyse(incident_id)
    actor = request.headers.get("x-actor") or "operator"
    return sardar.explain(incident_id, result.view, emergency_pattern(bundle), actor)


@api.get("/incidents/{incident_id}/cluster")
def cluster_state(incident_id: str):
    """The simulated live configuration for this incident (labelled simulated)."""
    analyse(incident_id)
    return {"simulated": True, "objects": store.sim_all(incident_id)}


# ---- dispatcher: the outbox -> remediation adapter (in-process for dev; worker/ in compose) ---
_wake = threading.Event()


def _already_executed(iid: str, key: str | None) -> bool:
    return any(e["type"] == "action_executed" and e["payload"].get("idempotency_key") == key
               for e in store.stream(iid))


def dispatch_pending(worker: str = f"api-inline@{INSTANCE}") -> int:
    """Apply claimed outbox messages through the Remediation adapter and record the effect.

    At-least-once delivery with an effect recorded once: a message taken over from a dead worker
    (lease expired) is checked against the event store first, and the remediation itself is
    "set X to V", so applying it again changes nothing.
    """
    done = 0
    for msg in store.outbox_claim(worker, lease_seconds=float(worker_cfg().get("lease_seconds", 30))):
        p, iid = msg["payload"], msg["incident_id"]
        try:
            if _already_executed(iid, p.get("idempotency_key")):
                store.outbox_done(msg["id"])
                continue
            row = store.incident(iid)
            bundle = bundle_for(row["observation_set_id"])
            effect = cluster.apply(iid, bundle, p)
            status = lifecycle.fold(store.stream(iid))
            with store.transaction():
                if _already_executed(iid, p.get("idempotency_key")):  # a slow twin finished first
                    store.outbox_done(msg["id"])
                    continue
                for step in effect["steps"]:
                    store.append(iid, "saga_step", {**step, "action_id": p["action_id"]}, worker, "platform")
                payload = {"action_id": p["action_id"], "action": p["action"], "target": p["target"],
                           "before": effect["before"], "after": effect["after"], "intended": effect["intended"],
                           "reverted_by": effect["reverted_by"], "actor": p.get("actor"),
                           "idempotency_key": p.get("idempotency_key"), "simulated": True,
                           "dispatcher": worker, "attempt": msg["attempts"], "taken_over_from": msg["taken_over_from"]}
                if status == "EXECUTING":
                    payload["status"] = lifecycle.transition("EXECUTING", "VERIFYING")
                store.append(iid, "action_executed", payload, worker, "platform")
                store.outbox_done(msg["id"])
            done += 1
        except Exception as exc:  # leave it for a retry; never lose the message
            store.outbox_done(msg["id"], error=str(exc))
    store.beat(worker)
    return done


def _dispatch_loop() -> None:
    while True:
        _wake.wait(timeout=1.0)
        _wake.clear()
        if os.environ.get("DISPATCH_INLINE", "1") == "0":  # a separate worker owns dispatching (R17)
            continue
        try:
            dispatch_pending()
        except Exception:  # noqa: BLE001 - the loop must survive a transient store error
            pass


# ---- app --------------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(_: FastAPI):
    if os.environ.get("DISPATCH_INLINE", "1") != "0":
        threading.Thread(target=_dispatch_loop, name="outbox-dispatcher", daemon=True).start()
    yield


app = FastAPI(title="CHA-BAGAN OPS AI", version=VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def served_by(request: Request, call_next):
    response = await call_next(request)
    response.headers["x-served-by"] = INSTANCE  # shows the balancer spreading requests over instances
    return response


@app.exception_handler(ApiError)
def api_error(_: Request, exc: ApiError):
    return JSONResponse({"error": exc.error, "message": exc.message, "detail": exc.detail}, status_code=exc.status)


@app.exception_handler(StoreUnavailable)
def store_unavailable(_: Request, exc: StoreUnavailable):
    """Fail-closed (14C): a decision that cannot be recorded is not acted on."""
    return JSONResponse({"error": "STORE_UNAVAILABLE",
                         "message": f"{exc}. Fail-closed: no action was executed or queued by this request; "
                                    "retry when /api/readyz is ready.",
                         "detail": {"instance": INSTANCE}}, status_code=503, headers={"Retry-After": "5"})


@app.exception_handler(RequestValidationError)
def validation_error(_: Request, exc: RequestValidationError):
    return JSONResponse({"error": "VALIDATION_ERROR", "message": "request body is invalid",
                         "detail": {"errors": exc.errors()}}, status_code=422)


@app.exception_handler(lifecycle.InvalidTransition)
def invalid_transition(_: Request, exc: lifecycle.InvalidTransition):
    return JSONResponse({"error": "INVALID_TRANSITION", "message": str(exc),
                         "detail": {"from": exc.current, "to": exc.target}}, status_code=409)


app.include_router(api)
