# Nabin's work log (QA Part II, DevOps stack, ADRs)

**My tasks (MASTER_PLAN §6).** I own `stack/**`, `docs/adr/**`, `docs/c4.md`, `.github/**`, `scripts/kill_one_api.sh` and `docs/team/STACK_RUNBOOK.md`.

| Task | Slot (BST) | What | Status |
|---|---|---|---|
| T0-4 | 12:00–12:45 | GitHub Issues for every T-ID + board; pull Docker images | ✅ issues #11–#41 created 15:00; [board](https://github.com/users/mewhatever/projects/1) with all 41 issues, teammates invited 15:39. Docker images pulled on my laptop at 20:15 |
| T1-N1 | 12:45–15:20 | `docs/c4.md` + ADR-001 to ADR-005 drafts | ✅ written 13:05 |
| T1-ALL | 15:20 | CP1 rehearsal. My part: explain D1–D3, one scenario, and the architecture docs | — |
| T2-N1 | 16:15–21:15 | Two API instances + worker + nginx (R17) and `scripts/kill_one_api.sh` | ✅ run 20:19, 21:15 and 22:44 (final, `main` `b5bd88f`, separate worker): API instance and worker kills, actions applied once (EVIDENCE EV-12) |
| T2-ALL | 21:15 | CP2 rehearsal | — |
| T3-N1 | 22:15–02:30 | Telemetry stack up, replay scenario I, Grafana check, counter backfill, runbook | ✅ run 20:20–20:22: scenario I in Tempo and Loki via Grafana, counters backfilled (EVIDENCE EV-13) |
| nap | 00:30–02:00 | | — |
| T4-N1 | 02:30–05:45 | Finalise ADRs + C4; R7 faults and R17 kill test; results into EVIDENCE.md | 🟡 R17 done (EV-12); R7 faults on the stack side (EV-13); ADRs/C4 checked against `b5bd88f`. Left: platform reaction to R7 (needs T4-S1), last ADR/C4 pass |
| check | 06:30 | Sher tests the README on my laptop | — |

## Log

### 12:45–13:10 · T0-4, T1-N1, groundwork for T2-N1 and T3-N1
- **`docs/c4.md`:**
  - C4 context and container diagrams (Mermaid);
  - hexagon component view;
  - the 8-stage pipeline with "any stage can end the chain";
  - sequence diagram of an action surviving the loss of API instance 1 (R5 + R17);
  - deployment table.
- **`docs/adr/`:** ADR-001 to ADR-005 and an index. ADR-002 (GitOps) and ADR-003 (guardrails outside the model) are the two Section 19 requires by name. Facts are checked against the fixtures:
  - G's `self_heal_backoff_seconds` and `argocd_app_sync_total{initiated_by="self-heal"}` = 6;
  - the revert-conflict commits: `a41f9c2` maxConnections, and `f3e8d21` EMERGENCY-1142 / CHG-2207 on http1MaxPendingRequests;
  - `llm-faults.json` F1 to F5.
