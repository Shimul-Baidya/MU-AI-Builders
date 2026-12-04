# Sher's work log (QA Part I, evidence, README)

**My tasks (MASTER_PLAN §6).** I own `backend/tests/acceptance/**`, `docs/EVIDENCE.md`, `README.md`, `docs/team/*` and `scripts/new_seed_check.sh`.

| Task | Slot (BST) | What | Status |
|---|---|---|---|
| T0-5 | 12:00–12:45 | Run the organisers' fixture and case checks; write `docs/team/SCENARIOS_CHEATSHEET.md` | ✅ done 12:35 |
| T1-SH1 | 12:45–15:20 | `backend/tests/acceptance/test_part1.py` + `scripts/new_seed_check.sh`; green on default seed and seed 7 | ⏳ next |
| T1-ALL | 15:20 | CP1 rehearsal. My 30 s: "acceptance tests green on default seed **and** seed 7" | — |
| T2-SH1 | 16:15–21:15 | `docs/team/TEST_LOG.md` (run A–H in the UI, tick §7 expectations, file bugs as Issues); start `docs/EVIDENCE.md` | — |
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
