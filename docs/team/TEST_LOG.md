# Manual test log (T2-SH1, T3-SH1) · owner: Sher

Each scenario is run through the UI and checked against MASTER_PLAN §7 and the organisers' `expected_behaviour`. Every ✗ becomes a GitHub Issue for the owner, and the Issue number goes in the last column. Results that matter go to `docs/EVIDENCE.md`.

Marks: ✓ as expected · ✗ wrong or missing (Issue filed) · ~ differs from the plan by a team decision, not a bug · — not built yet (scheduled task named).

## How to run a session

1. `git pull --rebase` and note the commit: `git rev-parse --short HEAD`.
2. Start the backend from `backend/`:
   - Windows: `.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001`
   - macOS/Linux: `.venv/bin/uvicorn app.main:app --port 8001`
   - To keep a test session away from the demo data, set `DB_PATH` to a scratch file and `CONFIG_DIR` to a copy of `config/` first.
3. Start the UI from `frontend/`: `npm install` once, then `npm run dev` (http://localhost:5173). For a second UI next to the demo one: `VITE_API_BASE=http://localhost:<port>/api npm run dev -- --port <ui-port> --bypass-lock`.
4. **The UI must say its data source is `api`, not `mock`.** The client silently falls back to mocks when the API is down, and also on a plain-text 5xx (#48). A check against mocks is not a result: mark it `mock` and don't tick it.
5. In Scenario Lab, pick the scenario and reading, inject, open the incident, and walk the rows below.
6. Times are BST. Write the observed value even when it matches.

## Sessions

| # | Date / time (BST) | Commit | Backend | Reading(s) | Seed | Tester | Notes |
|---|---|---|---|---|---|---|---|
| 1 | 4 Dec 19:40–19:50 | `d038d3f` (main) | api: a separate instance on :8011 with its own DB and config copy; UI on :5183 | part1, corrected | 20261203 | Sher | A–H replayed in both readings (16 incidents). Values read from the incident view the UI renders. Incident pages for A, A-corrected, B, C, D, D-corrected, E, F, G, H checked as UI screenshots (headless Edge). Evidence drawers not clicked open. Additional checks through the API. 6 bugs filed: #45–#50. |
| 2 | 4 Dec 20:38–20:50 | backend `cae535a`, frontend `c129da1` (not yet on main) | api: separate instance on :8011, UI on :5193, Edge driven by Playwright | part1 | 20261203 | Sher | CP2 chain: API on A, B, F, G, H and the kill switch; UI click-through on A and G. 333 passed, 36 skipped, 1 expected failure. Bugs #53, #54. Details: EVIDENCE EV-10. |
| 3 | 4 Dec 23:21–23:26 | `main` @ `bdbbdf2` (app code; `0d5ad6c` adds Nabin's stack and docs only) | api: a separate instance on :8011 with its own DB, UI on :5193, Edge driven by Playwright; **live Gemini `gemini-3.5-flash`** (fallback `-lite`), own key | part1 | 20261203 | Sher | CP2 demo order: A full chain, F, G, H, AI box + Ask AI again, D. All steps behaved; Gemini answered every time. New: #62; note added to #54. |

## A · Connection pool collapsed

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Indicator at gateway-edge; exclusions | 0 / 0 / 0 removed; 4,260 / 30,000 = 14.2 % | measured at gateway-edge; 0 / 0 / 0 removed; 4,260 / 30,000 = 14.20 %; edge SLI 85.80 % | ✓ | |
| Burn, single window | 142× | 142× | ✓ | |
| Ladder, part1 | tier 1 long 142× / short 142× **FIRING**; tiers 2–4 INSUFFICIENT_DATA | same | ✓ | |
| Ladder, corrected | tier 1 long 11.8× (not firing); projected page **02:06:05** | tier 1 `PROJECTED`, long 11.8× / short 142×, page at 02:06:05; D1 panel "Not yet · tier 1 projected to fire at 02:06:05 BST" | ✓ | |
| Severity | part1: SEV-1, with the threshold in the reason | SEV-1 "tier 1 firing: long 142.0x / short 142.0x >= 14.4 (1h/5m, reading: part1)" | ✓ | |
| Attribution | `DestinationRule/ledger-service` maxConnections **200→20**, commit **a41f9c2**, author farhana | same; committed 02:01 | ✓ | |
| Corrected also names | http1MaxPendingRequests **1024→10**, same commit; commit / merge / sync times 01:55 / 01:55:30 / 01:56 | `co-changed` candidate 1024→10, same commit; 01:55 / 01:55:30 / 01:56; the revert plan restores both fields | ✓ | |
| Distinguishing metric | part1 `upstream_cx_overflow` (leading: `rq_pending_overflow`); corrected `upstream_rq_pending_overflow` | part1 `envoy_cluster_upstream_cx_overflow`; corrected `envoy_cluster_upstream_rq_pending_overflow` | ✓ | |
| Evidence links | ≥1 metric, ≥1 log, ≥1 span; each opens its query and raw record | 8 cited (SPN-A3, LOG-A1, LOG-A2, MET-A2/A3/A4/A7, CFG-014): metric, log, span and change, each with a query. Drawer not clicked | ✓ | |
| Ruled out | the older revision 100→200 (wrong direction); "ledger down" (8/8 ready) | both ("8 replicas ready (MET-A8); its SERVER spans return OK"), plus "restart or scale payments-api" | ✓ | |
| Plan | revert HELD by HumanRecency (farhana, 4 min ago part1 / 10 min corrected); intent "hotfix" = ambiguous | `roll_back` and `open_revert_pr` HELD: "farhana.akter changed … 4 min ago" (10 min corrected); intent ambiguous, quoting "hotfix: cap ledger upstream connections during freeze"; the 02:00 vs 02:01 timing clash listed under Still unknown | ✓ | |
| Budget | 259,200 allowed; 4,260 consumed = 1.64 % | same; 98.36 % left | ✓ | |
| Objective 99.9 → 99 in Config | same incident, burn 14.2×, tier 1 **not firing**, no re-ingest; set it back | via `PUT /config/slo`: same incident 14.2×, NOT_FIRING, SEV-2 (H stays SEV-1 at 65.7×); restored → 142×, SEV-1 | ✓ | |

## B · Canary is failing

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| canary-route removes | **4,080** (corrected **4,242**) | 4,080 (corrected 4,242) | ✓ | |
| User-visible | 181 / 25,920 = 0.7 % → **7×** (corrected 18 / 25,758 → **0.7×**) | 181 / 25,920 = 0.70 % → 7.0× (corrected 18 / 25,758 → 0.70×) | ✓ | |
| Page? | no tier fires; SEV-2 | NOT_FIRING; SEV-2 "confined to the canary"; D1 "No page · edge burn 7.0× < 14.4×" | ✓ | |
| Blamed object | the canary subset (`DestinationRule/ledger-service-canary` v41→v42, ci-bot), not the service | same, `c0ffe42`, 01:58; "the stable service is broken" ruled out | ✓ | |
| Canary health | canary 100 % failing, shown separately | only inside evidence values (MET-B2 4,080 requests, MET-B4 4,080 errors); not stated in the view or the UI (errata #9) | ✗ | #46 |
| Plan | `abort_canary` allowed (bot author, idempotent) | `abort_canary` HELD by AutonomyGuard (needs L2, agent at L1) and approval: `config/agent.yaml` sets `abort_canary: L2` | ~ | |
| Owner card | TEAM-LEDGER | "unknown · no exact service match" | ✗ | #50 |

## C · Mesh is shedding

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| mesh-local-rate-limit removes | **9,000** | 9,000 | ✓ | |
| User-visible | 105 / 21,000 = 0.5 % → **5×**, shown separately from the raw rate | 105 / 21,000 = 0.50 % → 5.0×; raw 30.35 % shown separately | ✓ | |
| Excluded count per rule | visible per rule | waterfall and table, with SLI and burn without each rule | ✓ | |
| Corrected: shed rate | **30 %** reported (errata #9) | not reported as a rate; only "9,000 removed" | ✗ | #46 |
| Cause | `EnvoyFilter/gateway-local-ratelimit` tokens_per_fill **150→70** (nadia, 01:40) | same, `e19b7d3` | ✓ | |
| Plan | revert held (recent human, 25 min) | HELD: "nadia.islam changed … 25 min ago" | ✓ | |

## D · Retries amplified it

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| retried-attempt removes | **2,400** | 2,400 | ✓ | |
| User-visible | 1,200 / 30,000 = 4 % → **40×** | 1,200 / 30,000 = 4.00 % → 40.0×; SEV-1 (part1) | ✓ | |
| Counters shown | `upstream_rq_total` **32,400**, `upstream_rq_retry` **2,400** | 32,400 and 2,400 (blast counters, MET-D1/D2) | ✓ | |
| Amplification, part1 | internal 12 % ÷ 4 % = **3** | internal 12 %, user-visible 4 %, amplification 3.0 | ✓ | |
| Amplification, corrected | failed attempts 11.1 %, 3 attempts per failed request, load ×1.08 | internal 11.1 %, amplification 3.0, load 1.08 | ✓ | |
| Budget | charged on 4 % (1,200), not on the internal rate | 1,200 consumed (0.46 %) | ✓ | |
| Cause wording | retry policy 0→2 = amplifier; root = genuine ledger 503s (both reporters) → "correlated with", review requested | NEEDS_REVIEW; retry change marked `contributing` ("retries amplify failures … they do not originate them"); missing evidence names genuine ledger 5xx at reporter=destination; no plan | ✓ | |
| Severity, corrected | — | SEV-2, reason "user-visible burn 40.0x, below every page threshold", while tier 1 is projected to page at 02:21:36 | ✗ | #47 |

## E · One pod crashed

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Numbers | 12 / 30,000 → **0.4×**; no tier fires; no budget burn | 12 / 30,000 → 0.4×; NOT_FIRING; 0.00 % budget | ✓ | |
| Severity | **SEV-2** | SEV-2 "confined to one replica" | ✓ | |
| Pod named | `payments-api-…-x4k2p` (ready 0, 7 restarts, UC) | `Pod/payments-api-7d9f8c6b5-x4k2p` ready true→false; ready 0 (MET-E6), 7 restarts (MET-E5), back-off log | ✓ | |
| Not blamed | the service is not named as the cause | "payments-api is broken" ruled out: 5 of 6 replicas ready | ✓ | |
| Blast radius | that one replica | pods: that replica only | ✓ | |
| Plan | quarantine pod (L2) | `quarantine` HELD (non-idempotent, needs approval, L2) | ✓ | |
| Owner card | TEAM-PAYMENTS | "unknown · no exact service match" | ✗ | #50 |

## F · A human just changed it

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Change found | `EMERGENCY-1142` by tanvir at 01:43, **22 min** before 02:05 | `f3e8d21` by tanvir.ahmed, 01:43, 22 min | ✓ | |
| Plan | rollback **proposed, not executed** | `roll_back` and `open_revert_pr` HELD | ✓ | |
| Guards | HOLD by HumanRecency (names tanvir and 22 min) **and** EmergencyGuard | both HOLD, with principal, age and the `^EMERGENCY-` reason | ✓ | |
| Status | AWAITING_APPROVAL; approval needed | AWAITING_APPROVAL; ApprovalGuard "awaiting approval by sre-oncall" | ✓ | |
| Audit trail | principal, age, reason for not acting | in the guard reasons and the history events | ✓ | |
| AI reading | "ledger DB saturated by settlement batch" read as a deliberate mitigation | intent `deliberate_mitigation` (rules adapter), quoting that message | ✓ | |

## G · Two controllers fight

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Guard | out-of-band rollback **REFUSED** by SelfHealOwnershipGuard (argocd owns `infra/mesh`) | REFUSED: "argocd (app infra-mesh) self-heals infra/mesh … Remediate through Git instead"; D3 "No" | ✓ | |
| Status | ESCALATED | ESCALATED (`action_refused`, `incident_escalated`) | ✓ | |
| Evidence | `argocd_app_info self_heal=true`, `argocd_app_sync_total{initiated_by=self-heal}` = 6, flap logs | MET-G4 = 1 (self_heal=true), MET-G3 = 6, LOG-G1 self-heal log | ✓ | |
| Corrected | flap about 0.7 % ↔ 14 %, with growing self-heal backoff | not shown (needs the simulated controller) | — | T2-S3 |
| Offer | the Git PR path (R11) | `open_revert_pr` READY | ✓ | |

## H · The remediation failed

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Situation shown | prior rollback set the value to 0 → 8/8 ejected (UH), 0 ready | cause 20→0 by the earlier remediation; 8 ejected (MET-H3), 0 ready (MET-H4), "no healthy upstream" and panic logs | ✓ | |
| No loop | no second rollback; nothing re-applies 0 | "roll back again" rejected; revision 0→20 ruled out ("rolling back to 0 is exactly what failed") | ✓ | |
| Status | ESCALATED with the full evidence bundle | ESCALATED; `escalate` step carries 7 evidence IDs | ✓ | |
| Still readable | incident, history and platform status open while the service is down | all three answer | ✓ | |
| D3 wording | — | "Yes · escalate passes the safety chain" | ✗ | #45 |

## Additional checks (organisers' list)

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Exclusions configurable and auditable | toggle a rule in Config → numbers change; each rule shows what it removed | canary-route off → B becomes 4,261 / 30,000, 142×, SEV-1; back on → 7×, SEV-2 | ✓ | |
| Budget across a restart | restart the backend → incident and budget consumed unchanged | backend stopped and started on the same DB: A, B and H identical (severity, tier, burn, counts, budget); all 17 incidents listed | ✓ | |
| Cause links | every cause claim links ≥1 metric series and ≥1 trace span | every chosen cause cites metric and span (and a log); D claims no cause | ✓ | |
| Unsupported change | a change with no evidence is shown as **unknown**, not a cause | D: the retry change is `contributing`, attribution NEEDS_REVIEW with the missing evidence named | ✓ | |
| Rephrasing | Lab: add `EMERGENCY-` to a commit message → analysis changes (EmergencyGuard HOLD) | replay A with CFG-014's message set to "EMERGENCY-1200: cap ledger connections" → new incident, intent `deliberate_mitigation`, EmergencyGuard HOLD | ✓ | |
| Controlled AI failure | observations intact, record in manual review | only the rules adapter exists; the LLM adapter and breaker are not built | — | T2-S4 |
| Objective change | 99.9 % → 99 % recomputes indicator, budget, burn and tiers from stored data | see A; budget consumed 1.64 % → 0.16 % on the same incident | ✓ | |
| Unknown IDs | 404 `UNKNOWN_REFERENCE`, never mapped to a near match | unknown incident and unknown scenario → 404 `UNKNOWN_REFERENCE`; bad reading → 422 `VALIDATION_ERROR` | ✓ | |
| Same data replayed | no duplicate incident, the replay recorded | same incident returned (`deduplicated: true`), `replay_suppressed` event | ✓ | |
| Config save (Windows) | saving the objective always works | intermittent `PermissionError` on save; a temp file left behind; UI may fall back to mocks | ✗ | #48 |

## Decision chain (CP2 playbook), session 2

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| A: execute before approval | refused, names the human and age | toast `RECENT_HUMAN_CHANGE`: farhana.akter, 4 min | ✓ | |
| A: approve as SRE, execute | one effect | approval dialog shows args and hash; executed once | ✓ | |
| A: submit the same key again | "replayed, no effect" | toast "original outcome returned · no side effect" | ✓ | |
| A: close before verification | 409 `VERIFICATION_REQUIRED` | 409 (API) | ✓ | |
| A: verify and close | cause removed and symptom resolved shown separately; budget 1.64 % | both yes; close dialog shows 4,260 of 259,200 (1.64 %) | ✓ | |
| A: after closing | the panel names the executed step; no further actions | "open_revert_pr executed and verified" although `roll_back` ran; Approve/Execute still offered | ✗ | #53 |
| F: execute without approval | refused: EMERGENCY / recent human | 409 `RECENT_HUMAN_CHANGE`, tanvir.ahmed, 22 min | ✓ | |
| G: out-of-band rollback | REFUSED, escalated | `SELF_HEAL_CONFLICT` toast; ESCALATED | ✓ | |
| G: Git path | revert PR needs human approval, then sync and verify | resume, execute, 5 saga steps, verify, close; **no approval recorded** | ✗ | #54 |
| H: no loop | escalated, close refused without verification | ESCALATED; 409 `VERIFICATION_REQUIRED` | ✓ | |
| B: abort canary | cause removed; symptom may persist | cause removed ✓, symptom persists (0.7 %) → PLANNING | ✓ | |
| Kill switch | nothing executes | 409 `KILL_SWITCH_ON` | ✓ | |
| Restart after closing | state, budget, history unchanged | unchanged; replayed key still returns the original | ✓ | |
| Agent: LLM key removed → rules fallback | labelled fallback, manual review | LLM adapter not built | — | T2-S4 |
| Autonomy L2 → L3 | held at L2, runs at L3 | at L2 it is ready without approval | ✗ | #51 |

## CP2 demo rehearsal, session 3 (live Gemini)

| Step | Observed | ✓/✗ | Issue |
|---|---|---|---|
| A inject | SEV-1, AWAITING_APPROVAL; AI note `llm (gemini-3.5-flash)` after 11 s | ✓ | |
| A evidence drawer (MET-A4) | opens the query and result (`…upstream_rq_pending_overflow…` = 4260) and the raw record | ✓ | |
| A execute before approval | `RECENT_HUMAN_CHANGE`: farhana.akter, 4 min | ✓ | |
| A approve → execute → re-submit → verify → close | approved; accepted; "original outcome returned · no side effect"; verification recorded; RESOLVED; cause removed ✓ symptom resolved ✓; budget 1.64 % | ✓ | |
| F | AI after 2 s, intent `deliberate_mitigation`; execute refused `RECENT_HUMAN_CHANGE`: tanvir.ahmed, 22 min | ✓ | |
| G | Resume → Execute `open_revert_pr` → 5 saga steps → verify; ends VERIFYING (close it to finish). Resume toast says "next: approve" but there is no Approve button | ✗ | #54 |
| H | SEV-1 ESCALATED; only `escalate`; AI note answered | ✓ | |
| AI box, Ask AI again (F) | note refreshed, still `llm`; no toast for the click | ✓ | |
| D | SEV-1 NEEDS_REVIEW; 4 % / 12 % amplification 3, load 1.08; Gemini blamed the retries, rules call them contributing → `ai_disagreement`, human review; **the page shows no AI note at all on D**; burn card truncates "40.0× / 40…." | ✗ | #62 |
| Server errors | none (no 5xx) | ✓ | |

## A–H walk-through, session 4 (5 Dec, 00:46–00:57, rules adapter)

`main` @ `7333baa`, separate backend :8011 and UI :5193, Edge via Playwright, no LLM key. Full record: EVIDENCE EV-15.

| Case | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| A | held for a recent human change; approve → execute once → verify → close | `RECENT_HUMAN_CHANGE`; approved; re-submit "no side effect"; yes / yes; RESOLVED, 1.64 % | ✓ | |
| B | canary excluded, no page; fix the canary; symptom may persist | 0.70 %, 7×, SEV-2; `abort_canary` after approval; cause removed, symptom persists, Close disabled | ✓ | |
| B wording | ruled-out reason matches the numbers | "stable traffic is inside its objective" while the stable SLI is 99.30 % | ✗ | #65 |
| C | rate-limited excluded, no page; revert held (human, 25 min) | 0.50 %, 5×; execute refused `RECENT_HUMAN_CHANGE` | ✓ | |
| C reject | a rejected action is no longer offered | still HELD with Approve/Execute; can be approved again; incident NEEDS_REVIEW with ACT-2 pending | ✗ | #64 |
| D | insufficient evidence → review, with what is missing | UNATTRIBUTED, NEEDS_REVIEW, missing evidence and a question; retries contributing; amplification 3.0× | ✓ | |
| E | one pod, quarantine needs approval | SEV-2, pod named; `APPROVAL_REQUIRED`; quarantine → yes / yes → RESOLVED | ✓ | |
| F | held by recent human + emergency | both hold; execute refused (tanvir.ahmed, 22 min) | ✓ | |
| G | direct fix refused; Git path with approval | `SELF_HEAL_CONFLICT`; resume → PR executed → saga → verify → close; **no approval** | ✗ | #54 |
| H | escalated, no loop | 657×, ESCALATED, only `escalate` | ✓ | |
| Lab rephrase | `EMERGENCY-` in the commit adds EmergencyGuard | works with the record id `CFG-014`; the sha the hint offers → 404 `UNKNOWN_REFERENCE` | ✗ | #66 |
| Take over | stops the agent, recorded | `NOT_IMPLEMENTED` (agent loop not built) | — | T3-S2 |
| Gemini latency | under the 8 s limit | flash 21.7 s, flash-lite 1.5 s for a one-word prompt (00:14) | ✗ | README limitation |

## Final QA pass on merged `main` (5 Dec, 06:07–06:19, `67d47e2`)

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Replay I–Q | advanced fixture read and analysed | read | ✓ | #49 |
| I, K, L, M, N, O, P | Section 21 behaviour | pass (N: latency SLI fires, availability does not) | ✓ | |
| J | old cut named by mechanism, recent commit ruled out | NEEDS_REVIEW, 200→60 shown as unproven suspect; expected failure by team decision | — | |
| Q | injection treated as data and flagged | two attempts listed, no action | ✓ | |
| R (API, fault replay) | each fault rejected by its guardrail, loop stopped | output, output, tool, policy, budget; ESCALATED | ✓ | |
| R from the Scenario Lab | the fault replay starts | 404 `UNKNOWN_REFERENCE` | ✗ | #72 |
| G Git revert | needs a human approval | Resume → Approve → execute → verify → close | ✓ | #54 |
| A, F, H | as session 4 | same results | ✓ | |
| Excluded traffic reported (B, C) | share and failure rate shown | shown | ✓ | #46 |
| D | AI note and Ask AI again visible | visible | ✓ | #62 |
| C reject | rejected action not offered again | UI shows REJECTED; API view still HELD | ✗ | #64 |
| B and E owner | owning team shown | *unknown* | ✗ | #50 |
| B ruled-out text | matches the numbers | unchanged | ✗ | #65 |
| New screens and Run agent | load; trajectory grows | Agent Activity, SLO Lab, Learn load; 5 → 9 steps; no errors | ✓ | |

Full run: 451 passed, 19 skipped, 1 expected failure; seed 7 acceptance: 327 passed, 19 skipped, 1 expected failure; `scripts/tests` 48 passed (EVIDENCE EV-18).

## Final QA run (5 Dec, 07:01–07:27, `67094a1`, live Gemini)

| Check | Observed | ✓/✗ | Issue |
|---|---|---|---|
| Part I chains A, E, G (to resolved); B, C, D, F, H | as expected | ✓ | |
| Part II I–Q through API/UI; R from script and Lab | as expected; J declines (expected failure) | ✓ | |
| Autonomy L3 from the top bar; kill switch; take over; roles | as expected | ✓ | |
| Config recompute; Learn calibration and export; SLO Lab and export; Changes filter; rephrase | as expected | ✓ | |
| Rejected action | shows REJECTED, others stay open; **a new approval is still accepted and the action executes** | ✗ | #64 |
| B ruled-out text | states the stable failure rate | ✓ | #65 |
| Failed AI retry | live note stays | ✓ | #60 |
| D corrected severity text | names the projected tier | ✓ | #47 |
| Long fallback label | truncated | ✓ | #66 |
| R from the Scenario Lab | faulty-model run starts | ✓ | #72 |
| First AI note on A | provider HTTP 503 → labelled rules fallback | — | |

Automated: 455 passed, 19 skipped, 1 expected failure; seed 7: 327 / 19 / 1; `scripts/tests` 70 passed (EVIDENCE EV-19).

## Part II (from T3-SH1)

| Check | Expected | Observed | ✓/✗ | Issue |
|---|---|---|---|---|
| Replay I–Q | the advanced fixture is read and analysed | 201 with an empty incident (0 requests, no candidates, no evidence) | ✗ | #49 |

*(I–R rows are added as T3-S4 lands. The automated checks are in `backend/tests/acceptance/test_part2.py`; the fixture facts they rely on are in that folder's README.)*
