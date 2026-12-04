# Sher's work log (QA Part I, evidence, README)

**My tasks (MASTER_PLAN §6).** I own `backend/tests/acceptance/**`, `docs/EVIDENCE.md`, `README.md`, `docs/team/*` and `scripts/new_seed_check.sh`.

| Task | Slot (BST) | What | Status |
|---|---|---|---|
| T0-5 | 12:00–12:45 | Run the organisers' fixture and case checks; write `docs/team/SCENARIOS_CHEATSHEET.md` | ✅ done 12:35 |
| T1-SH1 | 12:45–15:20 | `backend/tests/acceptance/test_part1.py` + `scripts/new_seed_check.sh`; green on default seed and seed 7 | 🟡 suite pushed 12:55. Fixture checks green on both seeds. Platform checks wait for T1-S2 (`backend/app/main.py`) |
| T1-ALL | 15:20 | CP1 rehearsal. My 30 s: "acceptance tests green on default seed **and** seed 7" | 🟡 notes ready: `docs/team/CP1_SHER.md` (two scripts: app checks ran / not yet) |
| T2-SH1 | 16:15–21:15 | `docs/team/TEST_LOG.md` (run A–H in the UI, tick §7 expectations, file bugs as Issues); start `docs/EVIDENCE.md` | 🟡 sheets ready early (13:05): TEST_LOG checklist A–H + additional; EVIDENCE.md with EV-01..03. UI runs start 16:15 |
| T3-SH1 | 22:15–02:30 | `backend/tests/acceptance/test_part2.py` (Q/R/I/J/K/L/M behavioural asserts); keep TEST_LOG updated | — |
| nap | 02:00–03:30 | | — |
| T4-SH1 | 02:30–05:45 | README; final EVIDENCE.md; new-seed acceptance run | — |
| check | 06:30 | Fresh-laptop README test on Nabin's machine | — |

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
  - His T0-3 commit mentions "FRONTEND_DESIGN tokens", but no such doc is in the repo or the plan.
  - T0-6 (model key, Ollama backup) is still unticked. EVIDENCE.md needs the model name from it.
  - His changed config shape (`defaults.objective`) is already handled by my test driver.
- **Blocker for filing bugs as Issues:** `gh` isn't signed in on this laptop. Run `gh auth login`, or use the website.
