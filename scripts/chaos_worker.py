#!/usr/bin/env python3
"""Chaos test (R17, 14A): kill the worker, send an approved action, bring the worker back.

Expected: while the worker is down the action only queues and the platform says "degraded"; when it
returns the action is applied exactly once; sending it again is answered as a replay. Needs the compose
stack (stack/compose.platform.yml). Remediation is simulated. The worker is restarted even on failure.

    python3 scripts/chaos_worker.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from smoke_stack import FAILED, call, check  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://localhost:8080"
SCENARIO = "F"  # any scenario whose plan holds an action for a human approval


def compose(*args: str) -> None:
    subprocess.run(["docker", "compose", "-f", str(ROOT / "stack" / "compose.platform.yml"), *args],
                   check=True, capture_output=True, timeout=120)


def wait_for(probe, seconds: int) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if probe():
            return True
        time.sleep(2)
    return False


def ready_status() -> str:
    body = call(BASE, "GET", "/api/readyz")[1]
    return str(body.get("status")) if isinstance(body, dict) else ""


def count(incident: str, event: str) -> int:
    return json.dumps(call(BASE, "GET", f"/api/history/{incident}")[1]).count(f'"{event}"')


def fresh_incident() -> tuple[str, dict]:
    first = call(BASE, "POST", "/api/replays", {"scenario": SCENARIO})[1]
    view = call(BASE, "GET", f"/api/incidents/{first['incident_ids'][0]}")[1]
    log = next(k for k, v in view["evidence"].items() if v.get("kind") == "log")
    message = f"chaos run {time.time_ns()}: upstream connect error, reset reason: overflow"
    made = call(BASE, "POST", "/api/replays", {"scenario": SCENARIO, "overrides": {"log_texts": {log: message}}})[1]
    incident = made["incident_ids"][0]
    return incident, call(BASE, "GET", f"/api/incidents/{incident}")[1]


def main() -> int:
    print(f"worker chaos test   {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
    if not check(wait_for(lambda: ready_status() == "ready", 60), "platform ready before the test", ready_status()):
        return 1
    incident, view = fresh_incident()
    plan = view["plan"]
    action = next(a for a in plan["actions"] if any(g.get("result") == "HOLD" for g in a.get("safety", [])))
    role = next((g["approver_role"] for g in action["safety"] if g.get("approver_role")), "sre-oncall")
    submit = {"plan_id": plan["id"], "action_id": action["id"], "actor": "chaos-test",
              "idempotency_key": f"chaos-{time.time_ns()}"}
    try:
        compose("kill", "-s", "SIGKILL", "worker")
        print(f"      worker killed; incident {incident}, action {action['id']}")
        approval = {"plan_id": plan["id"], "action_id": action["id"], "decision": "approve",
                    "args_hash": action["args_hash"], "actor": "chaos-test", "role": role,
                    "rationale": "chaos test, simulated cluster"}
        status, body = call(BASE, "POST", f"/api/incidents/{incident}/approvals", approval)
        check(status in (200, 201), f"approval accepted while the worker is down ({status})", body)
        status, body = call(BASE, "POST", f"/api/incidents/{incident}/actions", submit)
        check(status in (200, 202), f"action accepted ({status})", body)
        check(wait_for(lambda: ready_status() == "degraded", 60), "readiness says degraded", ready_status())
        check(count(incident, "action_executed") == 0, "nothing applied while the worker is down")
    finally:
        compose("start", "worker")
        print("      worker started")
    check(wait_for(lambda: count(incident, "action_executed") >= 1, 90), "queued action applied after restart")
    time.sleep(5)
    status, body = call(BASE, "POST", f"/api/incidents/{incident}/actions", submit)
    check(status == 200, f"same key again is answered, not re-run ({status})", body)
    time.sleep(3)
    executed, replayed = count(incident, "action_executed"), count(incident, "action_replayed")
    check(executed == 1 and replayed == 1, f"history: executed={executed} replayed={replayed}")
    check(wait_for(lambda: ready_status() == "ready", 60), "platform ready again", ready_status())
    print(f"worker chaos test: {len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
