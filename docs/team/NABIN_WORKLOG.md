# Nabin's work log (QA Part II, DevOps stack, ADRs)

**My tasks (MASTER_PLAN §6).** I own `stack/**`, `docs/adr/**`, `docs/c4.md`, `.github/**`, `scripts/kill_one_api.sh` and `docs/team/STACK_RUNBOOK.md`.

| Task | Slot (BST) | What | Status |
|---|---|---|---|
| T0-4 | 12:00–12:45 | GitHub Issues for every T-ID + board; pull Docker images | ✅ issues #11–#41 created 15:00; [board](https://github.com/users/mewhatever/projects/1) with all 41 issues, teammates invited 15:39. Docker image pull moved to the laptop that runs the stack |
| T1-N1 | 12:45–15:20 | `docs/c4.md` + ADR-001 to ADR-005 drafts | ✅ written 13:05 |
| T1-ALL | 15:20 | CP1 rehearsal. My part: explain D1–D3, one scenario, and the architecture docs | — |
| T2-N1 | 16:15–21:15 | Two API instances + worker + nginx (R17) and `scripts/kill_one_api.sh` | 🟡 files written; run once the T1-S2 API exists |
| T2-ALL | 21:15 | CP2 rehearsal | — |
| T3-N1 | 22:15–02:30 | Telemetry stack up, replay scenario I, Grafana check, counter backfill, runbook | 🟡 runbook written; stack not run yet (needs a laptop with more RAM) |
| nap | 00:30–02:00 | | — |
| T4-N1 | 02:30–05:45 | Finalise ADRs + C4; R7 faults and R17 kill test; results into EVIDENCE.md | — |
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

### Where my files live (CLAUDE.md branch rule, 13:02)
- `main`: `docs/c4.md`, `docs/adr/**`, `docs/team/STACK_RUNBOOK.md`, this log, the MASTER_PLAN ticks, `.github/scripts/create_task_issues.py`.
- `devops`: `stack/compose.platform.yml`, `stack/platform/**`, `stack/lb/nginx.platform.conf`, `scripts/kill_one_api.sh`. Merged into `main` by PR with a merge commit before CP2 and before the 05:45 feature freeze.

## Notes for the team
- **Shimul.** The compose file and nginx config assume:
  - the API runs from `backend/` and serves everything under `/api` (incl. `/api/healthz`, `/api/readyz`), matching `frontend/.env.example`;
  - it reads `DATABASE_URL` (compose sets `sqlite:////app/data/platform.db`);
  - it finds `config/` and `fixtures/` one level above `backend/`.
  If that changes, tell me; only `stack/compose.platform.yml` needs editing. CORS for `http://localhost:5173` is still needed for the Vite dev server, though not when the UI is served by nginx on :8080.
- **Ziad.** Build the UI with `VITE_API_BASE=/api npm --prefix frontend run build` and nginx serves it at http://localhost:8080 on the same origin as the API.
- **Sher.** R7/R17 evidence blocks for `docs/EVIDENCE.md` follow `docs/team/STACK_RUNBOOK.md` §7.

## My 20-second answer for the judges
"I own the deployment and the architecture record. R17 runs the API as two instances behind nginx with a separate worker, all sharing one SQLite file in WAL mode, so idempotency keys and the outbox are visible to both. Kill instance 1 and nginx sends the request to instance 2 instead; a replayed action is still applied once. The five ADRs explain the big choices. The two the statement asks for are: we remediate through a field-level Git PR so we never fight Argo CD's self-heal, and every guardrail is code outside the model, so a faulty or injected model output can't act."
