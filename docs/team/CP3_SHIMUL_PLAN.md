# CP3 (final): Shimul's backend plan and progress log

Started 02:45 BST, 5 Dec. Feature freeze 05:45, code freeze 08:00. Primary track: **Agentic AI & Autonomous
Systems**, so the agent (R15/R16) comes first. Judges' guidance tonight: agentic workflows, skills (SKILL.md,
especially DevOps) and guardrails.

The statement (§20) says judges should see:

1. an incident's full trajectory, replayed step by step;
2. the same action held at L2 and executed at L3 after the level changes;
3. an edited plan executed, with the edit recorded;
4. the kill switch stopping a running agent;
5. Q's injected instruction ignored and flagged;
6. R's faulty model outputs rejected, and the step budget stopping the loop.

**Rules kept:**

- No git operations by Claude; Shimul commits, chunk by chunk, with the commands at the end.
- `core/` uses the standard library only.
- No hard-coded IDs.
- Config, not constants.
- Each chunk ends with `ruff check . && pytest -q` green.

## Chunks (in build order)

| # | Chunk | Judge-visible result | Status |
|---|---|---|---|
| C1 | **Agent loop on main**: `core/agent/loop.py` (five guardrail layers, budgets, loop detection), `adapters/reasoning/fault.py` (scenario R replay), `rules_agent.py`, `POST /agent/run`, `GET /trajectory`, `POST /agent/takeover`; auto-run after replay | items 1, 4, 6 | |
| C2 | **Safety bugs**: #51 (an L2 action is held at L2 and ready at L3); #54 (the Git revert PR needs a role-checked human approval); approval timeout escalates and never auto-approves | item 2, R11, R15 | |
| C3 | **Skills (SKILL.md runbooks)**: `skills/<name>/SKILL.md`, DevOps runbooks the agent must cite. A skill-scoped tool allowlist (least privilege) is checked by the tool guardrail. `GET /skills`; each plan action shows its skill | judges' skills guidance, R16 tool layer | |
| C4 | **Gemini agent crew**: one model with 4 role prompts (triage, investigator, planner, critic) through the same loop and guardrails; the rules agent is the fallback | the "agentic" core | |
| C5 | **Plan edit** (human checkpoint): `POST /incidents/{id}/plans/{pid}/edit`, stored as a correction; new args hash; guards re-run; executed with the edit | item 3 | |
| C6 | **Injection recorded at ingest**: an `injection_flagged` event per untrusted source (commit, log, span) on every replay | item 5 (flagging half) | |
| C7 | **Advanced fixtures reader** (I–Q into the pipeline): counters → windowed deltas; flags × reporter; 4 change sources | Q's "real attribution still made", I–P | if time |
| C8 | **R14 Learn**: PIR from events; a correction reused by a later decision | R14 | if time |
| C9 | **Docs**: ADR-006 (AI + agent + skills), README AI approach, EVIDENCE entries, MASTER_PLAN ticks; DevOps skills for the team in `.claude/skills/` | marks for evidence | |

Cut order if behind: C8 → C7 → C4's critic role. Never cut: C1, C2, C3.

## Progress log

(updated after each chunk: what was built, the test result, the files for the commit)

### C1 · Agent loop on main: done (02:50), 386 passed
- **Ported from the scratch build:**
  - `core/agent/loop.py`: five guardrail layers, budgets and loop detection;
  - `adapters/reasoning/fault.py`: scenario R;
  - `adapters/reasoning/rules_agent.py`;
  - `POST /incidents/{id}/agent/run`, `GET /incidents/{id}/trajectory` and `POST /incidents/{id}/agent/takeover`.
- **New:**
  - `background: true` answers 202, and the trajectory fills step by step (`agent_loop.step_delay_seconds`);
  - one run at a time (409 `AGENT_RUNNING`);
  - the kill switch stops a *running* agent before its next step;
  - **auto-run after every replay** (`agent_loop.auto_run: rules`). Tests turn it off with `AGENT_AUTORUN=0` in `tests/conftest.py`.
- **Live check:** A auto-ran 5 steps, and the write was held for a human. R: F1/F2 rejected by output, F3 by tool, F4 by policy, F5.3 by budget, then ESCALATED.

