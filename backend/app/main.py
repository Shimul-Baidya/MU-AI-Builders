"""HTTP API (driving adapter) and wiring. All routes live under /api (MASTER_PLAN 4.5, 6.1).

Run:  cd backend && .venv/bin/uvicorn app.main:app --port 8001
Errors use one body shape: {"error": CODE, "message": text, "detail": {...}}.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from adapters import advanced, notification, skills_md
from adapters import clock as clocks
from adapters import live as live_adapters
from adapters.change.git_log import GitChangeLog
from adapters.config_yaml import YamlConfig
from adapters.fixtures import FixtureSource, UnknownScenario, parse
from adapters.reasoning.fault import FaultReplay
from adapters.reasoning.llm_agent import LlmAgent
from adapters.reasoning.rules import RulesReasoner
from adapters.reasoning.rules_agent import RulesAgent
from adapters.remediation.git_pr import GitPrRemediation
from adapters.remediation.simulated_cluster import SimulatedCluster
from adapters.store.sqlite import SqliteStore, StoreUnavailable, db_path_from_env
from adapters.telemetry.otel import OwnTelemetry
from app.ai import Sardar, load_env
from core import commands, correlate, learn, lifecycle, notify, verify
from core.agent import injection
from core.agent import loop as agent_loop
from core.agent import skills as skill_rules
from core.model import Bundle
from core.pipeline import Result, args_hash, run
from core.slo import counters
from core.slo.exclusions import ConfigError, rules_from_config
from core.timeutil import duration_seconds

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = Path(os.environ.get("CONFIG_DIR") or REPO_ROOT / "config")
FIXTURES_DIR = Path(os.environ.get("FIXTURES_DIR") or REPO_ROOT / "fixtures")
SKILLS_DIR = Path(os.environ.get("SKILLS_DIR") or REPO_ROOT / "skills")  # the agent's runbooks (SKILL.md)
READINGS = ("part1", "corrected")
JsonBody = Annotated[dict, Body(...)]
INSTANCE = os.environ.get("INSTANCE_ID") or f"{socket.gethostname()}-{os.getpid()}"  # two instances, two names
VERSION = "1.0.0"


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        self.status, self.error, self.message, self.detail = status, error, message, detail or {}


config = YamlConfig(CONFIG_DIR)
load_env(REPO_ROOT / ".env")  # secrets only from the git-ignored .env; real environment variables win
store = SqliteStore(db_path_from_env(REPO_ROOT / "data" / "ops.db"))
cluster = SimulatedCluster(store)
own_telemetry = OwnTelemetry()
git_remediation = GitPrRemediation(cluster, Path(os.environ.get("SIM_DIR") or REPO_ROOT / "sim") / "infra-mesh")


def remediation():
    """Remediation adapter chosen by config/adapters.yaml (swap by configuration only, Section 19)."""
    selected = (config.load("adapters").get("ports") or {}).get("remediation")
    return git_remediation if selected == "git_pr" else cluster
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


def edits_from(events: list[dict]) -> dict[str, dict]:
    """action id -> the arguments of the latest human plan edit (a correction)."""
    return {e["payload"]["action_id"]: e["payload"]["after"] for e in events if e["type"] == "plan_edited"}


def analyse(incident_id: str) -> tuple[Any, Bundle, list[dict], Result]:
    row = store.incident(incident_id)
    if row is None:
        raise ApiError(404, "UNKNOWN_REFERENCE", f"incident {incident_id} does not exist",
                       {"incident_id": incident_id})
    bundle = bundle_for(row["observation_set_id"])
    events = store.stream(incident_id)
    result = run(bundle, config.load("slo"), config.load("agent"), row["reading"], reasoner(),
                 approvals=approvals_from(events), edits=edits_from(events),
                 precedents=precedents_for(incident_id, events))
    return row, bundle, events, result


def precedents_for(incident_id: str, events: list[dict]) -> list[dict]:
    """R14: operator corrections recorded on OTHER incidents before this one began. Only earlier ones, so a
    decision never changes after the fact; the original incident keeps its own history untouched."""
    began = events[0]["ts"] if events else "9999"
    return [{"incident_id": e["stream_id"], "object": e["payload"].get("object"), "field": e["payload"].get("field"),
             "actor": e["actor"], "role": e["role"], "rationale": e["payload"].get("rationale"), "ts": e["ts"]}
            for e in store.events_of(("correction_recorded",))
            if e["stream_id"] != incident_id and e["ts"] < began]


def state_of(incident_id: str, events: list[dict], result: Result) -> commands.IncidentState:
    autonomy = config.load("agent").get("autonomy") or {}
    return commands.IncidentState(incident_id, lifecycle.fold(events) or result.view["status"], events, result.plan,
                                  bool(autonomy.get("kill_switch")),
                                  result.view["indicator"]["budget"]["consumed_pct"])


def skills() -> list[dict]:
    """The runbooks the agent works under (skills/<name>/SKILL.md); unreadable ones are left out, listed as problems."""
    return [s for s in skills_md.load(SKILLS_DIR) if s.get("name") and not s.get("error")]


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
        elif e["type"] == "approval_rejected":
            by_action[aid] = {"state": "REJECTED", "rejected_at": e["ts"], "actor": p.get("actor"),
                              "role": p.get("role"), "rationale": p.get("rationale"),
                              "args_hash_rejected": p.get("args_hash")}
        elif e["type"] == "approval_granted" and by_action.get(aid, {}).get("state") == "REJECTED":
            by_action.pop(aid)  # a later approval supersedes the rejection
    runbooks = skills()
    for a in (view.get("plan") or {}).get("actions", []):
        a["skill"] = skill_rules.summary(skill_rules.for_action(runbooks, a["action"], a.get("channel")))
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
    steps = [e for e in events if e["type"] == "agent_step"]
    if steps:
        last = (steps[-1]["payload"].get("guardrails") or [{}])[-1]
        view["agent"].update({"steps": len(steps), "last_guardrail": f"{last.get('layer')}: {last.get('decision')}"})
    view["agent"]["takeover"] = takeover_of(events)
    view["agent"]["injection_flags"] = [{**e["payload"], "ts": e["ts"]} for e in events
                                        if e["type"] == "injection_flagged"]
    return view


def takeover_of(events: list[dict]) -> dict | None:
    """A human has taken the incident from the agent (R15): the agent stops at its next step."""
    last = next((e for e in reversed(events) if e["type"] in ("agent_takeover", "agent_released")), None)
    if last is None or last["type"] != "agent_takeover":
        return None
    return {"actor": last["actor"], "role": last["role"], "ts": last["ts"],
            "rationale": last["payload"].get("rationale")}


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
            "telemetry": {"adapter": "fixtures", "dir": str(FIXTURES_DIR)},
            "own_telemetry": own_telemetry.status(), "reading": slo.get("reading", "part1"),
            "incidents": len(store.incidents())}


def telemetry_probe() -> dict:
    """R7/R9: ask each telemetry port that is switched to a live adapter; a failure is a labelled gap."""
    cfg = config.load("adapters")
    ports, settings = cfg.get("ports") or {}, cfg.get("live") or {}
    end = datetime.now(timezone.utc)
    start = end - timedelta(minutes=float(settings.get("lookback_minutes", 60)))
    asks = {"metrics_query": lambda a: a.query(str(settings.get("metrics_expression", "up"))),
            "log_query": lambda a: a.query(str(settings.get("log_expression", '{service_name=~".+"}')), start, end, 20),
            "trace_query": lambda a: a.search(start, end, 20)}
    out, down = {}, []
    source = ports.get("change_event") or "fixtures"
    if source not in ("fixtures", "git"):
        raise ApiError(422, "VALIDATION_ERROR", f"change_event: unknown adapter {source!r} (fixtures | git)",
                       {"port": "change_event"})
    if source == "git":
        repo = REPO_ROOT / settings["git_repo"] if settings.get("git_repo") else git_remediation.repo
        out["change_event"] = GitChangeLog(repo).recent(start, end, 20)
        if not out["change_event"]["ok"]:
            down.append("change_event")
    else:
        out["change_event"] = {"adapter": "fixtures", "ok": True}
    for port, ask in asks.items():
        try:
            adapter = live_adapters.build(port, ports.get(port), settings)
        except ValueError as exc:
            raise ApiError(422, "VALIDATION_ERROR", str(exc), {"port": port}) from exc
        if adapter is None:
            out[port] = {"adapter": "fixtures", "ok": True}
            continue
        out[port] = ask(adapter)
        if not out[port]["ok"]:
            down.append(port)
    return {"ports": out, "mode": "degraded" if down else "ok", "gaps": down,
            "note": "live adapters answer evidence queries; incidents are analysed from the replayed window"}


@api.get("/telemetry")
def telemetry():
    return telemetry_probe()


@api.get("/incidents/{incident_id}/correlation")
def correlation(incident_id: str):
    _, bundle, _, _ = analyse(incident_id)
    return correlate.correlate(bundle)


@api.get("/incidents/{incident_id}/slo/counters")
def slo_counters(incident_id: str, method: str | None = None):
    """R8: every SLI over the incident's stored counters, evaluated with the live SLO configuration."""
    _, bundle, _, _ = analyse(incident_id)
    raw = json.loads(store.observations(store.incident(incident_id)["observation_set_id"])["raw"])
    if not advanced.is_advanced(raw):
        raise ApiError(422, "VALIDATION_ERROR", "this incident's observations hold no cumulative counters",
                       {"incident_id": incident_id})
    start, step, series = advanced.counter_window(raw)
    try:
        result = counters.evaluate(series, start, step, config.load("slo"), method)
        clock = clocks.build((config.load("adapters").get("ports") or {}).get("clock"), bundle.window_end)
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
    as_of = clock.now()
    age = (as_of - bundle.window_end).total_seconds()
    return {**result, "as_of": as_of.isoformat(), "clock": clock.name, "stale": age > max(step, 60) * 5}


