# Stack runbook (R7, R13, R17)

Owner: Nabin (T2-N1, T3-N1, T4-N1). Exact commands to run the platform behind the load balancer, the telemetry stack and the fault tests, plus what to record for `docs/EVIDENCE.md`. Run every command from the repo root.

**Status (4 Dec, 23:25 BST): sections 2 to 5 were run on Nabin's laptop** (Apple M1, 8 GB RAM, Docker Desktop 29.6.1). The latest kill test was on `dev-ops` `0cc026b` (backend with PR #61): 20 of 20 ok, replay applied once. The results are in the "Observed" lines below and in `docs/EVIDENCE.md` (EV-12, EV-13). Both stacks together used under 400 MB of memory. The platform files (`stack/compose.platform.yml`, `stack/platform/`, `stack/lb/nginx.platform.conf`, `scripts/kill_one_api.sh`) are on the `dev-ops` branch, in PR #59.
- **Update (5 Dec, 08:25 BST):** live query adapters and the platform's own telemetry are built (EV-20). The live adapters answer `GET /api/telemetry` only; incidents are still analysed from the replayed window, so the platform's reaction to the R7 faults is limited to reporting a backend that cannot answer.

| Section | Requirement | Files |
|---|---|---|
| [1. Before you start](#1-before-you-start) | | |
| [2. Platform behind the load balancer](#2-platform-behind-the-load-balancer-r17-t2-n1) | R17, 14A | `stack/compose.platform.yml`, `stack/platform/Dockerfile`, `stack/lb/nginx.platform.conf` |
| [3. R17 kill test](#3-r17-kill-test-t2-n1-done-when-and-t4-n1-evidence) | R17 | `scripts/kill_one_api.sh` |
| [4. Telemetry stack and replay](#4-telemetry-stack-and-scenario-i-replay-r7-t3-n1) | R7, R9 | `stack/docker-compose.yml` (organisers) |
| [5. R7 pipeline faults](#5-r7-pipeline-faults-t4-n1) | R7 | `stack/faults/*` (organisers) |
| [6. Platform telemetry into the stack](#6-the-platforms-own-telemetry-r13) | R13 | env vars in `stack/compose.platform.yml` |
| [7. Evidence template](#7-what-to-paste-into-docsevidencemd) | 14D | |
| [8. Troubleshooting](#8-troubleshooting) | | |

---

## 1. Before you start

- **Docker Desktop** running, with at least **8 GB** of memory in Settings → Resources if you run the telemetry stack; the platform stack alone is light. Python 3.11 and Node 22.
- **Free ports:** 8080, 8001, 8002 (platform); 4317, 4318, 8889, 9090, 3100, 3200, 3000 (telemetry).
- **Pull the images on good Wi-Fi** (T0-4). The telemetry images are several GB in total:
  ```bash
  docker compose -f stack/docker-compose.yml pull
  docker pull nginx:1.27.2-alpine
  docker pull python:3.11-slim
  ```
- **`.env`:** copy `.env.example` to `.env` and put the LLM key in it. Never commit it. The compose file loads it if it exists.

## 2. Platform behind the load balancer (R17, T2-N1)

What runs:

| Service | Port | Command inside the image |
|---|---|---|
| `api-1` | 8001 | `uvicorn app.main:app --host 0.0.0.0 --port 8001` (in `/app/backend`) |
| `api-2` | 8002 | same, port 8002 |
| `worker` | none | `python -m worker.run` (the only process that applies actions: `DISPATCH_INLINE=0` on the API instances) |
| `lb` | 8080 | nginx 1.27.2 with `stack/lb/nginx.platform.conf` |

All three backend processes share the SQLite file on the named volume `platform-data` (`/app/data/platform.db`). `config/` is mounted into the containers, so a `PUT /config/slo` from either instance changes the same files on your laptop.

**Start:**
```bash
# Optional: build the UI so nginx serves it on :8080 (same origin, no CORS needed)
VITE_API_BASE=/api npm --prefix frontend run build

docker compose -f stack/compose.platform.yml up -d --build
docker compose -f stack/compose.platform.yml ps        # api-1 and api-2 should be "healthy"
```

**Check:**
```bash
curl -s localhost:8080/healthz                                   # "lb ok": the balancer itself
for i in 1 2 3 4; do curl -s localhost:8080/api/healthz; echo; done
# expect {"status":"ok","instance":"api-1"} and "api-2" in turn. The backend's X-Served-By header
# names the instance; nginx's X-Upstream header shows the address it used, e.g. 172.22.0.2:8001.
curl -s localhost:8001/api/readyz; echo                          # "ready", checks: store, config, worker, llm
curl -s localhost:8080/api/platform/status; echo                 # worker heartbeat, outbox queue, alerts
docker compose -f stack/compose.platform.yml logs -f lb          # one line per request, with upstream=
```
Open http://localhost:8080. The UI must show live data, not the "mock" source badge: the frontend falls back to mock data when the API is unreachable (`frontend/src/api/client.ts`). To use the Vite dev server instead, set `VITE_API_BASE=http://localhost:8080/api` in `frontend/.env.local` and run `npm --prefix frontend run dev`. The backend allows any origin by default (`CORS_ORIGINS`, default `*`).

**Without Docker for the backend (lighter on RAM).** Run three terminals from `backend/` with the venv active, then nginx alone:
```bash
DISPATCH_INLINE=0 uvicorn app.main:app --port 8001
DISPATCH_INLINE=0 uvicorn app.main:app --port 8002
python -m worker.run
docker run --rm -p 8080:8080 \
  -v "$PWD/stack/lb/nginx.platform.conf:/etc/nginx/nginx.conf:ro" \
  -v "$PWD/frontend/dist:/usr/share/nginx/html:ro" \
  --add-host=api-1:host-gateway --add-host=api-2:host-gateway nginx:1.27.2-alpine
```
The kill script detects this mode by itself (`--mode host`). This mode has not been run. On Docker Desktop, `host-gateway` may also add an unreachable IPv6 address. nginx should then log `Network unreachable` for that address and use the IPv4 one, because `proxy_next_upstream_tries 0` lets it try every address.

**Rolling release (14A, optional demo).** Rebuild and restart one instance at a time. The balancer keeps serving from the other:
```bash
docker compose -f stack/compose.platform.yml up -d --build --no-deps api-1   # wait until healthy
docker compose -f stack/compose.platform.yml up -d --no-deps api-2
```

**Reset and stop:**
```bash
docker compose -f stack/compose.platform.yml down        # stop; keeps the database
docker compose -f stack/compose.platform.yml down -v     # stop AND delete the database and sim repo
```

**What the compose file relies on in the backend** (checked against `backend/app/main.py` and `backend/adapters/store/sqlite.py` on `main`, 4 Dec 18:30 BST):
- The app runs from `backend/` and serves everything under `/api`, including `/api/healthz` and `/api/readyz`.
- It reads `DATABASE_URL` (or `DB_PATH`). The compose file sets the absolute `sqlite:////app/data/platform.db`.
- It finds `config/` and `fixtures/` one level above `backend/` (`CONFIG_DIR` and `FIXTURES_DIR` override this). Both are mounted from the repo, so a `PUT /config/slo` and fixtures regenerated with a new seed are seen without a rebuild.
- `INSTANCE_ID` names the instance in `/api/healthz` and `/api/platform/status` (`api-1`, `api-2`).
- `/api/readyz` today checks that the store answers and the config loads. The worker heartbeat and breaker states are planned (T2-S2, T4-S2).
- If any of these change, edit `stack/compose.platform.yml` only.

## 3. R17 kill test (T2-N1 done-when, and T4-N1 evidence)

R17 asks: "One API instance killed mid-incident: the balancer stops routing to it within its health-check interval, the UI keeps working, and a replayed action is still applied once."

1. Platform up (section 2). Inject an incident in the Scenario Lab, for example B, and get it to an action that is approved or allowed to run. Note the incident, plan and action IDs. The action endpoint comes with T2-S2. Until then, skip the IDs and run the kill test without the replay part.
2. Keep the UI open on http://localhost:8080 in a browser.
3. Run:
   ```bash
   INCIDENT_ID=<id> PLAN_ID=<plan> ACTION_ID=<action> bash scripts/kill_one_api.sh --restore | tee /tmp/r17.log
   # without the replay part:   bash scripts/kill_one_api.sh --restore
   ```

**Expected:**
- step 3: `:8001 /api/healthz now 000` (the instance is gone);
- step 4: `20 ok, 0 failed`. The first probe takes about 1 s and its `via=` lists both addresses (tried :8001, served by :8002); the rest show `served_by=api-2`;
- step 5: the replay returns `200` with the original result, and the history shows `action_executed=1 action_replayed=1`;
- step 6: after restore and the 10 s `fail_timeout`, both instances serve again;
- the UI keeps refreshing throughout, with no "API unreachable" or mock badge.

**How failover works.** nginx open source only has passive health checks. In compose, nginx reaches the instances by their container IPs. After a kill, the first request's connection to `api-1` gets no answer, so nginx gives up after the 1 s `proxy_connect_timeout`. It retries that request on `api-2` and stops sending to `api-1` for 10 s (`max_fails=1 fail_timeout=10s`). Then one live request tries `api-1` again, and is retried on `api-2` if `api-1` is still down. A POST that never reached `api-1` is safe to retry. One that did reach it is not re-sent by nginx, and the idempotency key covers any manual retry.

**Observed (4 Dec, 22:43 BST, `main` `b5bd88f`, separate worker, with the replay part; EV-12):**
```
[1] before the kill
    :8002 /api/readyz       200 served_by=api-2
    body: {"status":"ready","instance":"api-2","checks":{"store":"ok","config":"ok","worker":"ok","llm":"closed"}}
[2] first action submission through the balancer   2026-12-04T16:43:39Z (22:43:39 BST)
    POST http://localhost:8080/api/incidents/INC-B4A8190A/actions  key=r17-20261204164339
    -> 202 served_by=api-2 time=0.077374s
[3] killing api-1   2026-12-04T16:43:41Z (22:43:41 BST)
    :8001 /api/healthz now  000 served_by=n/a time=0.000312s   (expect 000 = refused)
[4] probing the balancer 20 times   2026-12-04T16:43:42Z (22:43:42 BST)
     1  200 served_by=api-2 time=1.018811s
     2  200 served_by=api-2 time=0.006584s
     …  (probes 3–20: 200, served_by=api-2, 3–18 ms)
    result: 20 ok, 0 failed out of 20   (expect 0 failed)
[5] replaying the same action (same key) after the kill   2026-12-04T16:43:54Z (22:43:54 BST)
    -> 200 served_by=api-2 time=0.123001s   (expect 200 and the original result)
    body: {"replayed":true,"original":{"plan_id":"PLAN-1","action_id":"ACT-1","action":"roll_back",…}}
    history of INC-B4A8190A: action_executed=1 action_replayed=1   (expect 1 and 1)
[6] restoring api-1   2026-12-04T16:43:56Z (22:43:56 BST)
    200 served_by=api-2 / api-2 / api-1 / api-2
```
The history shows `action_executed` by `worker@worker-1`: the worker applied the action, and the API instances only queued it. In this run nginx still used the old header name, so `via=` is missing above.

Earlier runs:
- 21:14–21:16 BST on the `backend` branch (`80c21af`, dispatch inside the API instances): same result, also when the killed instance was the one that had run the action.
- 20:19 BST on `8f6df5d`, with no action endpoint yet: 20 ok, 0 failed.

**Killing the worker (22:45 BST, `b5bd88f`; EV-12).** Approve an action first, as below, then:
```bash
docker compose -f stack/compose.platform.yml kill -s SIGKILL worker
curl -s -X POST localhost:8080/api/incidents/<INC-ID>/actions -H 'content-type: application/json' \
  -d '{"plan_id":"PLAN-1","action_id":"ACT-1","idempotency_key":"worker-kill-1","actor":"you"}'   # 202, queued
sleep 20; curl -s localhost:8080/api/readyz; curl -s localhost:8080/api/platform/status
docker compose -f stack/compose.platform.yml start worker
```
Observed:
- the action was accepted (202) and stayed queued (`pending` 1, oldest 20.1 s); nothing executed;
- `/api/readyz` said `"degraded"` with `"worker":"stale"`, and the `worker_stalled` alert fired;
- the UI and `GET /api/incidents` kept answering 200;
- the same key sent again: 200 `replayed`;
- once the worker was started, it applied the action once within 1 s. The alert cleared, and readiness was `ready` again.

Preparing the action by hand (what the UI's Approve button sends):
```bash
curl -s -X POST localhost:8080/api/replays -H 'content-type: application/json' -d '{"scenario":"A"}'
curl -s localhost:8080/api/incidents/<INC-ID>        # plan.id, plan.actions[0].id and .args_hash
curl -s -X POST localhost:8080/api/incidents/<INC-ID>/approvals -H 'content-type: application/json' \
  -d '{"plan_id":"PLAN-1","action_id":"ACT-1","decision":"approve","args_hash":"<hash>","actor":"you","role":"sre-oncall"}'
INCIDENT_ID=<INC-ID> PLAN_ID=PLAN-1 ACTION_ID=ACT-1 bash scripts/kill_one_api.sh --restore
```
A scenario can be injected only once per data file (the replay is deduplicated). For a second run, use another scenario, or reset the database with `docker compose -f stack/compose.platform.yml down -v`.

## 3b. Smoke test, worker chaos test and gates

With the platform stack running:

```bash
python3 scripts/smoke_stack.py        # serves A–H and refuses unsafe commands; ends "smoke test: 0 failed"
python3 scripts/chaos_worker.py       # kills the worker, queues an approved action, expects it applied once
bash scripts/preflight.sh             # every quality gate; --quick skips the new seed and UI build
```

Both tests add incidents to the running database, so run them before resetting for a demo. Results: `docs/EVIDENCE.md` EV-17. CI runs the same scripts (`.github/workflows/ci.yml`).

**Before any demo:** `POST /autonomy` and the kill switch rewrite `config/agent.yaml`, which the stack mounts from your checkout. Follow `.claude/skills/demo-reset` and check autonomy is L1 and the kill switch is off.

**Another compose project name:** export `COMPOSE_PROJECT_NAME` before running the kill or chaos scripts, or they will not find the containers.

## 4. Telemetry stack and scenario I replay (R7, T3-N1)

```bash
docker compose -f stack/docker-compose.yml up -d
docker compose -f stack/docker-compose.yml ps                         # 5 services up
python3 tools/replay_otlp.py I --shift-to-now                         # traces + logs into the Collector
```

| Check | Where | Query | Expect |
|---|---|---|---|
| Traces arrived | Grafana → Explore → Tempo (http://localhost:3000) | `{status=error}` | Error traces for scenario I, timestamps around now |
| Logs arrived | Grafana → Explore → Loki | `{service_name="payments-api"}` | Proxy log lines with response flags |
| Orphan span | Tempo, open a trace | the CLIENT span with no parent | The "broken propagation" trace (stack/README) |
| Collector healthy | http://localhost:9090/targets | job `otel-collector` | UP |

**72-hour counters into Prometheus (R8 long windows).** Backfill, then run a second Prometheus on the blocks. Port 9091 avoids the stack's 9090. `*.om` and `tsdb-*/` are already in `.gitignore`.
```bash
python3 tools/counters_to_openmetrics.py I > scenario-I.om
docker run --rm --user root -v "$PWD":/w --entrypoint promtool prom/prometheus:v2.54.1 \
  tsdb create-blocks-from openmetrics /w/scenario-I.om /w/tsdb-I
docker run --rm -d --name prom-backfill -p 9091:9090 --user root -v "$PWD/tsdb-I":/prometheus \
  prom/prometheus:v2.54.1 --config.file=/etc/prometheus/prometheus.yml \
  --storage.tsdb.path=/prometheus --storage.tsdb.retention.time=3650d
```
At http://localhost:9091, set the evaluation time inside the fixture window (it ends 2026-12-03 02:05 BST) and run:
```
sum(increase(istio_requests_total{response_flags="UO"}[30m]))
resets(istio_requests_total{pod!=""}[72h])
```
Expect UO increases near the end of the window and one reset on pod `payments-api-…-x4k2p`. The scrape-gap points are missing on purpose. To see this in Grafana, add a Prometheus data source with URL `http://host.docker.internal:9091`. Afterwards: `docker stop prom-backfill`, then delete `scenario-I.om` and `tsdb-I/`.

**Observed (4 Dec, 20:20–20:22 BST; EV-13):**
- Replay: the Collector answered 200 for traces and logs.
- Tempo `{status=error}`: 4 error traces, root service `payments-api`. Tempo keeps every error trace and samples 10 % of the rest, so it held 5 of the fixture's 12 traces.
- Orphan span: trace `1bacb788…` arrived with its `ledger-service` CLIENT span without a parent.
- Loki `{service_name="payments-api"}`: 4 of 4 lines ("reset reason: overflow").
- Grafana's data sources returned the same 4 traces and 4 lines. Prometheus target `otel-collector`: up.
- Backfill at 2026-12-03 02:04 BST: UO increase over 30 min = 9,200; one reset on `payments-api-7d9f8c6b5-x4k2p`.

## 5. R7 pipeline faults (T4-N1)

Run each with the platform's live adapters switched on (Config page or `config/adapters.yaml`) and note what the platform shows.

| Fault | Command | The platform should |
|---|---|---|
| Split tail sampler | `docker compose -f stack/docker-compose.yml -f stack/faults/docker-compose.faults.yml up -d` then `python3 tools/replay_otlp.py --variant http2 --shift-to-now --split` | Detect partial traces: report orphans and gaps, not "no problem" |
| Collector outage 90 s | `bash stack/faults/collector_outage.sh 90` while an incident is open | Show a labelled degraded mode, stay up, catch up afterwards without double-counting (dedupe by span ID and log hash) |
| Dropped exemplars | nothing to do: Prometheus runs without `--enable-feature=exemplar-storage` | Say "exemplar join unavailable" instead of silently dropping the join |
| Broken traceparent | already in scenario I | Use the orphan CLIENT span as evidence ("ledger never received these requests") |

Stop the extra Collector afterwards with `docker compose -f stack/docker-compose.yml -f stack/faults/docker-compose.faults.yml down` (add `-v` to wipe Prometheus data).

**Observed on the stack (4 Dec; EV-13).** The platform's reaction was not tested then; the live adapters were built on 5 Dec and have not been run against these two faults.
- **Split tail sampler (20:22 BST):** all 4 error traces of the `http2` variant arrived incomplete, 2 of 3 spans each. Without `--split`, error traces arrive complete.
- **Collector outage (20:23:31–20:25:02 BST):**
  - during it, a replay failed with `Connection refused` and Prometheus showed `otel-collector` down;
  - at 20:25:07 a replay was accepted again and the target was up;
  - Tempo's `/ready` answered 503 once during the outage; the cause was not investigated.
- **Dropped exemplars:** not checked.

## 6. The platform's own telemetry (R13)

`stack/compose.platform.yml` sets `OTEL_EXPORTER_OTLP_ENDPOINT=http://host.docker.internal:4318`, `OTEL_SERVICE_NAME` and `service.instance.id` (api-1, api-2, worker-1). When the telemetry stack is up, the platform sends a span per request and per applied action, plus request and action metrics, to the same Collector (no logs). Prometheus scrapes the metrics from the Collector (`chabagan_*`). `GET /api/platform/status` shows `own_telemetry`. An own SLO and a dead-man's switch alert are not built. For uvicorn on the host, export the same variables with `localhost` instead of `host.docker.internal`.

**Live adapters.** In `config/adapters.yaml` set `metrics_query: prometheus`, `log_query: loki`, `trace_query: tempo`, then `curl localhost:8080/api/telemetry`. Set them back to `fixtures` afterwards. The default Prometheus holds no fixture counters, so an empty metric answer there is expected (section 4 covers the backfill).

## 7. What to paste into `docs/EVIDENCE.md`

`docs/EVIDENCE.md` is Sher's file. Send Sher these blocks, or add them under the R7 and R17 headings in that file. The format is from MASTER_PLAN §10:

```
ID: EV-R17-1   Requirement: R17 (one API instance killed mid-incident)   Label: measured
Environment: <laptop, RAM>, Docker <version>, nginx 1.27.2-alpine, commit <hash>, fixtures seed <n>
Steps: section 3 of docs/team/STACK_RUNBOOK.md
Expected: no failed requests via :8080, replay applied once (action_executed=1, action_replayed=1)
Observed: <summary block from scripts/kill_one_api.sh, with timestamps>
Logs/metrics: nginx access log lines around the kill (upstream=...), /tmp/r17.log
Limitations: passive health checks only (first request after a kill takes up to 1 s); one host; SQLite single writer
```

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `port is already allocated` | Something else holds 8001, 8002 or 8080. Stop host uvicorn processes, or `lsof -nP -iTCP:8080 -sTCP:LISTEN`. |
| `:8080/` shows 404 or a blank page | The UI is not built, or was built with the wrong API base. Run `VITE_API_BASE=/api npm --prefix frontend run build`. The API still works at `:8080/api/...`. |
| Every `/api` call returns 502 | Neither instance is reachable from nginx. Check `docker compose ... ps` and `curl localhost:8001/api/healthz`. On Linux, check that `host.docker.internal` resolves (`extra_hosts` is set). |
| `database is locked` | Long transactions somewhere. All three processes must use the same volume. Never put the database on a network filesystem. |
| API container exits at start | Check `docker compose -f stack/compose.platform.yml logs api-1`. The usual cause is a backend import error or a missing `.env` value. |
| `api-2` exits with `database is locked` at `PRAGMA journal_mode=WAL` | Fixed in the backend (PR #61): rebuild the image with `up -d --build`. The compose file still starts `api-1` first, which does no harm. |
| `lb` exits with `host not found in upstream "api-1:8001"` | nginx looks the names up once, at start, and a stopped container has no name. Start `api-1` and `api-2` first, then `docker compose -f stack/compose.platform.yml up -d lb`. |
| nginx logs `Network unreachable` for an IPv6 address | You are using `host.docker.internal` (as in the organisers' `nginx.conf`). Docker 29 maps it to an IPv4 and an unreachable IPv6 address. Use `stack/lb/nginx.platform.conf`, which reaches the instances by service name. |
| `worker` exits with "No module named worker.__main__" | The command must be `python -m worker.run` (the backend has `backend/worker/run.py`, no `__main__`). |
| Actions stay "EXECUTING" and `/api/readyz` says `degraded` | The worker is down and actions are waiting in the outbox. `docker compose -f stack/compose.platform.yml start worker`; it applies each queued action once. |
| UI shows the "mock" source badge | The browser could not reach the API through :8080, so the frontend fell back to mock data. Check `curl localhost:8080/api/healthz`. |
| Machine slows down | The telemetry stack needs 6–8 GB. Run it only on the laptop with the most RAM. The fixture adapters need no stack at all. |