### C2 · Safety bugs: done (02:54), 392 passed, no xfail left
- **#51:** an action's level in `autonomy.per_action` is now a *ceiling*. Below L3 a named human approves each action; at L3 an idempotent, reversible, allowlisted action runs. `abort_canary` moved to L3. Sher's acceptance check `test_same_action_held_at_L2_and_ready_at_L3` passes, so its xfail mark is removed.
- **#54:** `open_revert_pr` is L1, so it is always HELD until a role-checked `approval_granted`. The saga's `approved` step now shows the approver, their role and rationale, never the person who pressed Execute.
- **L3 acts within guardrails:** at L3 the agent executes an action it proposed that is READY, through the same command path as a human (idempotency key, outbox). It is limited by `budgets.max_actions_per_hour` and reports what it did (`agent_report`). Raising the level to L3 starts the agent on open incidents.
- **Approval timeout:** escalates, never auto-approves (`approvals.timeout_minutes`, swept every 15 s by the inline dispatcher or the worker).

### C3 · Skills: done (02:58), 399 passed
- **Runbooks:** `skills/<name>/SKILL.md`, 7 DevOps runbooks: investigate-incident, gitops-revert-pr, mesh-config-rollback, canary-abort, pod-quarantine, load-shedding, escalate-to-human. Front matter: `applies_to`, `tools`, `approvers`, `verify`.
- **Code:**
  - `core/agent/skills.py` (pure): matching, least privilege, problems;
  - `adapters/skills_md.py` loads the files;
  - **tool guardrail:** a step must run under a runbook that lists its tool;
  - each trajectory step records its `skill`, and each plan action shows its runbook;
  - `GET /api/skills` and `GET /api/skills/{name}`.

### C4 · Gemini crew: done (03:05), 404 passed
- **What it is:** `adapters/reasoning/llm_agent.py`, one model with 4 role prompts (triage → investigator → planner → critic).
- **What each role sees:**
  - the brief, with untrusted text wrapped;
  - the rule-built plan, with each action's guard holds and its runbook;
  - the trajectory so far;
  - planner and critic also get the runbook bodies, as trusted guidance.
- **Checks and fallback:** every output goes through the same five guardrail layers. When the model can't answer (not configured, breaker open, per-minute budget used up, 429 or timeout), that step comes from the rules agent, labelled `rules (fallback: …)`.
- **Trajectory:** each step now records a reasoning `summary` (confidence figures stripped).
- **How to run it:** `POST /incidents/{id}/agent/run {"adapter":"llm"}` runs in the background (202). Config: `agent_loop.adapter: llm`. Auto-run stays `rules`, which uses no model calls.
- **Live, real Gemini (flash-lite), scenario A, 4 calls:**
  - triage `query_metrics` (2.2 s);
  - investigator `propose_attribution` cand-2 (3.2 s);
  - planner `open_revert_pr` under `gitops-revert-pr`, **held for human approval** (5.5 s);
  - critic `ask_operator` (1.8 s).
- **Tests:** `tests/unit/test_crew.py` uses a fake model and never the network. It covers:
  - 4 roles, all checked, nothing executes;
  - an approval attempt is rejected by policy, and invented evidence by output;
  - an injected note is flagged;
  - a 429 falls back per step, labelled, and the breaker opens;
  - with no key, the crew is the rules agent, labelled.

### C5 · Plan edit: done (03:08), 409 passed
- **Endpoint:** `POST /incidents/{id}/plans/{plan_id}/edit {action_id, args, actor, role, rationale}`, the shape Ziad's UI already sends. It records `plan_edited` with before/after, args hashes, the rationale and `stored_as: correction`.
- **How the edit applies:** `core/pipeline.run(edits=…)` applies the edit *before* the safety chain, so the guards and the args hash judge the edited action, and an approval of the old arguments stops counting. The executor applies the edited value.
- **Refusals:**
  - unknown argument → 422;
  - non-plain value → 422;
  - wrong role → 403;
  - unknown plan or action → 404;
  - already executing or executed → 409.

### C6 · Injection recorded at ingest: done (03:13), 410 passed
- **What it does:** `core/agent/injection.scan_bundle()` checks every commit or change message, log line and span attribute on replay. Each record with instruction-like text becomes an `injection_flagged` event (source, record id, markers, excerpt, "treated as data") and appears in `view.agent.injection_flags`.
- **Test:** inject scenario A's attributed commit and one log line via `overrides`. Result: 2 flags; the same cause, the same plan states, nothing executed, not resolved.