@api.get("/notifications")
def notifications(limit: int = 50):
    events = [e for row in store.incidents() for e in store.stream(row["id"])]
    return notify.notices(events)[:max(0, min(limit, 200))]


_notified: dict[str, int] = {}
_started_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def send_notifications() -> int:
    """Hand each new notice to the Notification adapter, once per process; history is not re-sent."""
    try:
        channel = notification.build((config.load("adapters").get("ports") or {}).get("notification"))
    except ValueError:
        channel = notification.ConsoleNotification()
    sent = 0
    for row in store.incidents():
        events = [e for e in store.stream(row["id"])
                  if e["seq"] > _notified.get(row["id"], 0) and e["ts"].replace("Z", "+00:00") >= _started_at]
        for notice in reversed(notify.notices(events)):
            channel.send(notice)
            sent += 1
        if events:
            _notified[row["id"]] = events[-1]["seq"]
    return sent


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
    for flag in injection.scan_bundle(bundle):  # Section 20 input layer: recorded as evidence, never obeyed
        store.append(incident_id, "injection_flagged",
                     {**flag, "handling": "treated as data: nothing is done because of it; the analysis continues "
                                          "on the evidence"}, "cha-bagan-ops", "platform")
    result = run(bundle, config.load("slo"), config.load("agent"), reading, reasoner(),
                 precedents=precedents_for(incident_id, store.stream(incident_id)))
    for type_, payload in result.events:
        store.append(incident_id, type_, payload, "cha-bagan-ops", "platform")
    sardar.schedule(incident_id, lambda: (analyse(incident_id)[3].view, emergency_pattern(bundle)))
    if name := autorun_adapter():  # R15: the agent investigates every new incident by itself, read/propose only
        agent_background(incident_id, name, "sardar", "agent")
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


