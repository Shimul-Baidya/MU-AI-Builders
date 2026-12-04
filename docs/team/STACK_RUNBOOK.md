# Stack runbook (R7, R13, R17)

Owner: Nabin (T2-N1, T3-N1, T4-N1). Exact commands to run the platform behind the load balancer, the telemetry stack and the fault tests, plus what to record for `docs/EVIDENCE.md`. Run every command from the repo root.

**Status (4 Dec, 13:10 BST):** the files are written, but **nothing below has been run yet.** The platform files (`stack/compose.platform.yml`, `stack/platform/`, `stack/lb/nginx.platform.conf`, `scripts/kill_one_api.sh`) live on the `devops` branch until they are merged into `main`.
- The backend (T1-S2) does not exist yet, so R17 cannot run until it does.
- Nabin's laptop has 8 GB of RAM and little free disk, so the telemetry stack should run on the teammate's laptop with the most RAM.
- Fill in the "observed" lines as you go.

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
| `worker` | none | `python -m worker` |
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
for i in 1 2 3 4; do curl -s -o /dev/null -D - localhost:8080/api/healthz | grep -i x-served-by; done
# expect the answers to alternate between host.docker.internal:8001 and :8002
curl -s localhost:8001/api/readyz; echo                          # DB writable, worker heartbeat, breakers
docker compose -f stack/compose.platform.yml logs -f lb          # one line per request, with upstream=
```
Open http://localhost:8080. To use the Vite dev server instead, set `VITE_API_BASE=http://localhost:8080/api` in `frontend/.env.local` and run `npm --prefix frontend run dev`. That needs CORS for `http://localhost:5173` on the backend.

**Without Docker for the backend (lighter on RAM).** Run three terminals from `backend/` with the venv active, then nginx alone:
```bash
uvicorn app.main:app --port 8001
uvicorn app.main:app --port 8002
python -m worker
docker run --rm -p 8080:8080 \
  -v "$PWD/stack/lb/nginx.platform.conf:/etc/nginx/nginx.conf:ro" \
  -v "$PWD/frontend/dist:/usr/share/nginx/html:ro" \
  --add-host=host.docker.internal:host-gateway nginx:1.27.2-alpine
```
The kill script detects this mode by itself (`--mode host`).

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

**Assumptions about the backend** (check against T1-S2 and tell Shimul if they differ):
- The app runs from `backend/` and serves everything under `/api`, including `/api/healthz` and `/api/readyz`.
- It reads `DATABASE_URL`. The compose file sets the absolute `sqlite:////app/data/platform.db`.
- It finds `config/` and `fixtures/` one level above `backend/`, as in the repo.
- If any of these change, edit `stack/compose.platform.yml` only.

## 3. R17 kill test (T2-N1 done-when, and T4-N1 evidence)

R17 asks: "One API instance killed mid-incident: the balancer stops routing to it within its health-check interval, the UI keeps working, and a replayed action is still applied once."

1. Platform up (section 2). Inject an incident in the Scenario Lab, for example B, and get it to an action that is approved or allowed to run. Note the incident, plan and action IDs.
2. Keep the UI open on http://localhost:8080 in a browser.
3. Run:
   ```bash
   INCIDENT_ID=<id> PLAN_ID=<plan> ACTION_ID=<action> bash scripts/kill_one_api.sh --restore | tee /tmp/r17.log
   # without the replay part:   bash scripts/kill_one_api.sh --restore
   ```

**Expected:**
- step 3: `:8001 /api/healthz now 000` (the instance is gone);
- step 4: `20 ok, 0 failed`. The first probe's `served_by` may list both instances (tried 8001, served by 8002); the rest show only 8002;
- step 5: the replay returns `200` with the original result, and the history shows `action_executed=1 action_replayed=1`;
- step 6: after restore and the 10 s `fail_timeout`, both instances serve again;
- the UI keeps refreshing throughout, with no "API unreachable" or mock badge.

**How failover works.** nginx open source only has passive health checks. The first request after the kill gets "connection refused" from 8001. nginx immediately retries it on 8002 and stops sending to 8001 for 10 s (`max_fails=1 fail_timeout=10s`). Then one live request tries 8001 again, and is retried on 8002 if 8001 is still down. A POST that never reached 8001 is safe to retry. One that did reach it is not re-sent by nginx, and the idempotency key covers any manual retry.

Observed: _(paste the script's summary block here and into EVIDENCE.md)_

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
Expect UO increases near the end of the window and one reset on pod `payments-api-…-x4k2p`. The scrape-gap points are missing on purpose. To see this in Grafana, add a Prometheus data source with URL `http://host.docker.internal:9091`.

Observed: _(screenshots or query results with timestamps)_

## 5. R7 pipeline faults (T4-N1)

Run each with the platform's live adapters switched on (Config page or `config/adapters.yaml`) and note what the platform shows.

| Fault | Command | The platform should |
|---|---|---|
| Split tail sampler | `docker compose -f stack/docker-compose.yml -f stack/faults/docker-compose.faults.yml up -d` then `python3 tools/replay_otlp.py --variant http2 --shift-to-now --split` | Detect partial traces: report orphans and gaps, not "no problem" |
| Collector outage 90 s | `bash stack/faults/collector_outage.sh 90` while an incident is open | Show a labelled degraded mode, stay up, catch up afterwards without double-counting (dedupe by span ID and log hash) |
| Dropped exemplars | nothing to do: Prometheus runs without `--enable-feature=exemplar-storage` | Say "exemplar join unavailable" instead of silently dropping the join |
| Broken traceparent | already in scenario I | Use the orphan CLIENT span as evidence ("ledger never received these requests") |

Stop the extra Collector afterwards with `docker compose -f stack/docker-compose.yml -f stack/faults/docker-compose.faults.yml down` (add `-v` to wipe Prometheus data).

Observed: _(one line per fault: time BST, what the UI showed, screenshot name)_

## 6. The platform's own telemetry (R13)

`stack/compose.platform.yml` sets `OTEL_EXPORTER_OTLP_ENDPOINT=http://host.docker.internal:4318`, `OTEL_SERVICE_NAME` and `service.instance.id` (api-1, api-2, worker-1). When the telemetry stack is up, the platform's spans, metrics and logs go to the same Collector. Prometheus then scrapes them from the Collector's `:8889` exporter, so `stack/prometheus.yml` needs no change. In Tempo, `{resource.service.name="cha-bagan-api"}` shows our own spans, one per pipeline stage, tool call and LLM call (T4-S2). For uvicorn on the host, export the same variables with `localhost` instead of `host.docker.internal`.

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
| Machine slows down | The telemetry stack needs 6–8 GB. Run it only on the laptop with the most RAM. The fixture adapters need no stack at all. |
