"""HTTP API (driving adapter) and wiring. All routes live under /api (MASTER_PLAN 4.5, 6.1).

Run:  cd backend && .venv/bin/uvicorn app.main:app --port 8001
Errors use one body shape: {"error": CODE, "message": text, "detail": {...}}.
"""

from __future__ import annotations

import json
import os
import socket
import uuid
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
from adapters.store.sqlite import SqliteStore, db_path_from_env
from core import lifecycle
from core.model import Bundle
from core.pipeline import run
from core.slo.exclusions import ConfigError, rules_from_config
from core.timeutil import duration_seconds

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = Path(os.environ.get("CONFIG_DIR") or REPO_ROOT / "config")
FIXTURES_DIR = Path(os.environ.get("FIXTURES_DIR") or REPO_ROOT / "fixtures")
READINGS = ("part1", "corrected")
JsonBody = Annotated[dict, Body(...)]
INSTANCE = os.environ.get("INSTANCE_ID") or socket.gethostname()
VERSION = "0.1.0-cp1"


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        self.status, self.error, self.message, self.detail = status, error, message, detail or {}


config = YamlConfig(CONFIG_DIR)
store = SqliteStore(db_path_from_env(REPO_ROOT / "data" / "ops.db"))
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


def view_of(incident_id: str) -> dict[str, Any]:
    row = store.incident(incident_id)
    if row is None:
        raise ApiError(404, "UNKNOWN_REFERENCE", f"incident {incident_id} does not exist",
                       {"incident_id": incident_id})
    bundle = bundle_for(row["observation_set_id"])
    result = run(bundle, config.load("slo"), config.load("agent"), row["reading"], reasoner())
    events = store.stream(incident_id)
    view = result.view
    view.update({"id": incident_id, "created_at": row["created_at"], "observation_set_id": row["observation_set_id"],
                 "status": lifecycle.fold(events) or view["status"], "history_count": len(events)})
    return view


# ---- routes -----------------------------------------------------------------------------
api = APIRouter(prefix="/api")


@api.get("/healthz")
def healthz():
    return {"status": "ok", "instance": INSTANCE}


@api.get("/readyz")
def readyz():
    try:
        store.ping()
        config.load("slo")
    except Exception as exc:  # readiness reports the failure instead of raising
        raise ApiError(503, "NOT_READY", f"dependency unavailable: {exc}") from exc
    return {"status": "ready", "instance": INSTANCE}


@api.get("/platform/status")
def platform_status():
    slo = config.load("slo")
    return {"instance": INSTANCE, "version": VERSION, "api": "ok", "store": {"adapter": store.name, "ok": store.ping()},
            "reasoning": {"configured": (config.load("agent").get("reasoning") or {}).get("adapter", "rules"),
                          "active": reasoner().name},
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


# ---- app --------------------------------------------------------------------------------
app = FastAPI(title="CHA-BAGAN OPS AI", version=VERSION)
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(ApiError)
def api_error(_: Request, exc: ApiError):
    return JSONResponse({"error": exc.error, "message": exc.message, "detail": exc.detail}, status_code=exc.status)


@app.exception_handler(RequestValidationError)
def validation_error(_: Request, exc: RequestValidationError):
    return JSONResponse({"error": "VALIDATION_ERROR", "message": "request body is invalid",
                         "detail": {"errors": exc.errors()}}, status_code=422)


@app.exception_handler(lifecycle.InvalidTransition)
def invalid_transition(_: Request, exc: lifecycle.InvalidTransition):
    return JSONResponse({"error": "INVALID_TRANSITION", "message": str(exc),
                         "detail": {"from": exc.current, "to": exc.target}}, status_code=409)


app.include_router(api)