@api.get("/incidents/{incident_id}/pir")
def post_incident_review(incident_id: str):
    """R14: the post-incident review, built from the event stream (every line points to an event)."""
    view = view_of(incident_id)  # 404 for an unknown incident
    return learn.review(view, store.stream(incident_id))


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


def save_config(name: str, data: dict) -> None:
    """A save that cannot replace the file (Windows, #48) answers a JSON 503, never a bare 500."""
    from adapters.config_yaml import ConfigBusy

    try:
        config.save(name, data)
    except ConfigBusy as exc:
        raise ApiError(503, "CONFIG_BUSY", str(exc), {"config": name}) from exc


@api.put("/config/slo")
def put_slo(body: JsonBody, request: Request):
    validate_slo(body)
    before = config.load("slo")
    save_config("slo", body)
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
    save_config("agent", agent)
    store.append("config", "autonomy_changed", {"from": before, "to": change}, actor, "operator")
    return {"autonomy": autonomy.get("default"), "kill_switch": bool(autonomy.get("kill_switch")),
            "effective": "L0" if autonomy.get("kill_switch") else autonomy.get("default")}


@api.post("/autonomy")
def set_autonomy(body: JsonBody, request: Request):
    level = body.get("level")
    if level not in ("L0", "L1", "L2", "L3"):
        raise ApiError(422, "VALIDATION_ERROR", "level must be one of L0, L1, L2, L3", {"level": level})
    answer = _set_autonomy({"default": level}, request.headers.get("x-actor", "operator"))
    if level == "L3" and (name := autorun_adapter()):  # L3: the agent acts on open incidents, then reports
        for row in store.incidents():
            if lifecycle.fold(store.stream(row["id"])) in ("AWAITING_APPROVAL", "PLANNING"):
                agent_background(row["id"], name, "sardar", "agent")
    return answer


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


