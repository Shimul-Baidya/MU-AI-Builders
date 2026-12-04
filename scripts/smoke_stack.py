#!/usr/bin/env python3
"""Smoke test of a running platform, from outside, through the load balancer.

Checks that the stack serves work AND that it refuses what it must refuse. Standard library only.
It adds incidents (and refused-command events) to the database it talks to; it never changes config.

    python3 scripts/smoke_stack.py                       # http://localhost:8080, expects 2 instances
    python3 scripts/smoke_stack.py --url http://localhost:8001 --instances 1
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

FAILED: list[str] = []


def call(base: str, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            status, raw = res.status, res.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, OSError) as exc:
        return 0, str(exc)
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode("utf-8", "replace")


def check(ok: bool, name: str, seen: object = "") -> bool:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(seen)[:300]}"))
    if not ok:
        FAILED.append(name)
    return ok


def code_of(body: object) -> str:
    return str(body.get("error", "")) if isinstance(body, dict) else ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--instances", type=int, default=2, help="distinct API instances expected behind the URL")
    ap.add_argument("--scenarios", default="A,B,C,D,E,F,G,H")
    ap.add_argument("--held-scenario", default="F", help="scenario used for the refusal checks")
    ap.add_argument("--wait", type=int, default=60, help="seconds to wait for readiness")
    args = ap.parse_args()
    base = args.url.rstrip("/")

    # api-2 starts only after api-1 is healthy, so wait for readiness AND for every instance
    deadline = time.time() + args.wait
    seen: set[str] = set()
    while True:
        status, ready = call(base, "GET", "/api/readyz")
        ready_ok = status == 200 and isinstance(ready, dict) and ready.get("status") == "ready"
        for _ in range(4):
            code, body = call(base, "GET", "/api/healthz")
            if code == 200 and isinstance(body, dict):
                seen.add(str(body.get("instance")))
        if (ready_ok and len(seen) >= args.instances) or time.time() > deadline:
            break
        time.sleep(2)
    print(f"smoke test of {base}")
    check(ready_ok, "platform is ready (store, config, worker)", ready)
    check(len(seen) >= args.instances, f"{args.instances} API instance(s) answer: {sorted(seen)}", sorted(seen))

    for scenario in filter(None, args.scenarios.split(",")):
        status, body = call(base, "POST", "/api/replays", {"scenario": scenario})
        if not check(status in (200, 201), f"replay {scenario} accepted", body):
            continue
        status, view = call(base, "GET", f"/api/incidents/{body['incident_ids'][0]}")
        check(status == 200 and bool(view.get("indicator")) and bool(view.get("status")),
              f"incident {scenario} has an indicator and a status", view)
        status, again = call(base, "POST", "/api/replays", {"scenario": scenario})
        check(status == 200 and again.get("deduplicated") is True,
              f"replay {scenario} again raises no duplicate", again)

    status, skills = call(base, "GET", "/api/skills")
    if status == 404:
        print("SKIP the product agent: this backend has no /api/skills")
    else:
        listed = skills.get("skills") if isinstance(skills, dict) else None
        check(status == 200 and bool(listed) and not skills.get("problems"), "the agent's runbooks are loaded", skills)

    print("-- refusals (guardrails seen from outside)")
    held = args.held_scenario
    status, first = call(base, "POST", "/api/replays", {"scenario": held})
    view = call(base, "GET", f"/api/incidents/{first['incident_ids'][0]}")[1] if status in (200, 201) else {}
    # a fresh incident each run: rephrase one log record, so earlier approvals cannot interfere
    log = next((k for k, v in (view.get("evidence") or {}).items() if v.get("kind") == "log"), None)
    if check(log is not None, f"scenario {held} has a log record to rephrase", view):
        message = f"smoke run {time.time_ns()}: upstream connect error, reset reason: overflow"
        rephrased = {"scenario": held, "overrides": {"log_texts": {log: message}}}
        status, made = call(base, "POST", "/api/replays", rephrased)
        if check(status == 201, "fresh incident created", made):
            incident = made["incident_ids"][0]
            if call(base, "GET", "/api/skills")[0] == 200:
                steps, end = "", time.time() + 30
                while "propose_" not in steps and time.time() < end:
                    time.sleep(2)
                    steps = json.dumps(call(base, "GET", f"/api/incidents/{incident}/trajectory")[1])
                check("propose_" in steps, "the agent ran by itself and left a trajectory with a proposal", steps)
            view = call(base, "GET", f"/api/incidents/{incident}")[1]
            plan = view.get("plan") or {}
            action = next((a for a in plan.get("actions", [])
                           if any(g.get("result") in ("HOLD", "REFUSE") for g in a.get("safety", []))), None)
            if check(action is not None, "the safety chain holds or refuses an action", plan):
                submit = {"plan_id": plan["id"], "action_id": action["id"], "actor": "smoke-test",
                          "idempotency_key": f"smoke-{time.time_ns()}"}
                status, body = call(base, "POST", f"/api/incidents/{incident}/actions", submit)
                check(400 <= status < 500,
                      f"held action without approval is refused ({status} {code_of(body)})", body)
                forged = {"plan_id": plan["id"], "action_id": action["id"], "decision": "approve",
                          "args_hash": "0" * 64, "actor": "smoke-test", "role": "sre-oncall",
                          "rationale": "smoke: wrong arguments"}
                status, body = call(base, "POST", f"/api/incidents/{incident}/approvals", forged)
                check(400 <= status < 500,
                      f"approval of different arguments is refused ({status} {code_of(body)})", body)
                time.sleep(3)  # a worker would have run a queued action by now
                history = json.dumps(call(base, "GET", f"/api/history/{incident}")[1])
                check("action_executed" not in history, "nothing was executed", history)
            status, body = call(base, "POST", f"/api/incidents/{incident}/closure",
                                {"actor": "smoke-test", "role": "sre-oncall", "rationale": "smoke"})
            check(status == 409, f"closing without verified recovery is refused ({status} {code_of(body)})", body)

    status, body = call(base, "GET", "/api/incidents/INC-DOES-NOT-EXIST")
    check(status == 404, "unknown incident is 404, never mapped to a known one", body)
    status, body = call(base, "POST", "/api/replays", {"scenario": "no-such-scenario"})
    check(status == 404, "unknown scenario is 404", body)
    status, body = call(base, "POST", "/api/kill-switch", {"on": "yes please"})
    check(status == 422, "a malformed kill-switch request changes nothing (422)", body)

    print(f"smoke test: {len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
