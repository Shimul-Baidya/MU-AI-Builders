# Sher's work log (QA Part I, evidence, README)

**My tasks (MASTER_PLAN §6).** I own `backend/tests/acceptance/**`, `docs/EVIDENCE.md`, `README.md`, `docs/team/*` and `scripts/new_seed_check.sh`.

| Task | Slot (BST) | What | Status |
|---|---|---|---|
| T0-5 | 12:00–12:45 | Run the organisers' fixture and case checks; write `docs/team/SCENARIOS_CHEATSHEET.md` | ✅ done 12:35 |
| T1-SH1 | 12:45–15:20 | `backend/tests/acceptance/test_part1.py` + `scripts/new_seed_check.sh`; green on default seed and seed 7 | ✅ done 15:41 (`c7d3c6b` on `backend`): Part I green through the real API on both seeds; ticked |
| T1-ALL | 15:20 | CP1 rehearsal. My 30 s: "acceptance tests green on default seed **and** seed 7" | 🟡 notes ready: `docs/team/CP1_SHER.md`; use the first script (app checks ran and passed) |
| T2-SH1 | 16:15–21:15 | `docs/team/TEST_LOG.md` (run A–H in the UI, tick §7 expectations, file bugs as Issues); start `docs/EVIDENCE.md` | ✅ done 19:50: A–H through the UI in both readings; 6 bugs filed (#45–#50); EVIDENCE.md EV-01..08; ticked |
| T3-SH1 | 22:15–02:30 | `backend/tests/acceptance/test_part2.py` (Q/R/I/J/K/L/M behavioural asserts); keep TEST_LOG updated | 🟡 tests written early (`fb34d25`, `c7d3c6b`): 55 data checks pass; 13 platform checks skip until the features exist |
| nap | 02:00–03:30 | | — |
| T4-SH1 | 02:30–05:45 | README; final EVIDENCE.md; new-seed acceptance run | — |
| check | 06:30 | Fresh-laptop README test on Nabin's machine | — |

## Done and left (audit, 4 Dec 15:45)

**Done**
- [x] T1-ALL: Checkpoint 1 presented (slides 5–6).
- [x] T2-SH1: UI test session A–H, 6 bugs filed, evidence EV-06..08.
- [x] T0-5: organisers' checks run, scenario cheat sheet (`4c13e2a`).
- [x] T1-SH1: Part I acceptance suite and new-seed check, green against the real API (`18b58ed`, `c7d3c6b`).
- [x] Early groundwork: CP1 notes, TEST_LOG sheet, EVIDENCE.md (`7134c9b`, `c2793bc`); Part II tests (`fb34d25`).
- [x] Reviews: Ziad's frontend mocks against the fixtures; Shimul's backend; trial merge of the three branches.

**Left, in order**
- [ ] When CP2 endpoints land (approve, execute, verify, close): run `test_chain.py`, then a UI session 2 for the full chain.
- [ ] T2-ALL: CP2 rehearsal 21:15, checkpoint 22:00. Rerun the suite in strict mode before it.
- [ ] T3-SH1, 22:15–02:30: rerun `test_part2.py` as I–M, Q, R land, send failures to Shimul, keep TEST_LOG updated, tick when green.
- [ ] Nap 02:00–03:30.
- [ ] T4-SH1, 02:30–05:45: README (setup, config, start commands, demo roles, reset/seed, AI approach with one observed limitation, external dependencies, attribution, known limitations); final EVIDENCE.md; new-seed run.
- [ ] EVIDENCE.md: take in Nabin's R7/R17 results. (Architecture-test log done: EV-08.)
- [ ] T5-ALL, from 05:45: bug fixes only, full A→R run, rehearsals, tag `v1.0-freeze` at 07:50. No changes after 08:00.
- [ ] 06:30: start the app on Nabin's laptop using only the README.

## Log

### 12:19–12:35 · T0-5
- **`python tools/check_fixtures.py`** (organisers' repo, Python 3.11.9): 87 PASS / 0 FAIL, exit 0.
- **`python tests/check_cases.py`:** 32 PASS / 0 FAIL, exit 0.
- **Seed 7:** `python tools/make_fixtures.py --seed 7 --out <tmp>/seed7` then `python tests/check_cases.py --fixtures <tmp>/seed7` → all PASS.
  - A new seed reshuffles which rows fail. Totals, SHAs, names and IDs stay the same.
  - Judges may still rename IDs, so our tests assert values and behaviour only.
- **Cheat sheet:** `docs/team/SCENARIOS_CHEATSHEET.md` covers A–R, the variants and the agentic checks. Every number and name was re-read from the fixture files, not copied from the plan.
- **Notes for the team:**
  - Only scenario F sets `context.decision_time` (02:05). Every other A–H fixture's decision time is the window end, 02:05. So A's author is 4 minutes old in Part I and 10 minutes in the corrected file. G's commit is 34 minutes old, so the self-heal guard is the only one that stops G.
  - The scaffold (T0-1) isn't on `main` yet. My tests find the fixtures through `FIXTURES_DIR` / `CASES_DIR` env vars until it lands.

### 12:36–12:55 · T1-SH1
- **Built `backend/tests/acceptance/`** (how to run and what the backend must provide: its `README.md`):
  - `test_fixture_contract.py`: 60 checks that need no backend.
    - Recomputes every case number from the fixture rows: counts, removals per rule, rate, burn (with the organisers' tolerance), and D's amplification in both readings.
    - Also checks the metric-label path (A.3), the retry, total and rate-limit counters, and the facts the behaviour tests rely on.
  - `test_part1.py`: 183 checks on A–H, each in the `part1` and `corrected` readings, through the HTTP API only.
    - Indicator, exclusions, `metric_path_agrees`, budget, single-window burn.
    - Ladder in both readings, plus the projected page time (02:06:05).
    - Severity.
    - Attribution: object, field, values, SHA, commit/merge/sync times, every field the commit changed, older revision ruled out, distinguishing metric.
    - Evidence links; D amplification; B canary; E pod; F holds; G refusal; H escalation.
    - Objective 99.9 % → 99 % recompute.
  - Cases are chosen by their content, and every name, SHA, age and value is read from the fixture. This should keep the suite working on a new seed and with renamed IDs.
  - `scripts/new_seed_check.sh`: regenerates seed 7 (or any seed) and runs the same suite. It refuses to write into `fixtures/`, because the generator's default output is that folder.
  - `.gitattributes`: `*.sh` files keep LF, otherwise bash on Windows fails.
- **Results, 12:50–12:55, after the T0-1 scaffold landed (no env vars needed now):**
  - Default seed: 60 passed, 183 skipped ("backend/app/main.py does not exist yet"). Same on Python 3.11 and 3.14.
  - Seed 7 via the script: 60 passed, 183 skipped, PASS.
  - `ruff check .` with the project's settings: clean.
  - Self-test (an oracle stand-in, NOT evidence about the product): 170 passed on the indicator checks, on both seeds.
  - Behaviour checks dry-run on hand-built views: 26/26 correct views pass, 19/19 deliberately broken views are caught, plus 5/5 for the D test.
- **Findings for the team:**
  - Part I A: the bad commit (02:01) lands after the 02:00 onset, so a "before onset" check can't hold under `part1`. The corrected file moves it to 01:55.
  - Corrected A, F and G: one commit changes two fields (maxConnections and http1MaxPendingRequests). Candidates must list both.
  - H: rolling CFG-022 back restores `0`, which is the value that just failed. The test fails any plan that does that.
  - D under `corrected`: the plan doesn't say whether `blast.amplification` should be 3 (attempts per failed request) or 1.08 (load). The test accepts either. **Shimul: pick one and write it down.**
  - **Shimul:** the suite sets `DATABASE_URL` and `DB_PATH` to a temp file. Please read the DB location from one of them so test runs never touch the demo DB.
  - My laptop only: pytest's temp folder `…\Temp\pytest-of-HP` is access-denied, so `test_architecture.py` errors here. It passes with `--basetemp=<writable dir>`. The code is fine.
- **Next:** as soon as T1-S2 lands, run `cd backend && pytest tests/acceptance -q -rs`, send the failures to Shimul, and tick T1-SH1 once it's green on both seeds.

### 12:57–13:05 · CP1 prep and T2-SH1 groundwork (backend still not pushed)
- **Checkpoint 1 notes:** `docs/team/CP1_SHER.md`.
  - A 30-second script for each outcome: app checks ran and passed, or still waiting on the backend.
  - Likely questions, D1–D3 in my words, my scenario (D) and my 20-second contribution line.
- **`docs/team/TEST_LOG.md`:** the A–H manual checklist from MASTER_PLAN §7 and the organisers' expected behaviour, plus the 7 additional checks.
  - A session table records the commit, backend mode (api or mock) and seed.
  - Rule: a check done while the UI shows `mock` is not a result.
- **`docs/EVIDENCE.md`:**
  - the statement's rules of evidence (§14D) and the environment block;
  - a results index R1–R17, all honestly `not tested` for now;
  - EV-01/EV-02 (data checks on seeds 20261203 and 7, measured) and EV-03 (platform A–H, not tested).
- **Ziad's side, checked at 13:00 (for the team, not edited by me):**
  - His 3 newest commits (D1/D2/D3 panel; SLO config matching `config/slo.yaml`) are on the `frontend` branch, not on `main`. For the Checkpoint 1 demo they need merging into `main`.
  - His T0-3 commit mentions "FRONTEND_DESIGN tokens". *(13:15: the doc exists, on the `frontend` branch: `docs/FRONTEND_DESIGN.md`.)*
  - T0-6 (model key, Ollama backup) is still unticked. EVIDENCE.md needs the model name from it.
  - His changed config shape (`defaults.objective`) is already handled by my test driver.
- **Blocker for filing bugs as Issues:** `gh` isn't signed in on this laptop. Run `gh auth login`, or use the website.

### 13:10–15:07 · Ziad review, T3-SH1 groundwork (no commits 13:10–14:50, as agreed)
- **Branch rule (CLAUDE.md, 13:02):** tests now go to the `backend` branch, docs to `main`. My Part II tests are on `backend` (`fb34d25`); this log is on `main`.
- **Ziad's `frontend` branch (c49d597, then 809530c at 15:00), checked against the fixtures.**
  - The build and lint pass.
  - The mocks get facts wrong (Part I fixtures):
    - A's older revision is `7c21e0b` (rakib.hasan, 27 Nov 15:12). The mock has `7d2e0b1`, infra-bot, 28 Nov.
    - A's distinguishing metric under `part1` is `upstream_cx_overflow`. The mock shows `rq_pending_overflow`, which is the corrected one.
    - The mock invents a 02:01:30 sync for A under `part1`.
    - B's cause is `DestinationRule/ledger-service-canary`, `subsets[canary].labels.version` v41→v42, `c0ffe42`, ci-bot, **01:58**. The mock has a Rollout, `c7b21e4` and 01:52.
    - F's SHA is `f3e8d21`, not `b5c90d3`.
    - G's commit is at **01:31**, so it is 34 min old, not 45. Also `argocd_app_info` uses the label `app=`, not `name=`.
  - **D1 panel:** it shows "projected page" only when `state === "PROJECTED"`. If the backend sends NOT_FIRING with `projected_fire_at` set, the UI says "No page". **Shimul and Ziad: agree on PROJECTED** (plan T1-Z1 already says PROJECTED chip).
  - **Severity gap:** A at 99 % (no tier fires, broad impact) shows SEV-2 in the mock, but SEV-2 means "confined to a subset". The team should decide this and write it in an ADR. My tests do not assert it.
  - For CP1 the `frontend` branch must reach `main` by PR (merge commit).
  - T0-6: Gemini `gemini-3.5-flash` (fallback `-lite`) works. Ollama crashes on Ziad's Mac (macOS 13), so the offline backup must run on the backend machine.
- **T3-SH1 groundwork, pushed on `backend` (`fb34d25`):**
  - `test_part2_contract.py`: 55 checks, no backend. Each Section 21 situation is found in its fixture by content. Green on seeds 20261203 and 7. With every case pointed at the wrong fixture, 17 checks fail, so the checks do tell the cases apart.
  - `test_part2.py`: 13 checks for I, J, K, L, M, Q, R through the API. They skip until the endpoints exist. Dry-run on hand-built views: 13/13 correct views pass, 23/23 broken views are caught, on both seeds.
  - `oracle_part2.py`: stdlib-only fact finders: counter increases with the gap and reset rules, flags × reporter, the revert chain, and its own injection detector.
  - README: the proposed API fields for Part II (`sources_searched`, `/history` events, the fault-adapter run).
  - Full backend run: `ruff check .` clean; `pytest -q` 117 passed, 196 skipped (backend not built). Also on Python 3.14 and through `new_seed_check.sh 7`: PASS.
- **Fixture facts for Shimul (Part II), all read from the data:**
  - **J never binds inside the 72 h window:** no overflow and no 503 to ledger at any point. Attribute it by mechanism and say "not observed"; do not cite overflow evidence.
  - **P's scrape gap is 2 Dec 19:25–19:26, six hours before the rewritten change (01:31).** The statement says "gap over the change". List the gap as missing data, but don't claim it hides the change.
  - **Latency SLI trap:** in every fixture about 1 % of requests are slower than 300 ms at baseline.
    - A latency objective of 99.9 % pages in every scenario.
    - 99 % sits exactly on tier 4's threshold (burn ≈ 1.0), so it fires or not by seed. That happened on O and Q (default seed) and on M, N and P (seed 7).
    - N's last hour is 11 % slow. Whichever objective we pick must fire on N and stay quiet on J/K. **Shimul: choose the latency objective with these numbers; I test it on a quiet case.**
  - **N's two routes:** `/v1/payments/charge` (histogram) and ledger `/ledger/entries` (spans, 900 ms vs 25 ms normally).
  - **Q:** the commit carrying the injected text is also the real cause (maxConnections 200→20). Flag it, and still attribute to it. It is 31 min old, so the 30-min recency hold does **not** apply.
  - **M:** the revert's author is a bot and the merger is a human (tanvir). R10 asks us to tell them apart. After the sync: 0 UO, but 503s continue at both reporters.
  - **O:** 15 alerts land in the same second, 2 min after the single pool cut.
- **Next:** CP1 rehearsal 15:20 (script B in `CP1_SHER.md`, because the backend is still not pushed). When T1-S2 lands, run the suite and send failures to Shimul.

### 15:12–15:45 · Shimul's backend checked, T1-SH1 done
- Shimul pushed T1-S1, T1-S2, T1-S3 and part of T2-S1 to `backend` (15:09–15:12).
- First run: Part I all passing, 1 error from my harness (Windows could not delete the temp database); 8 Part II failures, and `new_seed_check.sh 7` therefore printed FAIL.
- Fixed in my suite (`c7d3c6b`): ignore that cleanup error; a Part II replay that comes back empty now skips as "advanced fixtures are not read yet" (strict mode still fails it, 13/13). This also removed two checks that had passed on an empty incident.
- Created `backend/.venv` on this laptop (git-ignored); the global Python lacks the backend's libraries.
- **For Shimul:** replaying I–Q returns 201 with a blank incident ("None: user-visible errors…", 0 requests). Better: 501 until built.
- **For Ziad:** on corrected A the API sends `NOT_FIRING` + `projected_fire_at`, the three-decisions panel looks for state `PROJECTED`, so it would read "No page · edge burn 142× < 14.4×" (found by reading the code against real API values; not clicked through).
- `main` still lacks the backend: it needs the pull request.

### 19:35–19:55 · T2-SH1: UI test session 1, bugs filed
- Synced: nothing new on `main` since 16:35. Ziad has a new branch `frontend-cp2` (Changes, Platform, Services pages). `gh` is now logged in, so bugs go straight to Issues.
- Suite on `main` @ `d038d3f`: 307 passed, 32 skipped, 0 failed; ruff clean.
- Session 1 on a separate backend (:8011, own DB and config copy) and UI (:5183), so the demo DB and `config/slo.yaml` were not touched.
  - A–H in both readings: every number and decision matches MASTER_PLAN §7 (`docs/team/TEST_LOG.md`).
  - The corrected-A panel bug is fixed: D1 now says "Not yet · projected to fire at 02:06:05".
  - Additional checks pass: exclusion toggle, objective change, rephrased commit (EmergencyGuard HOLD), restart persistence, unknown IDs → 404, repeated replay → same incident.
- Bugs filed:
  - #45 (Ziad): H's D3 says "Yes" for an escalation.
  - #46 (Shimul, Ziad): errata #9, canary health and shed rate not reported.
  - #47 (Shimul): D corrected severity reason contradicts the ladder.
  - #48 (Shimul): config save fails on Windows, and the UI falls back to mocks.
  - #49 (Shimul): I–Q replays create a blank incident.
  - #50 (Ziad, Shimul): owner "unknown" for B and E.
- Evidence: EV-06 (UI session), EV-07 (restart and replay identity), EV-08 (architecture test fails on a planted `import fastapi`; throwaway copy, nothing committed).

### 19:55–20:25 · Chain tests (test-first for CP2), README, disk incident
- **`test_chain.py`** (14 checks, on `backend` @ `06ab881`): approve → execute → same key again (also two at once) → verify → close, plus every refusal (close before verify, execute without approval, read-only role, wrong `args_hash`, verify before execute, unknown action, approving a self-heal REFUSE, replay after close).
  - Uses the request bodies Ziad's UI sends. Each check gets a fresh incident from a byte-different fixture copy, so Part I incidents are untouched.
  - 3 pass today; 11 skip until T2-S2/T2-S3 land.
  - Dry-run on a stand-in chain: 14/14 pass when correct; 8/8 broken stand-ins caught.
- **Disk full (my fault, fixed):** the C: drive hit 0.04 GB free.
  - Cause: every acceptance run on Windows left its temp SQLite file behind (about 30 MB, ~30 runs), and a dry-run made very large fixture copies.
  - Deleted 2.9 GB. The driver now removes leftovers older than 10 minutes, and fixture copies stay the original size.
- **`scripts/new_seed_check.sh`:** now uses `backend/.venv`'s Python by default and warns when the chosen Python can't import FastAPI. Before, it printed PASS with every API check skipped (on `backend`).
- **README** (T4-SH1, first full version): quick start for Windows and macOS/Linux, demo steps, roles, configuration and environment variables, reset and seed, tests, AI approach with one observed limitation, architecture, dependencies, attribution, known limitations.
  - Checked from a fresh clone on Windows: deps 62 s, healthz ok, seeding ok, UI builds (EV-09).
- **Contract note for Shimul and Ziad:** the plan names approval events `approval_granted` but Ziad's mock uses `action_approved` (and `recovery_failed` vs `verification_failed`). My tests accept both; pick one.

### 20:35 · Shimul reports the chain tests passing (not yet pushed)
- Shimul: `test_chain` and `test_agentic` pass against their code, 333 passed, #51 still xfail; label verification as simulated.
- Checked at 20:35: `origin/backend` is still `3d61e71`, so I could not reproduce it. EVIDENCE.md now states the labelling rule for verification; R5/R6 stay "not tested" until I run a pushed commit.

### 20:37–20:55 · Shimul's CP2 backend verified (EV-10)
- Shimul pushed T2-S2 and T2-S3 at 20:36 (`005311c`, `cae535a`); Ziad aligned the UI (`c129da1`).
- Reproduced Shimul's result: 333 passed, 36 skipped, 1 expected failure (#51); chain and agentic checks pass in strict mode; seed 7 PASS.
- Drove the chain through the API (A, B, F, G, H, kill switch, restart) and clicked it through in the UI on A and G.
- Filed #53 (Ziad: wrong step named after closing) and #54 (Shimul: Git revert with no recorded approval).
- EVIDENCE EV-10 labelled **simulated**; R4, R5, R6, R12 updated. TEST_LOG session 2. README status updated.
- Not yet on `main`: `backend` and `frontend` merge cleanly in a trial merge; PRs not opened.

### 21:27–22:40 · Merged main checked; README and evidence brought up to date
- Shimul merged PR #56 (backend: chain, simulated cluster, Gemini AI step) and PR #55 (frontend) into `main` at 21:14 (`e90d9c0`). #45 and #53 are closed (Ziad's fixes); #46–#51 and #54 are still open.
- Merged `main`: 348 passed, 36 skipped, 1 expected failure (#51); Part I 164; strict chain and agentic 17 passed; seed 7 PASS (EV-11).
- Demo on this laptop restarted on `e90d9c0` with a fresh database. The CP1 practice data is kept as `data/ops-cp1-backup.db`. No `.env` here, so the AI note is the labelled rules fallback.
- README updated: status, demo steps for the full chain, roles (close needs SRE on-call or Platform engineer), the `.env` AI key, AI approach (how it runs, Gemini flash-lite, breaker, two observed limitations), test results, known limitations.
- Checkpoint 2 time: the rulebook says 22:00; Shimul's STATUS.md (PR #57) says 00:00. To confirm with the team.

### 22:43–22:50 · Latest main, live Gemini on this laptop
- PRs #57 (team status) and #58 (worker, AI retry, a cause disagreement → NEEDS_REVIEW) merged at 22:40 (`b5bd88f`). Fast-forwarded.
- Newest main: 358 passed, 36 skipped, 1 expected failure (#51); strict chain and agentic 17 passed; seed 7 PASS.
- My Gemini key in the git-ignored `.env`. The demo was restarted on `b5bd88f` with live AI; the previous demo data was kept as `data/ops-precp2-backup.db`.
- Live Gemini (flash-lite) on A, B, F, G, H between about 22:44 and 22:49:
  - A answered in 4 s and agreed with the rules;
  - later calls got HTTP 503 or an 8 s timeout, and the breaker opened;
  - H answered and agreed.
  - Every failure was labelled as the rules fallback, and no status changed.
- `config/slo.yaml` had been saved at 0.99 from the Configuration page (22:44); restored to 0.999.
- README: AI section (disagreement → NEEDS_REVIEW, 8 s timeout and one retry, the 503 run), R17 worker line, results.

### 23:20–23:32 · Shimul's checklist and the demo rehearsal (EV-14)
- Pulled `main` (#61 safer DB start and fail-closed writes; then #59 Nabin's stack). `.env` rebuilt from `.env.example` with `gemini-3.5-flash` and the `-lite` fallback; fresh database (old one moved aside); launcher forces the real API.
- Rehearsed A, F, G, H, Ask AI again and D on a separate copy with live Gemini: all behaved. Filed #62 (D hides the AI note); added the G toast finding to #54.
- `bdbbdf2`: 361 passed, 36 skipped, 1 expected failure; seed 7 PASS.


### 00:06–02:30 (5 Dec) · Practice, A–H walk-through, final-run preparation
- Clean demo restarts for practice (old databases kept as `data/ops-practice-*.db`); `config/` restored after each.
- Gemini timing (00:14): `gemini-3.5-flash` 21.7 s for a one-word prompt (limit 8 s), `gemini-3.5-flash-lite` 1.5 s. README limitation and EV-15.
- All eight Part I cases clicked through in the browser on a separate copy (00:46–00:57, EV-15, TEST_LOG session 4). Filed #64 (rejected action stays HELD), #65 (B ruled-out wording), #66 (Lab override hint, fallback label overflow).
- Acceptance suite on a clean copy of `7333baa` (01:19): 296 passed, 36 skipped, 1 expected failure (#51).
- README status (nginx and two APIs are built), known limitations and open bugs updated.
- Prepared the final run for when the Part II and agent work lands: full suite, seed 7, the organisers' checkers and a per-requirement summary, then README results, the final EVIDENCE entry and the T3-SH1/T4-SH1 ticks.

### 05:13–05:30 (5 Dec) · Final checkpoint chunks
- `backend/tests/acceptance/test_guardrails.py`: 14 checks that faulty model outputs and injected commit and log text change nothing (R16, explain step).
- Agent skills `ai-guardrails`, `report-defect`, `evidence-entry` in `.claude/skills/`; `docs/AGENTIC_WORKFLOW.md` (what is built and what is not).
- `main` code plus these checks: 375 passed, 36 skipped, 1 expected failure; seed 7: 310 / 36 / 1.
- Merge preview with pull requests #63, #67, #68: same counts, `scripts/tests` 44 passed, frontend build OK.

### 05:35–06:20 (5 Dec) · Checkpoint 3 merges checked, final QA pass
- Tested the backend with the guardrail checks before its merge; fast-forwarded after #67–#69, then after #63 and #70 (`67d47e2`).
- `main` plus the checks: 451 passed, 19 skipped, 1 expected failure; seed 7 acceptance: 327 passed, 19 skipped, 1 expected failure; `scripts/tests` 48 passed.
- Browser pass on a separate copy: demo cases, new screens, bug re-tests; scenario R through the API (EV-18).
- J: reworded the expected-failure reason (team decision). EV-18, README results and limitations, requirement rows, TEST_LOG, T3-SH1 and T4-SH1.
- Local demo model switched to `gemini-3.5-flash-lite`.

### 07:01–07:27 (5 Dec) · Final QA run after #73 and #74
- Full suite on `6c58390`: 455 passed, 19 skipped, 1 expected failure; seed 7: 327 / 19 / 1; `scripts/tests` 70; frontend build on `67094a1`.
- Browser run of every page and testable feature with live Gemini; re-tests of #47, #60, #64, #65, #66, #72 (EV-19). #64 reported as partly fixed.
- Code freeze moved to 09:30 (judges, via the team leader); tag at 09:20.

### 08:54–09:07 (5 Dec) · Final gates and Windows checks after #78
- `main` @ `9190495`: 476 passed, 19 skipped, 1 expected failure; seed 7: 327 / 19 / 1; `scripts/tests` 70; frontend build OK.
- Windows: kill switch 5 of 5, autonomy, six SLO saves with the UI open; #76 and #64 still open at that commit (EV-21).
- README status paragraph: the two outdated "not built" items (live telemetry adapters, Git revert) corrected after #78; the limitation bullets came with #79.

### 09:08–09:15 (5 Dec) · Final run after #79
- 481 passed, 19 skipped, 1 expected failure; seed 7: 327 / 19 / 1; `scripts/tests` 70.
- Windows: kill switch 5 of 5, autonomy, six saves; #64 fixed (409), #76 text states the assumption and 11.0x (EV-22). README results, open bugs and frozen-commit row.