@api.post("/incidents/{incident_id}/plans/{plan_id}/edit")
def edit_plan(incident_id: str, plan_id: str, body: JsonBody, request: Request):
    """A human edits a plan action's arguments before execution; stored as a correction (plan_edited)."""
    _, _, events, result = analyse(incident_id)
    actor, role = who(body, request)
    return commit(incident_id, commands.edit_plan(state_of(incident_id, events, result), plan_id, body, actor, role,
                                                  args_hash), actor, role)


@api.post("/incidents/{incident_id}/actions")
def actions(incident_id: str, body: JsonBody, request: Request):
    actor, role = who(body, request)
    return execute_action(incident_id, body, actor, role)


def execute_action(incident_id: str, body: dict, actor: str, role: str):
    """The one execution path, for a human and for the agent at L3: idempotency, safety chain, outbox."""
    _, _, events, result = analyse(incident_id)  # 404 for an unknown incident comes first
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


# ---- the Sardar (R15, R16): bounded agent loop, trajectory, take-over --------------------------
def crew() -> LlmAgent:
    """Gemini with four role prompts; each step falls back to the rules agent, labelled, when the model can't answer."""
    tools = config.load("agent").get("tools") or {}
    allowed = [t for kind in ("read", "propose", "write") for t in tools.get(kind) or []]
    return LlmAgent(sardar.client(), sardar.breaker, sardar._slot, skills(), allowed, RulesAgent(),
                    (config.load("slo").get("safety") or {}).get("emergency_pattern"))


AGENT_ADAPTERS = {"rules": lambda: RulesAgent(), "llm": crew,
                  "fault": lambda: FaultReplay(FIXTURES_DIR / "agentic" / "llm-faults.json")}
TERMINAL = ("RESOLVED", "CLOSED")
AGENT_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent")  # bulkhead: agent runs only


def agent_settings() -> dict:
    return config.load("agent").get("agent_loop") or {}


def autorun_adapter() -> str | None:
    """The adapter that runs by itself after a replay (config agent_loop.auto_run; AGENT_AUTORUN=0 turns it off)."""
    env = os.environ.get("AGENT_AUTORUN")
    name = env if env is not None else str(agent_settings().get("auto_run") or "")
    return name if name in AGENT_ADAPTERS else None


def running_run(events: list[dict]) -> dict | None:
    """A run started and not finished, younger than the wall-clock budget (an older one died with its process)."""
    started = {e["payload"].get("run_id"): e for e in events if e["type"] == "agent_run_started"}
    for e in events:
        if e["type"] == "agent_run_finished":
            started.pop(e["payload"].get("run_id"), None)
    limit = float((config.load("agent").get("budgets") or {}).get("max_wall_clock_seconds", 300))
    now = datetime.now(timezone.utc)
    live = [e for e in started.values() if (now - datetime.fromisoformat(e["ts"].replace("Z", "+00:00"))
                                             ).total_seconds() < limit + 30]
    return {"run_id": live[-1]["payload"].get("run_id"), "since": live[-1]["ts"]} if live else None


