# Frontend progress (Ziad)

Branch: `frontend` (merged into `main` only by PR at checkpoints). Issues: label `ziad`, #1–#10.
Visual rules: `docs/FRONTEND_DESIGN.md`. API contract: MASTER_PLAN §4.5 / §6.1.

_Last updated: 4 Dec 18:20 BST. CP2 work is on branch `frontend-cp2` until CP1 is over, then merged into `frontend`._

## Run it

```bash
cd frontend
npm install
npm run dev            # http://localhost:5173
```
- API base: `VITE_API_BASE` (default `http://localhost:8001/api`). Copy `frontend/.env.example` to `frontend/.env.local` to change it.
- If the API is unreachable, the UI falls back to typed mocks (scenarios A, B, F, G) and shows a yellow **API unreachable** banner. `VITE_USE_MOCKS=true` forces mocks.
- `/dev/components`: visual QA page with every component.

## Status by task

| Task | Issue | Status |
|---|---|---|
| T0-3 Shell, tokens, typed API client | #1 | ✅ Done |
| T0-6 Gemini key + Ollama backup | #2 | ✅ Gemini verified (`gemini-3.5-flash`, JSON ~5.5 s; fallback `gemini-3.5-flash-lite` ~0.8 s). ⚠️ Ollama backup does **not** run on Ziad's Mac: Ollama 0.40.x needs macOS 14, this Mac is 13.4.1 (model `qwen2.5:7b-instruct` loads, then crashes with Metal `GGML_ASSERT(buf_dst) failed`, also with `num_gpu: 0`). Run the backup on the backend machine (macOS 14+/Linux) instead; the rules fallback still covers an LLM outage |
| T1-Z1 S1 Overview, S2 Observe, S4 Config recompute | #3 | ✅ Verified on the live API (`origin/backend` b0eaed9): A 142× FIRING, B 4,080 removed → 7× no page, objective 99.9 → 99 makes A 14.2× not firing |
| T1-Z2 S3 Scenario Lab | #4 | ✅ Done |
| T2-Z1 S2 full chain (approve, execute, verify, close, history) | #5 | 🟡 UI built and working end to end on mocks (A, B, E, F, G, H). Live: history works; approve/execute/verify/close wait for the backend endpoints (T2-S2), and the UI shows `NOT_IMPLEMENTED` until then |
| T2-Z2 Role gating + 409 toasts | #6 | 🟡 Gating and error toasts done; to re-check against the real 409s |
| T3-Z1 Trajectory, autonomy, Saga timeline | #7 | Later |
| T3-Z2 SLO Lab charts (72 h) | #8 | Later |
| T4-Z1 Platform, Learn, polish | #9 | 🟡 Platform, Services and Changes pages live on the real API (`frontend-cp2`). Learn waits for `/calibration` |
| T4-Z2 Demo script | #10 | Draft exists for CP1 |

## Added for CP2 (branch `frontend-cp2`)

- Incident page: 8-stage pipeline stepper (where the chain stopped and why), blast-radius path users → affected services → cause with source counters.
- Top bar: DEGRADED (from `/readyz`), LLM FALLBACK · RULES (when `/platform/status` reasoning.active ≠ configured), READ-ONLY for Eng manager. Sardar notes say RULES FALLBACK when the model is down.
- Eng manager: read-only banner plus an error-budget-by-incident panel on Overview.
- `READY` actions (every guard passed) are treated as the next decision: G shows "roll_back refused by SelfHealOwnershipGuard; alternative open_revert_pr allowed".
- New pages on real endpoints: **Changes** (`/revisions`, linked to the incidents that blamed each change), **Platform** (`/readyz`, `/platform/status`, `/config/agent`: autonomy per action, budgets, tool allowlist), **Services** (edge-path lanes, where errors are seen vs where the cause is).

## What works now (on mocks)

- **Overview `/`**: KPI strip, services table, burn alerts, active incidents.
- **Incident `/incidents/:id`**: *Three decisions* panel (D1 burning? · D2 broken thing? · D3 auto-fix?), root cause with field diff + commit times, investigation (chosen + ruled out), D1 impact (exclusion waterfall, burn ladder, budget), blast radius, next decision with the 8-guard safety chain.
- **Scenario Lab `/lab`**: scenario A–R + part1/corrected → `POST /replays` → opens the incident. Optional commit/log text overrides.
- **Configuration `/config`**: edit objective / window / reading / exclusions / ladder factors → save → before → after recompute table.

Verified numbers (statement / MASTER_PLAN §7): A 14.2% → 142× FIRING; B canary 4,080 removed → 0.7% → 7× no page; objective 99.9 → 99 makes A 14.2× not firing (SEV-1 → SEV-2); corrected reading A long 11.8×, projected fire 02:06:05 BST.

## What the backend must provide (for Shimul)

Already OK on `origin/backend`: CORS, `GET/PUT /config/slo`, `POST /replays`, `GET /incidents(/{id})`, `GET /history/{id}`, `/services`.

Still needed for T2-Z1 (the UI already sends these bodies):
- `POST /incidents/{id}/attribution` `{decision, ruled_out[], actor, role, rationale?, object_kind?, object_name?, field?, previous_value?, current_value?, change_event?}`
- `POST /incidents/{id}/approvals` `{plan_id, action_id, decision, args_hash, actor, role, rationale}`. `args_hash` = sha256 hex of `json.dumps(args, sort_keys=True, separators=(",", ":"))`, or put `args_hash` on each action and the UI sends it back verbatim.
- `POST /incidents/{id}/actions` `{plan_id, action_id, idempotency_key, actor}`. The key is deterministic (`{incident}:{plan}:{action}:{hash12}`), so a double submit must replay with 200 + `{replayed: true, original}`.
- `POST /incidents/{id}/verification` `{actor}` and `POST /incidents/{id}/closure` `{actor, role, rationale}`.
- Role names the UI sends: `sre-oncall`, `platform-engineer`, `service-owner`, `eng-manager`. Requests also carry `x-actor` / `x-role` headers.
- History events: an `actor_type` (human / agent / system) would be cleaner. For now the UI treats `cha-bagan-ops` as a system actor.
- Note: `PUT /config/slo` rewrites `config/slo.yaml` without its comments. Don't save config from the UI on `main` unless that's intended.

## Not done yet / known gaps

- Plan **Edit** is disabled until T3-Z1.
- Services, Changes, Agent Activity, SLO Lab, Platform and Learn pages show a "scheduled in T-x" placeholder. Audit History is live.
- Early frontend commits (`2657a7f..5a39baf`) are on `main` from before the branch rule; all later work is on `frontend` only.
