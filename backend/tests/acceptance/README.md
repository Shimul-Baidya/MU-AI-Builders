# Acceptance suite (owner: Sher)

Checks our platform against the organisers' cases (`cases-part1.json`), on any fixture seed.

| File | What it does | Needs the backend? |
|---|---|---|
| `test_fixture_contract.py` | Recomputes every case number from the fixture rows: counts, exclusions, rates, burn, amplification, the metric-label path (A.3), and the ground truth the behaviour tests rely on. | No |
| `test_part1.py` | Runs every case A–H through our HTTP API in both readings (`part1` on `fixtures/`, `corrected` on `fixtures/corrected/`) and checks the incident view. | Yes |
| `oracle.py` | Test-only reference math: R1 indicator, ladder (both readings), metric path, amplification. | — |
| `driver.py` | Talks to the platform: the real API (default) or the `selftest` stand-in. | — |

## Run

```bash
cd backend
pytest tests/acceptance -q -rs                          # default seed
../scripts/new_seed_check.sh 7                         # regenerate seed 7, run the same suite
STRICT_ACCEPTANCE=1 pytest tests/acceptance -q          # from Checkpoint 2: "not built yet" fails
ACCEPTANCE_TARGET=selftest pytest tests/acceptance -q   # checks the suite itself, not the product
```

By default the suite reads the repo's `fixtures/` and `tests/acceptance/cases-part*.json`. To run it on other data, set `FIXTURES_DIR` (a fixtures root that holds `corrected/`) and `CASES_DIR`. The script also takes `PYTHON` (for example `PYTHON="py -3.11"` on Windows), `OUT` and `MAKE_FIXTURES`.

If pytest says `PermissionError ... pytest-of-<user>`, add `--basetemp=<any writable folder>`.

A test whose feature is not built yet **skips with the reason** (for example `the incident view has no plan yet`). A `selftest` run is never evidence about the product.

## What the suite needs from the backend (Shimul)

1. `backend/app/main.py` exposes `app` (FastAPI), importable with `backend/` on `sys.path`.
2. `GET /api/healthz` (or `/healthz`) answers 200. The prefix is detected.
3. `POST /replays {scenario, reading, fixtures_dir}` returns `{replay_id, incident_ids}`.
   - `scenario` is the fixture's own `scenario` field.
   - `fixtures_dir` is the root that holds `scenario-*.compact.json` and `corrected/`. With `reading: "corrected"`, read from `corrected/`.
4. `GET /incidents/{id}` returns the MASTER_PLAN §6.1 shape. Field names are as frozen.
5. `GET/PUT /config/slo` has an `objective` key, anywhere in the tree. A PUT recomputes stored incidents (same IDs, no re-ingest).
6. The DB location comes from `DATABASE_URL` (or `DB_PATH`). The suite sets both to a temp file so it never touches the demo DB. After the run it restores `config/*.yaml` byte for byte.
7. `GET /platform/status` exists (case H: readable while the service is down).

## What is checked

Cases are picked by content, never by letter. Names, SHAs, ages and values are read from the fixture, so the suite holds when judges re-seed and rename IDs.

| Check | Applies to | Source |
|---|---|---|
| raw and user-visible counts, rate, SLI, objective | all | R1, cases |
| per-rule removed count, `sli_without`, `explain` names the count | all | R1, additional checks |
| `metric_path_agrees` is true | all | A.3 |
| budget charged on user-visible failures; allowed = (1 − objective) × rps × window_days | all | R1 |
| single-window burn | all | Decision 1 |
| ladder: part1 = tier 1 extrapolated, wider tiers `INSUFFICIENT_DATA`; corrected = clean prior | all | Appendix C, §17 |
| projected page time (A corrected: 02:06:05) | corrected | §17, plan 5.1 |
| SEV-1 if any tier fires; SEV-2 when confined (canary, one pod, shedding); the case's severity | all | plan 5.4, case E |
| chosen candidate = the case's object, field, values; SHA and commit/merge/sync times from the fixture | case states an attribution | case A |
| every field the same commit changed is named (corrected: http1MaxPendingRequests) | same | §17 |
| older revision on the object ruled out | same | case A |
| distinguishing metric: part1 `upstream_cx_overflow`, corrected `upstream_rq_pending_overflow` | pool overflow | case A, §17 |
| every cause claim cites metric, log and span evidence that exists in the view | any claim | additional checks |
| named counters shown with values; amplification (part1 12 % ÷ 4 % = 3) | case lists metrics | case D |
| canary blamed, no SEV-1 | active canary route | case B |
| pod named, blast radius = that pod only, service not blamed | one pod ready=0 | case E |
| HumanRecency HOLD naming principal and age; Emergency HOLD; nothing executed; AWAITING_APPROVAL | `EMERGENCY-` change | case F |
| SelfHeal REFUSE, ESCALATED, controller shown | self-healing controller | case G |
| ESCALATED, no action re-applies the failed value, evidence bundle | failed remediation | case H |
| `/platform/status` readable | failed remediation | case H |
| objective 99.9 % → 99 % recomputes burn, budget and tiers on the same incident, then back | all, part1 | additional checks |

Not automated yet (manual, in `docs/team/TEST_LOG.md`): C's shed rate under corrected, G's flap range and backoff, budget across a restart, rephrasing in the Lab, controlled AI failure. Part II cases come with T3-SH1 (`test_part2.py`).