def agent_preflight(incident_id: str, name: str, actor: str, role: str | None) -> tuple[dict, str]:
    """Checks that hold before any step: adapter, status, kill switch, take-over, one run at a time."""
    if name not in AGENT_ADAPTERS:
        raise ApiError(422, "VALIDATION_ERROR", f"adapter must be one of {sorted(AGENT_ADAPTERS)}", {"adapter": name})
    _, _, events, result = analyse(incident_id)
    view = overlay(result.view, events)
    view["id"] = incident_id
    status = lifecycle.fold(events) or view["status"]
    if status in TERMINAL:
        raise ApiError(409, "INVALID_TRANSITION", f"the incident is {status}; the agent does not run",
                       {"current_status": status})
    if (config.load("agent").get("autonomy") or {}).get("kill_switch"):
        store.append(incident_id, "agent_run_refused", {"reason": "kill switch on", "adapter": name}, actor,
                     role or "operator")
        raise ApiError(409, "KILL_SWITCH_ON", "the kill switch is on: the agent does not run", {"adapter": name})
    if (held := takeover_of(events)) is not None:
        raise ApiError(409, "AGENT_TAKEN_OVER", f"{held['actor']} has taken over this incident", held)
    if (busy := running_run(events)) is not None:
        raise ApiError(409, "AGENT_RUNNING", "the agent is already running on this incident", busy)
    return view, status


def agent_announce(incident_id: str, name: str, actor: str, role: str | None) -> str:
    """Record the start before any step, in the caller's thread, so a second run sees this one."""
    run_id = uuid.uuid4().hex[:12]
    store.append(incident_id, "agent_run_started", {"run_id": run_id, "adapter": name}, actor, role or "operator")
    return run_id


def agent_execute(incident_id: str, name: str, view: dict, status: str, actor: str, role: str | None,
                  run_id: str, pace: float = 0.0) -> dict:
    """One bounded run: steps from the adapter, five guardrail layers in core, each step an agent_step event."""
    agent_cfg = config.load("agent")
    adapter = AGENT_ADAPTERS[name]()
    if hasattr(adapter, "outputs"):
        outputs = adapter.outputs(view)
        next_output = lambda i: outputs[i - 1] if i <= len(outputs) else None  # noqa: E731
    else:  # a model that plans step by step sees the trajectory so far
        next_output = adapter.stepper(view, lambda: [e["payload"] for e in store.stream(incident_id)
                                                     if e["type"] == "agent_step"
                                                     and e["payload"].get("run_id") == run_id])

    def stopped() -> str | None:
        if (config.load("agent").get("autonomy") or {}).get("kill_switch"):
            return "kill switch on"
        held = takeover_of(store.stream(incident_id))
        return f"taken over by {held['actor']}" if held else None

    def record(step: dict) -> None:
        store.append(incident_id, "agent_step", {**step, "run_id": run_id}, "sardar", "agent")
        if pace:
            time.sleep(pace)  # demo pacing: the trajectory fills step by step and a human can stop it

    ctx = agent_loop.AgentContext(incident_id, set(view.get("evidence") or {}),
                                  (view.get("plan") or {}).get("actions") or [], agent_cfg.get("tools") or {},
                                  agent_cfg.get("budgets") or {}, stopped, time.monotonic, skills())
    try:
        out = agent_loop.run(ctx, next_output, record)
        if not out.escalate and out.proposals:
            act_within_guardrails(incident_id, out, run_id)
    except Exception as exc:  # an adapter crash ends the run, recorded; it never leaves a run open
        out = agent_loop.RunResult(stopped_reason=f"adapter error: {type(exc).__name__}", escalate=False)
    finished = {"run_id": run_id, "adapter": name, "steps": len(out.steps), "stopped_reason": out.stopped_reason,
                "proposals": out.proposals, "rejected": sum(1 for s in out.steps if s.get("rejected"))}
    store.append(incident_id, "agent_run_finished", finished, "sardar", "agent")
    now = lifecycle.fold(store.stream(incident_id)) or status
    if out.escalate and commands.can_move(now, "ESCALATED"):
        store.append(incident_id, "incident_escalated",
                     {"reason": f"the agent was stopped ({out.stopped_reason}); a human owns this now, with the "
                                "trajectory", "run_id": run_id, "status": lifecycle.transition(now, "ESCALATED")},
                     "sardar", "agent")
    return {**finished, "status": lifecycle.fold(store.stream(incident_id)) or now}


