# Frontend progress (Ziad)

Branch: `frontend` (merged into `main` only by PR at checkpoints). Issues: label `ziad`, #1–#10.
Visual rules: `docs/FRONTEND_DESIGN.md`. API contract: MASTER_PLAN §4.5 / §6.1.

_Last updated: 4 Dec 15:10 BST (before CP1)._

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
| T1-Z1 S1 Overview, S2 Observe, S4 Config recompute | #3 | ✅ Built, verified on mocks. ⏳ Needs re-test on the live API |
| T1-Z2 S3 Scenario Lab | #4 | ✅ Done |
| T2-Z1 S2 full chain (approve, execute, verify, close, history) | #5 | Next, after CP1 |
| T2-Z2 Role gating + 409 toasts | #6 | After CP1 |
| T3-Z1 Trajectory, autonomy, Saga timeline | #7 | Later |
| T3-Z2 SLO Lab charts (72 h) | #8 | Later |
| T4-Z1 Platform, Learn, polish | #9 | Later |
| T4-Z2 Demo script | #10 | Draft exists for CP1 |

## What works now (on mocks)

- **Overview `/`**: KPI strip, services table, burn alerts, active incidents.
- **Incident `/incidents/:id`**: *Three decisions* panel (D1 burning? · D2 broken thing? · D3 auto-fix?), root cause with field diff + commit times, investigation (chosen + ruled out), D1 impact (exclusion waterfall, burn ladder, budget), blast radius, next decision with the 8-guard safety chain.
- **Scenario Lab `/lab`**: scenario A–R + part1/corrected → `POST /replays` → opens the incident. Optional commit/log text overrides.
- **Configuration `/config`**: edit objective / window / reading / exclusions / ladder factors → save → before → after recompute table.

Verified numbers (statement / MASTER_PLAN §7): A 14.2% → 142× FIRING; B canary 4,080 removed → 0.7% → 7× no page; objective 99.9 → 99 makes A 14.2× not firing (SEV-1 → SEV-2); corrected reading A long 11.8×, projected fire 02:06:05 BST.

## What the backend must provide (for Shimul)

- CORS allowing `http://localhost:5173`.
- `GET/PUT /config/slo` returning `config/slo.yaml` as JSON (`defaults.objective`, `burn_rate_ladder`, `exclusions`, `reading`).
- `POST /replays`, `GET /incidents`, `GET /incidents/{id}` in the MASTER_PLAN §6.1 shape.
- Errors as `{error, message, detail}`; `detail` may be a string or an object.

## Not done yet / known gaps

- Not yet run against the live backend (no API endpoints on `main` at 15:10; `backend/app` is empty). The UI runs on the typed mocks and says so in a banner.
- Confirm / Correct / Decline buttons are disabled until T2-Z1.
- Services, Changes, Agent Activity, Audit History, SLO Lab, Platform and Learn pages show a "scheduled in T-x" placeholder.
- Early frontend commits (`2657a7f..5a39baf`) are on `main` from before the branch rule; all later work is on `frontend` only.
