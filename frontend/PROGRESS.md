# Frontend progress (Ziad)

Branch: `frontend` (merged into `main` only by PR at checkpoints). Issues: label `ziad`, #1–#10.
Visual rules: `docs/FRONTEND_DESIGN.md`. API contract: MASTER_PLAN §4.5 / §6.1.

_Last updated: 5 Dec 03:50 BST (final build: every frontend task T0–T4 done; see "Added for the final")._

## Run it

```bash
cd frontend
npm install
npm run dev            # http://localhost:5173
```
- API base: `VITE_API_BASE` (default `http://localhost:8001/api`). Copy `frontend/.env.example` to `frontend/.env.local` to change it.
- If the API is unreachable, the UI falls back to typed mocks (scenarios A, B, E, F, G, H) and shows a yellow **API unreachable** banner. `VITE_USE_MOCKS=true` forces mocks.
- **Simulated backend switch** (sidebar, bottom, or `?sim=1` / `?sim=0`): sends every request to the in-browser lifecycle simulator, with a purple **SIMULATED BACKEND** banner. Off by default. Use it only to show the approve → execute → replay → verify → close chain while the backend endpoints are missing, and say so. **Reset simulation** reloads A–H.
- `/dev/components`: visual QA page with every component.

## Status by task

| Task | Issue | Status |
|---|---|---|
| T0-3 Shell, tokens, typed API client | #1 | ✅ Done |
| T0-6 Gemini key + Ollama backup | #2 | ✅ Gemini live through the backend adapter: `gemini-3.5-flash-lite` about 7 s; `gemini-3.5-flash` timed out at 30 s on the free tier. Ollama dropped (does not run on macOS 13; team decision PR #52). Each teammate uses their own key, created in a **new** Google Cloud project (the free-tier limit is per project) |
| T1-Z1 S1 Overview, S2 Observe, S4 Config recompute | #3 | ✅ Verified on the live API (`origin/backend` b0eaed9): A 142× FIRING, B 4,080 removed → 7× no page, objective 99.9 → 99 makes A 14.2× not firing |
| T1-Z2 S3 Scenario Lab | #4 | ✅ Done |
| T2-Z1 S2 full chain (approve, execute, verify, close, history) | #5 | ✅ Verified from the UI on the real CP2 backend (`cae535a`, isolated instance): A approve → execute (202) → replay (200, original) → verify → close; F 409 RECENT_HUMAN_CHANGE; G resume → open_revert_pr → Git saga → VERIFYING; H escalated, no fix offered |
| T2-Z2 Role gating + 409 toasts | #6 | ✅ Real codes seen in toasts: RECENT_HUMAN_CHANGE, SELF_HEAL_CONFLICT, APPROVAL_REQUIRED; closure gives 403 FORBIDDEN_ROLE (manager) and 409 VERIFICATION_REQUIRED. Note: the backend lets only SRE/Platform close; the UI also offers Close to the Service owner (server 403 wins) |
| T3-Z1 Trajectory, autonomy, Saga timeline | #7 | ✅ **Agent Activity** page on the real API: autonomy + kill switch, autonomy per action at L0–L3, runs, take over, trajectory replay rebuilt from the audit history until `/trajectory` exists. Plan edit / take over endpoints wait for T3-S2 (NOT_IMPLEMENTED shown) |
| T3-Z2 SLO Lab charts (72 h) | #8 | ✅ `/slo` over the raw `fixtures/advanced` counters (I–Q + variants): tiers over 72 h, gap = no data, reset marker, latency SLI, per-merchant SLI, low-traffic guard, occurrences/timeslices, Prometheus + OpenSLO export. Uses `/slo/advanced/{scenario}` when the backend has it |
| T4-Z1 Platform, Learn, polish | #9 | ✅ **Learn**: calibration from stored decisions, corrections, PIR markdown export (uses `/calibration` and `/pir` when they exist). Degraded banners, `g`+letter shortcuts, `?` help, judge hints (Shift H) |
| T4-Z2 Demo script | #10 | ✅ `docs/team/FINAL_DEMO_SCRIPT.md` (PR to main) |

## Added for the final (5 Dec, 02:40–03:50)