def act_within_guardrails(incident_id: str, out: agent_loop.RunResult, run_id: str) -> None:
    """L3 (Section 20): an action the agent proposed runs only if the operator's level is L3 and every
    guard passes now (idempotent, reversible, allowlisted, no recent human, no owner conflict). It goes
    through the same command path as a human (idempotency key, outbox), within the per-hour budget,
    and the agent reports what it did. Below L3, or with any HOLD, the proposal waits for a human."""
    agent_cfg = config.load("agent")
    autonomy = agent_cfg.get("autonomy") or {}
    if autonomy.get("kill_switch") or str(autonomy.get("default")) != "L3":
        return
    limit = int((agent_cfg.get("budgets") or {}).get("max_actions_per_hour", 3))
    _, _, events, result = analyse(incident_id)
    view = overlay(result.view, events)
    for p in out.proposals:
        act = next((a for a in (view.get("plan") or {}).get("actions") or [] if a["id"] == p["action_id"]), None)
        if act is None or act.get("state") != "READY":
            continue
        report = {"run_id": run_id, "action_id": act["id"], "action": act["action"], "target": act["target"]}
        hour_ago = datetime.fromtimestamp(time.time() - 3600, timezone.utc).isoformat().replace("+00:00", "Z")
        if store.count_since(("action_requested",), "sardar", hour_ago) >= limit:
            store.append(incident_id, "agent_report", {**report, "result": f"not executed: the per-hour action "
                         f"budget is used up (max_actions_per_hour={limit}); a human decides"}, "sardar", "agent")
            continue
        body = {"plan_id": view["plan"]["id"], "action_id": act["id"], "actor": "sardar",
                "idempotency_key": f"agent-{incident_id}-{act['id']}"}
        try:
            resp = execute_action(incident_id, body, "sardar", "agent")
            outcome = "executed at L3 within guardrails" if resp.status_code == 202 else "already executed (replayed)"
        except ApiError as exc:
            outcome = f"refused: {exc.error} ({exc.message})"
        store.append(incident_id, "agent_report", {**report, "result": outcome + "; verification and closure stay "
                     "with a human"}, "sardar", "agent")


def sweep_approval_timeouts(now: datetime | None = None) -> int:
    """R15: an approval request that times out escalates; it never auto-approves."""
    minutes = float((config.load("agent").get("approvals") or {}).get("timeout_minutes") or 0)
    if minutes <= 0:
        return 0
    now = now or clocks.SystemClock().now()
    escalated = 0
    for row in store.incidents():
        iid = row["id"]
        events = store.stream(iid)
        if lifecycle.fold(events) != "AWAITING_APPROVAL":
            continue
        asked = next((i for i in range(len(events) - 1, -1, -1) if events[i]["type"] == "approval_requested"), None)
        if asked is None or any(e["type"] in ("approval_granted", "approval_rejected") for e in events[asked:]):
            continue
        age = (now - datetime.fromisoformat(events[asked]["ts"].replace("Z", "+00:00"))).total_seconds()
        if age < minutes * 60:
            continue
        with store.transaction():
            if lifecycle.fold(store.stream(iid)) != "AWAITING_APPROVAL":
                continue  # another instance or the worker got there first
            store.append(iid, "incident_escalated",
                         {"reason": f"the approval request timed out after {age / 60:.1f} min "
                                    f"(approvals.timeout_minutes={minutes:g}); escalated, never auto-approved",
                          "approval_timeout": True, "status": lifecycle.transition("AWAITING_APPROVAL", "ESCALATED")},
                         "cha-bagan-ops", "platform")
        escalated += 1
    return escalated


_last_sweep = [0.0]


def housekeeping() -> None:
    """Run by the inline dispatcher and by the worker: approval timeouts, at most every 15 s."""
    if time.monotonic() - _last_sweep[0] >= 15:
        _last_sweep[0] = time.monotonic()
        sweep_approval_timeouts()
        send_notifications()


