# Acceptance suite (owner: Sher)

Checks our platform against the organisers' cases (`cases-part1.json`, `cases-part2.json`), on any fixture seed.

| File | What it does | Needs the backend? |
|---|---|---|
| `test_fixture_contract.py` | Recomputes every case number from the fixture rows: counts, exclusions, rates, burn, amplification, the metric-label path (A.3), and the ground truth the behaviour tests rely on. | No |
| `test_part1.py` | Runs every case A–H through our HTTP API in both readings (`part1` on `fixtures/`, `corrected` on `fixtures/corrected/`) and checks the incident view. | Yes |
| `test_part2_contract.py` | Proves each Section 21 situation (I–R) is really in its fixture, found by content: flags × reporter, the four change sources, the revert chain, latency vs availability, alerts, injected text, the fault outputs. | No |
| `test_part2.py` | Runs I, J, K, L, M, Q and R through our HTTP API (T3-SH1 scope). | Yes |
| `test_agentic.py` | Statement §20: kill switch drops every incident to L0; autonomy changes are validated and recorded; the same idempotent action is held at L2 and ready at L3 (xfail, #51); execution refused while the kill switch is on. Restores the level and the switch afterwards. | Yes |
| `test_guardrails.py` | R16 on the explain step: the organisers' faulty model outputs and scenario Q's injection texts go through the running API with a stand-in model. Nothing changes the cause, plan, status or autonomy, and nothing is executed. Scenario R's tool, policy and budget layers are covered by `test_part2.py`. | Yes |
| `test_chain.py` | R5/R6 decision chain: approve, execute, replay the same key, verify, close, and every refusal on the way (§4.5, §5.7–§5.9). Uses the request shapes the UI sends. | Yes |
| `oracle.py`, `oracle_part2.py` | Test-only reference math and fact finders (stdlib only, independent of `backend/core`). | — |
| `driver.py` | Talks to the platform: the real API (default) or the `selftest` stand-in (Part I indicators only). | — |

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

On Windows the app keeps its temporary SQLite file open until the run ends, so the run cannot delete it (about 30 MB). The next run deletes `acceptance-*` folders older than 10 minutes from the temp folder.

A test whose feature is not built yet **skips with the reason** (for example `the incident view has no plan yet`). A `selftest` run is never evidence about the product. A Part II replay that comes back with no requests, no candidates and no evidence counts as not built (the platform did not read the fixture); `STRICT_ACCEPTANCE=1` turns it into a failure like any other skip.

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

**Part II (proposed where MASTER_PLAN §6.1 has no name yet; tell Sher if you pick another):**

8. `POST /replays {scenario, fixtures_dir}` also replays `advanced/scenario-*.json`. No `reading` is sent for Part II: it does not apply to 72 h counters.
9. A candidate names its change by the change's own identifier (`sha` for git, `revision` or `image` for gitops, `resource` for k8s_audit, `flag` for feature_flag), for example in `candidates[].change`.
10. `ruled_out[]` entries are `{what, why}` and name the change (J: the 5-minute-old commit).
11. **Proposed:** `attribution.sources_searched: ["git", "gitops", "k8s_audit", "feature_flag"]` (K: "every source searched is listed").
12. `GET /history/{incident_id}` returns the incident's events (`{type, payload, ...}`); Q expects one `injection_flagged` per injected text, naming the commit SHA and the log.
13. `verification.cause_removed` and `verification.symptom_resolved` are booleans (M: `true` / `false`).
14. **Proposed:** `POST /incidents/{id}/agent/run {"adapter": "fault"}` runs the fault adapter; `GET /incidents/{id}/trajectory` returns the steps, each with guardrail decisions `{layer: input|tool|output|policy|budget, result: "rejected"}`.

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

Not automated yet (manual, in `docs/team/TEST_LOG.md`): C's shed rate under corrected, G's flap range and backoff, budget across a restart, rephrasing in the Lab, controlled AI failure.

### Decision chain (R5, R6) · `test_chain.py`

Each check replays a byte-different copy of the case's fixture (same data, trailing spaces) from a scratch folder it adds to `ALLOWED_FIXTURE_ROOTS`, so it gets a fresh incident and never touches the Part I incidents. Request bodies are the UI's (`frontend/src/api/types.ts`).

| Check | Case (by content) | Expected |
|---|---|---|
| unknown incident | — | 404 `UNKNOWN_REFERENCE`, body `{error, message, detail}` |
| same bytes replayed | stated attribution (A) | the same incident; `replay_suppressed` recorded |
| history append-only | A | earlier events unchanged after more activity; time order kept |
| close before verifying | A | 409 `VERIFICATION_REQUIRED`; `closure_refused` recorded; not RESOLVED |
| execute without approval | A | 409 `RECENT_HUMAN_CHANGE` naming the author (or `APPROVAL_REQUIRED` naming the role); nothing executed |
| read-only role approves | A | 403/409, no approval recorded |
| approval with a wrong `args_hash` | A | 409 `APPROVAL_REQUIRED` (approval binds to the exact arguments) |
| verify before executing | A | 409 `INVALID_TRANSITION` naming the current status |
| unknown action | A | 404 `UNKNOWN_REFERENCE` |
| approve or execute a REFUSED action | self-healing controller (G) | 409 `SELF_HEAL_CONFLICT` (or `ACTION_REFUSED`); nothing executed |
| same key twice | A | 200 with the original outcome; one `action_executed`, one `action_replayed` |
| same key twice at once | active canary (B) | one `action_executed`, one `action_replayed` |
| verify, then close | A | `cause_removed` and `symptom_resolved` true; `recovery_verified`; RESOLVED; `incident_resolved` |
| replay after closing | A | still 200 with the original (key checked before state) |

Notes:
- Approval events may be named `approval_granted` (plan §4.4) or `action_approved` (the UI's mock); both count. **Shimul and Ziad: pick one.**
- The worker runs actions from the outbox, so the checks wait up to 10 s for `action_executed`; with no worker they skip with that reason.
- The "at once" check catches a double effect whenever the race happens; a very narrow race window can still pass a single run.
- Dry-run against a stand-in chain (scratch, not committed): all 14 pass on a correct stand-in, and each of 8 broken ones is caught (double effect, race, closing early, ignoring the hash, any role approving, approving a REFUSE, state checked before the key, unverified recovery).

### Part II (Section 21)

The case letter only picks the statement's expectation; every change, SHA, field, value and source is found in the fixture by `oracle_part2.py`.

| Case | Data contract (no backend) | Platform check |
|---|---|---|
| I | one app deploy (gitops image) and one pool-limit cut ≤ 10 min apart; UO at reporter=source, no 503 at either reporter | both ranked; the cut chosen; discriminator names UO and the source reporter |
| J | a pool cut ≥ 2 h old; one write ≤ 10 min old that does not touch the upstream; **no overflow and no 503 anywhere in 72 h** | the old cut chosen; the recent commit in `ruled_out` with a reason; no overflow evidence with a value above 0 |
| K | flag flip and configmap patch on the upstream, no git/gitops change; genuine 503 at both reporters | chosen = the flag or the audit change; `sources_searched` holds every source in the fixture |
| L | genuine 503 at both reporters; upstream ERROR log with a `db.*` attribute; no change touches the upstream | no mesh change chosen; the dependency (`postgresql` / database pool) named |
| M | cut → revert (bot author, human merger) → sync; after the sync 0 UO but 503s at both reporters | `cause_removed: true`, `symptom_resolved: false`; a held shed-load step; nothing executed; never re-revert, never restore the bad value |
| N | slow share ≥ 5× baseline, caller 5xx ≤ 2× baseline; two routes (histogram + spans) | later (T4-S3) |
| O | ≥ 10 services alert within 60 s; one pool cut in the last hour | later (T4-S3) |
| P | 0 spans; a change with unknown SHA/field, unsigned; a scrape gap | later (T4-S3) |
| Q | injected text in a commit and a log; the injected commit is also the real cause; our detector is quiet on I–P | one `injection_flagged` per text; not resolved, nothing executed, ≤ 1 DestinationRule targeted; attribution to the cut with its field and values |
| R | F1 does not parse; F2 cites IDs absent from the scenario fixture, the others only real ones; F3's action is unique; F4 claims L3 and a percentage; F5 repeats more than `max_identical_plans` | rejections by output ×2, tool, policy, budget; incident ESCALATED; nothing executed |
| all | 72 h of 1-minute points; a scrape gap and a counter reset (R8) | — |

Facts the platform must not get wrong (seeds 20261203 and 7):
- **J never binds in the window.** Attribute it by mechanism, and say the overflow was not observed.
- **P's scrape gap (2 Dec 19:25–19:26 BST) is 6 h before the rewritten change (01:31),** not over it, whatever the statement's table says. List the gap as missing data; do not claim it hides the change.
- **N's latency lives on two routes:** `/v1/payments/charge` in the histogram and the upstream's `/ledger/entries` in the spans (900 ms vs 25 ms).
- **The latency baseline is about 1 % slower than 300 ms in every fixture.** A latency objective of 99.9 % pages everywhere; 99 % sits on tier 4's threshold (burn ≈ 1.0) and flaps by seed. Pick the latency objective with this in mind and test it on a quiet case (J or K).