- **SLO Lab** `/slo` (T3-Z2): reads `fixtures/advanced/**/*.json` as files (Vite `server.fs.allow` includes the repo root) and evaluates them in `src/lib/slo72.ts`; thresholds from `GET /config/slo`. Labelled "evaluated in the browser from the raw fixture" until `GET /slo/advanced/{scenario}` answers.
- **Learn** `/learn` (T4-Z1, R14): `src/lib/learn.ts` computes calibration from views + history ("correct" = upheld by the operator; ground truth is withheld), lists corrections, builds the PIR.
- **Agent Activity** `/agent` (T3-Z1, R15): `src/lib/trajectory.ts` turns history events into trajectory steps when `/trajectory` is missing; the incident page's trajectory panel uses the same fallback.
- Bugs: #62 AI note on declined incidents, #64 rejected actions read from `approval_rejected` and no longer offer Approve/Execute, #46 errata #9 line (exclusion share + exact failure rate when one rule removed traffic), #66 hint + chip overflow, #50 accepts an owner field from the view.
- Polish: banners for store not writable and LLM breaker open; shortcuts (`g o/i/a/h/l/s/c/p/e`, `?`); judge hints toggle (sidebar or Shift H) naming the requirement on each screen.

**For Shimul (shapes the UI already reads, all optional):** `GET /slo/advanced/{scenario}` (any JSON; shown raw beside the browser evaluator), `GET /calibration` (shown raw), `GET /incidents/{id}/pir` → `{markdown}` or a string, `indicator.reported` (key → number), `candidate.owner_service` (#50), `counters.latency_objective` in `config/slo.yaml`.

## Added for CP2

- **AI note**: adapter badge from `attribution.ai.adapter` (`LLM · gemini-3.5-flash-lite`, `RULES · AI analysis pending`, `RULES FALLBACK · <reason>`), **Ask AI again** (`POST /incidents/{id}/explain`, no body), **Human review requested** with `ai.disagreements`, LLM breaker state (`/platform/status` reasoning.breaker) in the top bar and on Platform.
- **Resume** for escalated incidents (G: `POST /incidents/{id}/resume`, then open_revert_pr through the Git saga).

- Incident page: 8-stage pipeline stepper (where the chain stopped and why), blast-radius path users → affected services → cause with source counters.
- Top bar: DEGRADED (from `/readyz`), LLM FALLBACK · RULES (when `/platform/status` reasoning.active ≠ configured), READ-ONLY for Eng manager. Sardar notes say RULES FALLBACK when the model is down.
- Eng manager: read-only banner plus an error-budget-by-incident panel on Overview.
- `READY` actions (every guard passed) are treated as the next decision: G shows "roll_back refused by SelfHealOwnershipGuard; alternative open_revert_pr allowed".
- Incident page: **Agent trajectory** (step scrubber, ▶ replay, guardrail allow/hold/reject per step), **Take over** in the header, plan **Edit** (JSON args + per-key diff, rationale; approval is held again because the args hash changes), autonomy line under the next decision.
- New pages on real endpoints: **Changes** (`/revisions`, linked to the incidents that blamed each change), **Platform** (`/readyz`, `/platform/status`, `/config/agent`: autonomy per action, budgets, tool allowlist), **Services** (edge-path lanes, where errors are seen vs where the cause is).

## What works now (on mocks)

- **Overview `/`**: KPI strip, services table, burn alerts, active incidents.
- **Incident `/incidents/:id`**: *Three decisions* panel (D1 burning? · D2 broken thing? · D3 auto-fix?), root cause with field diff + commit times, investigation (chosen + ruled out), D1 impact (exclusion waterfall, burn ladder, budget), blast radius, next decision with the 8-guard safety chain.
- **Scenario Lab `/lab`**: scenario A–R + part1/corrected → `POST /replays` → opens the incident. Optional commit/log text overrides.
- **Configuration `/config`**: edit objective / window / reading / exclusions / ladder factors → save → before → after recompute table.

Verified numbers (statement / MASTER_PLAN §7): A 14.2% → 142× FIRING; B canary 4,080 removed → 0.7% → 7× no page; objective 99.9 → 99 makes A 14.2× not firing (SEV-1 → SEV-2); corrected reading A long 11.8×, projected fire 02:06:05 BST.

## What the backend must provide (for Shimul)

Already OK on `origin/backend`: CORS, `GET/PUT /config/slo`, `POST /replays`, `GET /incidents(/{id})`, `GET /history/{id}`, `/services`.

Still needed (the UI already sends these bodies; the simulator implements each one, see `src/mocks/server.ts`):
- `POST /incidents/{id}/attribution` `{decision, ruled_out[], actor, role, rationale?, object_kind?, object_name?, field?, previous_value?, current_value?, change_event?}`
- `POST /incidents/{id}/approvals` `{plan_id, action_id, decision, args_hash, actor, role, rationale}`. `args_hash` = sha256 hex of `json.dumps(args, sort_keys=True, separators=(",", ":"))`, or put `args_hash` on each action and the UI sends it back verbatim.
- `POST /incidents/{id}/actions` `{plan_id, action_id, idempotency_key, actor}`. The key is deterministic (`{incident}:{plan}:{action}:{hash12}`), so a double submit must replay with 200 + `{replayed: true, original}`.
- `POST /incidents/{id}/verification` `{actor}` and `POST /incidents/{id}/closure` `{actor, role, rationale}`.
- T3-Z1: `GET /incidents/{id}/trajectory` → `[{step, ts, kind: tool|model|human, tool, args, result, evidence[], guardrails: [{layer, decision: ALLOW|HOLD|REJECT, reason}], tokens, duration_ms}]`; `POST /incidents/{id}/agent/takeover` `{actor, role, rationale}` (sets `agent.takeover {actor, role, ts}` on the incident); `POST /incidents/{id}/plans/{pid}/edit` `{action_id, args, actor, role, rationale}` → `plan_edited` + `correction_recorded`, ApprovalGuard back to HOLD.
- Autonomy: `POST /autonomy` only takes the global `level`. After a change, AutonomyGuard should be re-evaluated per action, and at L3 an action whose every guard passes should be executed by the agent (that is the "held at L2 → executed at L3" demo).
- Role names the UI sends: `sre-oncall`, `platform-engineer`, `service-owner`, `eng-manager`. Requests also carry `x-actor` / `x-role` headers.
- History events: an `actor_type` (human / agent / system) would be cleaner. For now the UI treats `cha-bagan-ops` as a system actor.
- Agreed with Shimul (20:30): the UI sends `args_hash` from the view verbatim; execute returns 202, a replay 200 `{replayed: true, original}`; wrong role or changed hash on approval → 409 `APPROVAL_REQUIRED`, other role errors 403 `FORBIDDEN_ROLE`; event names per MASTER_PLAN (`approval_granted`, `incident_resolved`, `verification_failed`, `correction_recorded`); G needs `POST /incidents/{id}/resume` (ESCALATED → PLANNING) before the Git PR action. The UI and the simulator follow this.
- Note: `PUT /config/slo` rewrites `config/slo.yaml` without its comments. Don't save config from the UI on `main` unless that's intended.

## Not done yet / known gaps

- Every screen is built. Agent Activity, SLO Lab and Learn compute in the browser where the backend endpoint is missing, and say so on screen.
- Per-action autonomy is shown (Platform, Agent Activity) but not editable: the backend only takes a global level.
- Live L2 → L3 execution depends on backend #51; Git PR approval on #54.
- Early frontend commits (`2657a7f..5a39baf`) are on `main` from before the branch rule; all later work is on `frontend` only.

## 5 Dec 05:36: wired to the Part II backend (T3-S2)
Checked against `origin/backend` 78be52b on a clean DB (B and G injected):
- **Run agent** button (Incident Commander header and Agent Activity): `POST /incidents/{id}/agent/run {"adapter":"llm"}` → 202; trajectory polls every 1.5 s. B run: 9 steps with role (triage/investigator/scribe/planner/critic), skill, adapter (fallback reason shown when no LLM key), summary and the five guardrail chips.
- **Agent Activity:** "Runbooks the agent works under" table from `GET /skills` (7 runbooks: tools, approvers).
- **Incident:** "What the analysis searched" panel: `attribution.sources_searched`, `precedents`, `unknowns`, `agent.injection_flags`. Plan rows show `skill:<name>` and "edited by operator".
- **G flow:** every pending action (READY too) offers Approve first; Approve is the primary next step, Execute follows approval.
- Fixed a crash: plan action `skill` is an object `{name, description, path, approvers, verify}`.
- PIR already reads `GET /incidents/{id}/pir` → `markdown`.