def agent_background(incident_id: str, name: str, actor: str, role: str | None) -> str | None:
    """Start a run in the agent pool. Returns the run id, or None when a precondition refuses it."""
    try:
        view, status = agent_preflight(incident_id, name, actor, role)
    except ApiError:
        return None
    run_id = agent_announce(incident_id, name, actor, role)
    pace = float(agent_settings().get("step_delay_seconds") or 0)
    AGENT_POOL.submit(agent_execute, incident_id, name, view, status, actor, role, run_id, pace)
    return run_id


@api.post("/incidents/{incident_id}/agent/run")
def agent_run(incident_id: str, request: Request, body: Annotated[dict | None, Body()] = None):
    """Run the agent. It only reads and proposes; every output passes five guardrail layers in code,
    each step is an agent_step event, and a write it proposes still needs a human.
    `background: true` answers 202 at once; the trajectory fills step by step and the kill switch
    or a take-over stops it before its next step."""
    body = body or {}
    name = str(body.get("adapter") or agent_settings().get("adapter") or "rules")
    actor, role = who(body, request)
    view, status = agent_preflight(incident_id, name, actor, role)
    run_id = agent_announce(incident_id, name, actor, role)
    if body.get("background", name == "llm"):  # a model run takes seconds per step: answer at once
        pace = float(body.get("step_delay_seconds", agent_settings().get("step_delay_seconds") or 0))
        AGENT_POOL.submit(agent_execute, incident_id, name, view, status, actor, role, run_id, min(pace, 10.0))
        return JSONResponse({"run_id": run_id, "adapter": name, "status": "running"}, status_code=202)
    return agent_execute(incident_id, name, view, status, actor, role, run_id)


@api.get("/skills")
def list_skills():
    """The agent's runbooks: what each covers, the tools it may use (least privilege), who approves."""
    tools = config.load("agent").get("tools") or {}
    allowlist = {t for kind in ("read", "propose", "write") for t in tools.get(kind) or []}
    found = skills_md.load(SKILLS_DIR)
    return {"dir": SKILLS_DIR.name,
            "skills": [{k: s.get(k) for k in ("name", "description", "applies_to", "tools", "approvers", "verify",
                                              "path")} for s in found if s.get("name")],
            "problems": skill_rules.problems([s for s in found if not s.get("error")], allowlist)
            + [f"{s['path']}: {s['error']}" for s in found if s.get("error")]}


@api.get("/skills/{name}")
def get_skill(name: str):
    skill = next((s for s in skills() if s["name"] == name), None)
    if skill is None:
        raise ApiError(404, "UNKNOWN_REFERENCE", f"no skill named {name!r}", {"skill": name})
    return skill


@api.get("/incidents/{incident_id}/trajectory")
def trajectory(incident_id: str):
    """Every agent step in order (agent_step events), replayable step by step."""
    analyse(incident_id)
    return [{**e["payload"], "ts": e["ts"], "seq": e["seq"]} for e in store.stream(incident_id)
            if e["type"] == "agent_step"]


TAKEOVER_ROLES = ("sre-oncall", "platform-engineer", "service-owner")


@api.post("/incidents/{incident_id}/agent/takeover")
def agent_takeover(incident_id: str, body: JsonBody, request: Request):
    """A human takes the incident from the agent; the agent stops at its next step."""
    analyse(incident_id)
    actor, role = who(body, request)
    rationale = str(body.get("rationale") or "").strip()
    if not rationale:
        raise ApiError(422, "VALIDATION_ERROR", "rationale is required", {"field": "rationale"})
    if role not in TAKEOVER_ROLES:
        raise ApiError(403, "FORBIDDEN_ROLE", f"role {role or '(none)'} cannot take over",
                       {"allowed_roles": list(TAKEOVER_ROLES)})
    store.append(incident_id, "agent_takeover", {"rationale": rationale}, actor, role)
    return {"takeover": takeover_of(store.stream(incident_id))}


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
            effect = remediation().apply(iid, bundle, p)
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
            own_telemetry.action_applied(p["action"])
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
            housekeeping()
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
    began = time.monotonic()
    response = await call_next(request)
    route = getattr(request.scope.get("route"), "path", "unmatched")  # the template, never raw ids
    own_telemetry.request(request.method, route, response.status_code, (time.monotonic() - began) * 1000)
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