### C7 · Advanced fixtures (Part II) into the pipeline: done (03:28), 424 passed, 1 xfail
- **Reader:** `adapters/advanced.py` reads the real-stack export shape. `adapters/fixtures.parse` hands that shape over automatically.
  - Counters (72 h, 1-minute, cumulative) → their increase over the last 5 minutes. Resets are counted from zero; scrape gaps are skipped and recorded in `context.scrape_gaps`.
  - User-visible requests come from the edge service: its own 2xx/5xx at reporter=destination, plus the 5xx its sidecar got from upstream calls.
  - OTLP traces and logs.
  - Change events from 4 sources (git, gitops, k8s_audit, feature_flag), with the object taken from the path, resource or flag.
- **New attribution rules** (all by content; no IDs or letters):
  - **Genuine upstream errors:** 5xx at reporter=destination with no Envoy flag, and the caller's sidecar saw them too. The cause is then a change to that service *outside* the mesh config: a feature flag or a configmap patch (K). Otherwise it is a named dependency from its own logs (`db.system=postgresql`, L).
  - **App deploys** (gitops image) are always ranked. Ruled out by the discriminator: UO at reporter=source (sidecar refused) vs application 503 at both reporters (I).
  - **Revert chain** (`Revert "…"` + a gitops sync of that revision) with the upstream still failing: cause removed, symptom persists (metastable). Plan: `shed_load` (held) + escalate. Re-reverting is refused (M).
  - **Insufficient evidence** lists what is missing: no trace span, rewritten history (`sha unknown`), the scrape gaps (P).
  - `attribution.sources_searched`: every change source, with events and writes (K).