- **R17 stack:** `stack/compose.platform.yml` validates with `docker compose config`. The kill script passes `bash -n` and runs on macOS bash 3.2. Neither has been run against a backend yet.
- **T0-4 script:** the dry run lists 31 issues (Ziad's 10 skipped). Ticked tasks (T0-1, T0-5, T1-N1) are created closed.

### 18:30 · T2-N1, T3-N1, T4-N1 checked against the merged backend (nothing run)
- **Compose file vs the API on `main`** (`backend/app/main.py`, `backend/adapters/store/sqlite.py`):
  - `/api/healthz`, `/api/readyz` and `/api/incidents` exist;
  - the SQLite file comes from `DATABASE_URL` or `DB_PATH`;
  - `config/` and `fixtures/` are found one level above `backend/`.
- **Compose changes:**
  - `INSTANCE_ID` is set (`api-1`, `api-2`, `worker-1`), so `/api/healthz` names the instance that answered;
  - `fixtures/` is now mounted read-only, so fixtures regenerated with a new seed are used without a rebuild.
- **Static checks only:**
  - `docker compose config`: OK;
  - `bash -n` on the kill script: OK;
  - the nginx config parses with `crossplane` (directive names, argument counts, contexts). The same check passes on the organisers' `nginx.conf`.
- **Still missing for R17 (T2-S2, Shimul):** the worker (`backend/worker/__main__.py`) and `POST /api/incidents/{id}/actions`. Until then the `worker` container exits at start, and the kill test runs without the replay part.
- **ADRs and C4 brought in line with the code:**
  - ADR-001 and C4 use the code's port name `ChangeEventSource`;
  - ADR-004 has a "built so far" table: append-only triggers are built; outbox, idempotency and fail-closed are not built yet;
  - ADR-005 matches `burn.py`: the `PROJECTED` state, and tiers 2–4 in the corrected reading evaluated with the clean prior;
  - the C4 deployment table marks the planned health checks.
- **Runbook:** status, readiness, CORS and the "mock" badge updated. Two new troubleshooting rows.

### 20:05–20:27 · stacks run on my laptop (T0-4, T2-N1, T3-N1, T4-N1)
- Freed disk; Docker Desktop VM has 3.8 GiB. Platform and telemetry stack together used under 400 MB.
- **T0-4:** pulled the telemetry images, `nginx:1.27.2-alpine` and `python:3.11-slim`.
- **T2-N1:** built the UI with `VITE_API_BASE=/api` and the backend image. Two bugs found and fixed in my files:
  - `api-2` crashed with `database is locked` on `PRAGMA journal_mode=WAL` when both instances opened a new database together. `api-2` and the worker now wait for `api-1` to be healthy. Shimul should also add a retry in `adapters/store/sqlite.py`.
  - Docker 29 maps `host.docker.internal` to IPv4 and an unreachable IPv6 address, so nginx had 4 upstreams and logged errors. nginx now uses the service names `api-1:8001` and `api-2:8002`. The organisers' `nginx.conf` has the same problem.
- **R17 kill test (20:19):**
  - Before: `/api/healthz` alternated between `api-1` and `api-2`, and both saw the same incidents A and B.
  - After killing `api-1`: 20/20 ok; the first request took 1 s, the rest were served by `api-2`.
  - After the restore: both serve again, nothing lost.
- **T3-N1 (20:20):**
  - Replaying scenario I gave 4 error traces in Tempo, including the parentless CLIENT span, and 4/4 log lines in Loki, all also seen through Grafana.
  - Backfill: UO 30 m = 9,200, and one reset on pod `…x4k2p`.
- **R7 faults (20:22–20:25):**
  - `--split` left all 4 error traces partial (2 of 3 spans).
  - The 90 s Collector outage refused replays and showed the target down. It recovered after the restart.
  - The platform's reaction was not tested: no live adapters yet.
- Cleaned up `prom-backfill`, `otel-collector-b`, `scenario-I.om` and `tsdb-I/`. The platform and telemetry stacks are left running.

### 21:10–21:20 · R17 kill test with the replayed action (Shimul's T2-S2/T2-S3)
- Fast-forwarded my local `dev-ops` to `main` (Sher's docs) and kept my uncommitted work. My evidence entries are now **EV-12** (R17) and **EV-13** (R7), because Sher used EV-06 to EV-11.
- Ran the platform from a clean copy of `backend` `80c21af` with Ziad's latest UI `b4a27bf`. Version 0.2.0-cp2, rules fallback (no LLM key).
- **Run 2:**
  - scenario A, `roll_back` approved as `sre-oncall`, submitted through :8080 (202, run by `api-2`);
  - killed `api-1`: 20/20 probes ok;
  - same key again: 200 `replayed`, with history `action_executed`=1 and `action_replayed`=1.
- **Run 3:** a fresh copy of A. `api-1` took and ran the action, then I killed `api-1`. The same key through :8080 went to `api-2`: 200 `replayed`, one effect.
- **For Shimul:**
  - the WAL-pragma `database is locked` race is still there;
  - `outbox_claim` has no expiry, so a row claimed by an instance that dies before applying it may never run;
  - `/api/readyz` does not report the worker heartbeat or whether the store is writable;
  - no `backend/worker/__main__.py` yet.
- Compose sets `DISPATCH_INLINE: "1"`. Switch it to `"0"` on the API instances once the worker exists.

### 22:40–22:50 · separate worker on `main` (Shimul's PR #58)
- Fast-forwarded my local `dev-ops` to `main` `b5bd88f`, keeping my uncommitted work. Sher added EV-11, so my entries are now **EV-12** (R17) and **EV-13** (R7).
- **Compose:** the worker runs `python -m worker.run` with `WORKER_ID=worker-1`, and `DISPATCH_INLINE=0` on the API instances, so only the worker applies actions.
- **nginx:** its address header is renamed `X-Upstream`, because the backend now sends its own `X-Served-By` (the instance name). The kill script prints both.
- **Kill test, API instance (22:43):**
  - 20/20 ok;
  - the action was applied by `worker@worker-1`;
  - the same key after the kill gave 200 `replayed`, so it was applied once.
- **Kill test, worker (22:45):**
  - the action stayed queued, with nothing executed;
  - readiness said `degraded` and `worker_stalled` fired, while the UI kept working;
  - the same key gave `replayed`;
  - after the restart the action was applied once, within 1 s.
- **ADR-003:** built vs not built (tool layer, budget/loop and fault adapter not built). **ADR-004:** the "built so far" table is updated. **C4:** the deployment rows are updated.
- **Still for Shimul:** the WAL-pragma retry, fail-closed refusal, the live adapters (T4-S1) and own telemetry (T4-S2).

### 23:23–23:26 · newest code (PR #61)
- All three backend processes started together on an empty database 3 times: no `database is locked`.
- `test_store_resilience.py` and `test_worker.py`: 7 passed in the backend image.
- Kill test on `0cc026b`: 20/20 ok, replay 200 `replayed`, applied once by the worker (EV-12 run 6).
- Updated the runbook, EVIDENCE and the compose comment, which still said the retry was missing.

### Where my files live (CLAUDE.md branch rule, 13:02)
- `main`: `docs/c4.md`, `docs/adr/**`, `docs/team/STACK_RUNBOOK.md`, this log, the MASTER_PLAN ticks, `.github/scripts/create_task_issues.py`.
- `dev-ops`: `stack/compose.platform.yml`, `stack/platform/**`, `stack/lb/nginx.platform.conf`, `scripts/kill_one_api.sh`. Merged into `main` by PR with a merge commit before CP2 and before the 05:45 feature freeze.

## Notes for the team
- **Shimul.** The compose file matches the API on `main` (checked 18:30). For R17 it still needs from T2-S2:
  - `backend/worker/__main__.py`, so `python -m worker` starts the worker;
  - `POST /api/incidents/{id}/actions` with `{plan_id, action_id, idempotency_key, actor}`, which the kill test replays.
  If paths or env vars change, tell me; only `stack/compose.platform.yml` needs editing.
- **Ziad.** Build the UI with `VITE_API_BASE=/api npm --prefix frontend run build` and nginx serves it at http://localhost:8080 on the same origin as the API.
- **Sher.** R7/R17 evidence blocks for `docs/EVIDENCE.md` follow `docs/team/STACK_RUNBOOK.md` §7.

## My 20-second answer for the judges
"I own the deployment and the architecture record. R17 runs the API as two instances behind nginx with a separate worker, all sharing one SQLite file in WAL mode, so idempotency keys and the outbox are visible to both. Kill instance 1 and nginx sends the request to instance 2 instead; a replayed action is still applied once. The five ADRs explain the big choices. The two the statement asks for are: we remediate through a field-level Git PR so we never fight Argo CD's self-heal, and every guardrail is code outside the model, so a faulty or injected model output can't act."

## 5 Dec 02:30–02:55 · checkpoint 3 devops work
- Preflight, secret scan, stack smoke test, worker chaos test, CI workflow, agent guardrail hook, four skills, container limits, ADR-007. Plan and results: `docs/team/CP3_NABIN.md`; evidence EV-17.
- Not done: platform reaction to R7 faults (T4-S1); CI not yet run on GitHub.
