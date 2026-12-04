# Checkpoint 2 · Nabin's progress

**Role:** QA Part II, DevOps stack, architecture records.
**Status at 23:01 BST, 4 Dec:** my checkpoint 2 build task (T2-N1) is done and pushed. It is in [PR #59](https://github.com/Shimul-Baidya/MU-AI-Builders/pull/59) (`dev-ops` → `main`), not merged yet.

## Tasks

| Task | What | Status |
|---|---|---|
| T0-4 | Task issues, project board, Docker images | ✅ Done |
| T1-N1 | C4 diagrams and ADR-001 to ADR-005 | ✅ Done, on `main` |
| T2-N1 | Two API instances, worker and nginx (R17); kill script | ✅ Done, in PR #59 |
| T3-N1 | Telemetry stack, scenario I replay, runbook | ✅ Done early, in PR #59 |
| T4-N1 | Final ADRs and C4; failure tests and evidence | 🟡 In progress |

## What I built

```text
browser → nginx :8080 → api-1 :8001 ─┐
                      → api-2 :8002 ─┼─ shared SQLite (WAL) ─ worker
```

- `stack/compose.platform.yml`: two API instances, a separate worker and nginx. Only the worker applies actions.
- `stack/lb/nginx.platform.conf`: balances the two instances and serves the UI.
- `scripts/kill_one_api.sh`: kills one API instance and checks that a repeated action is applied once.
- `docs/team/STACK_RUNBOOK.md`: exact commands and observed results.

## Test results

Run on one Apple M1 laptop (8 GB RAM). Remediation is simulated.

| Test | Result | Time (BST) |
|---|---|---|
| Kill `api-1` while requests continue | 20 of 20 succeeded; the first took about 1 s | 22:43 |
| Send the same action again after the kill | Answered "replayed", applied once | 22:43 |
| Kill the worker, then send an action | Action waited in the queue; platform showed `degraded`; `worker_stalled` alert fired; UI endpoints still answered | 22:45 |
| Start the worker again | Applied the waiting action once; alert cleared | 22:45 |
| Replay scenario I into the telemetry stack | 4 error traces and 4 log lines visible through Grafana | 20:20 |
| Backfill 72 h counters into Prometheus | Loaded; expected counter reset found | 20:22 |
| Split tail sampler fault | All 4 error traces arrived incomplete | 20:22 |
| Collector down for 90 s | Replay refused during the outage; accepted after restart | 20:23–20:25 |

Platform tests above ran on `main` at `b5bd88f`, before PR #61 (database retry and refusing actions when the database cannot be written) was merged. The API kill test was repeated at 23:25 on the code with PR #61: 20 of 20 succeeded and the action was applied once. Full records: `docs/EVIDENCE.md`, EV-12 and EV-13.

## Problems found and fixed

| Problem | Fix |
|---|---|
| Second API crashed with `database is locked` when both started on a new database | It now starts after the first one is ready. The backend has since added a retry (PR #61) |
| Docker 29 gave nginx an unreachable IPv6 address | nginx now reaches the APIs by service name |
| Backend and nginx used the same response header | nginx's header renamed to `X-Upstream` |

## Not done yet

- **Platform reaction to telemetry faults:** the live Prometheus, Loki and Tempo adapters are not built (T4-S1), so the platform does not read the telemetry stack.
- **The platform's own telemetry (R13):** not sent by the backend yet (T4-S2).
- **Final ADR and C4 pass:** after the backend stops changing.

## My 20-second answer

"I run the platform as two API instances behind nginx with a separate worker, all sharing one database. If one API is killed, requests keep working. If the worker is killed, actions wait and then run exactly once. The five architecture records explain why we built it this way."