- **Part II acceptance:** 15 pass (I×2, K×2, L, M×2, N, O, P, Q×3, R…), 1 skip (N's latency SLI), and 1 **xfail: J**. J's counters never show the limit binding (overflow 0, traces all 200, no logs), so we decline rather than invent a mechanism. *Team decision.*
- **New seed + renamed IDs** (`tools/judge_check.sh 7`): only the 2 pinned-SHA ground-truth checks fail, as documented.

### C9 · Docs and team skills: done (03:32)
- **ADR-006** (`docs/adr/ADR-006-agent-crew-skills-autonomy.md`, added to the ADR index): one loop for every reasoner, a role crew on one model, SKILL.md runbooks as least privilege, autonomy as a ceiling.
- **EVIDENCE EV-16** (renumbered: main already had EV-14 and EV-15): the six Section 20 checks observed through the API (03:29–03:31). Scratch database and config, no model calls; plus the live crew run from 03:05. Committed on `backend` as `b188330`…`78be52b`.
- **README "AI approach":** an agent paragraph, and the timeout is now 15 s. **`.env.example`:** Ollama dropped, `AGENT_AUTORUN` documented.
- **MASTER_PLAN §6:** T3-S1 and T3-S2 ticked; a T3-S4 partial note.
- **Team Claude Code skills** (`.claude/skills/`), for the people running the project:
  - `incident-drill`: replay → agent → approve, edit, execute → verify;
  - `r17-kill-test`: wraps `scripts/kill_one_api.sh`;
  - `new-seed-check`: wraps `tools/judge_check.sh` and `scripts/new_seed_check.sh`;
  - `demo-reset`;
  - `backend-done`: definition of done.

### C8 · R14 Learn: done (03:40)
- **Corrections reused** (the statement's check: "one later decision visibly changed by an earlier correction").
  - Each new incident reads the operator corrections (`correction_recorded`) made on *other* incidents *before* it began. A matching candidate is ranked first; if none matches, a change event on that object and field becomes one.
  - An operator's earlier word also lifts the "retries only amplify" heuristic, and this is labelled.
  - The reuse is named in `attribution.precedents` and `attribution.unknowns` ("ranked by an earlier correction: who, where, when… confirm or correct it").
  - The guards still apply: any remediation waits for a human. Earlier incidents never change after the fact.
  - Test: D declines → a service owner corrects it to its retry change → the same failure observed again is **ATTRIBUTED** to that change, citing the first incident.
- **Post-incident review:** `GET /incidents/{id}/pir`, built by `core/learn.review()` (pure) from the event stream. It has impact, cause, minutes to each milestone, agent steps and guardrail holds, a BST timeline (each line one event) and lessons, plus a `markdown` rendering. 404 for an unknown incident.
- **Not built:** calibration scoring. The organisers hold the ground truth.

### C10 · N's latency SLI and J's unproven suspect: done (06:00), 437 passed, 1 xfail
- **Latency SLI (R8, scenario N):**
  - Histograms come from the `*_bucket` counters (`Histogram` in `core/model.py`), stored as per-minute increases. A reset counts from zero; a gap is no data.
  - `core/slo/latency.py` defines good = bucket `le=counters.latency_threshold_ms` and total = `+Inf`. The objective is `counters.latency_objective` (0.99, the value Ziad's SLO Lab assumes).
  - The ladder is evaluated exactly like the availability ladder of the same incident (same window, same `reading`), so "latency fires, availability does not" compares like with like. The rest of the 72 h is shown as the baseline (about 1 % of requests slower than 300 ms).
  - Why not every tier over the full 72 h: at 0.99, normal traffic burns at 0.97–1.03x in every fixture, so tier 4 (factor 1) would page on noise in 10 of 19 fixtures. With the same-window rule, only the four real latency incidents fire: L, N, latency-queueing and outlier-partial.
  - The low-traffic guard (`counters.min_requests`) applies. A missing bucket or missing config is stated, never guessed.
  - Severity: when latency fires and availability does not, the incident is SEV-1 with the reason "latency SLI tier 1 firing … 21.9 % of requests slower than 300 ms … availability is not paging".
  - Shown in the view as `indicator.latency` (ladder, decision window, per-route SLIs with the slowest first, baseline). The `indicator_computed` event records `latency_sli` and `latency_firing_tiers`.
  - Tests: `test_latency` (8). N's acceptance check now passes (Part II: 16 passed, 1 xfail).
- **J, unproven suspect** (Sher's suggestion, team decision 5 Dec):
  - J's 200→60 limit cut on a service the edge calls is no longer "ruled out". The data never shows it binding (overflow 0, 5xx 0), so it is listed in `attribution.suspects` and named in the question ("Unproven suspect: … Confirm or rule it out").
  - The status stays NEEDS_REVIEW and the J acceptance check stays xfail.
  - Found by content: a mesh object, a limit field whose value went down, and a service the edge calls. Test: `test_suspects`.
- **Team skills:** `backend-done` and `new-seed-check` now use repo-root paths (`backend/tests/test_architecture.py`, `backend/tools/judge_check.sh`), so Nabin's skill checker passes.
- **New seed (seed 7):** 309 passed, 21 skipped, 1 xfail. Only the 2 checks that pin the original SHA fail, as designed.

### C11 · QA bug fixes and freeze housekeeping: done (07:00)
- **#64:** a rejected action shows **REJECTED** in the API view, with who rejected it, why, and the rejected args hash; a later approval supersedes the rejection. The incident moves to NEEDS_REVIEW only when no other action is left to decide (`still_to_decide` in the reply).
- **#65:** B's ruled-out "the stable service is broken" now states the measured stable failure rate instead of "inside its objective".
- **#60:** a failed "Ask AI again" for the same facts no longer hides the AI answer already given; the failure is shown beside it (`retry_failed`) and stays in the history.
- **#47 (text only):** a tier projected beyond the paging horizon is named in the severity reason. The level stays SEV-2: changing levels this close to the freeze was not worth the risk.
- Tests: `test_review_fixes` (3), plus one in `test_ai`.
- **Freeze moved to 09:30** (judges, about 05:50 BST). The note is in CLAUDE.md, MASTER_PLAN (clock, timeline, P5, checklist) and as a marked team note in RULEBOOK; the official text is unchanged. Tag `v1.0-freeze` at 09:20, which is the hook's tag time.
- MASTER_PLAN: T2-S1..T2-S4 ticked (done for CP2, with their evidence).
- Final run on merged `main` `67d47e2` before these fixes (06:10–06:15): preflight 11 of 11 gates passed; live API drill passed for A (end to end, 1.64 %), R (output, output, tool, policy, held, held, budget → ESCALATED), N (latency fires, availability doesn't), Q (2 injection flags, cause unchanged) and J (unproven suspect).
