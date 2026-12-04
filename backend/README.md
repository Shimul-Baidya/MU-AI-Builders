# Backend: CHA-BAGAN OPS AI

Python 3.12, FastAPI, SQLite (WAL). Hexagonal: `core/` is pure stdlib (enforced by
`tests/test_architecture.py`), `adapters/` talk to the outside world, `app/` wires them.

## Run

```bash
cd backend
uv sync --extra dev                         # or: python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8001  # the frontend's default API_BASE is http://localhost:8001/api
curl -X POST localhost:8001/api/replays -H 'content-type: application/json' -d '{"scenario":"A","reading":"corrected"}'
curl localhost:8001/api/incidents
```

Environment variables (all optional): `DB_PATH` or `DATABASE_URL=sqlite:///...` (default `../data/ops.db`),
`CONFIG_DIR` (default `../config`), `FIXTURES_DIR` (default `../fixtures`), `ALLOWED_FIXTURE_ROOTS`
(extra directories that `POST /replays {fixtures_dir}` may read), `CORS_ORIGINS`, `INSTANCE_ID`.

## Check

```bash
.venv/bin/ruff check . && .venv/bin/pytest -q      # unit + architecture + acceptance (organisers' numbers)
tools/judge_check.sh 7                             # new seed + renamed ids/SHAs/letters + shuffled records
```

`judge_check.sh` is expected to fail `test_fixture_contract::test_ground_truth_present` (the case file pins
the original SHA, which the script renames on purpose). Every Part I product check must pass.

`tests/acceptance/test_part2.py` (Sher, T3-SH1) was written before the Part II features: today 2 pass, 3 skip and
8 fail (I, J, K, L, M, Q). Those 8 are the CP2/CP3 backlog, not regressions; they turn green as T2-S4 and T3-S1..S4 land.

## The chain (`core/pipeline.py`, Pipes and Filters)

| Stage | Module | What it decides |
|---|---|---|
| Observe (R1) | `core/slo/{exclusions,indicator,budget,burn}.py` | User-visible SLI at the edge after configurable exclusions (Specification pattern), per-rule counts and "SLI without this rule", a second metric-label path that must agree, budget, 4-tier multi-window ladder in the chosen reading |
| Classify (R2/R10) | `core/classify.py` | Failure signals from Envoy response flags × reporter, log phrases, metrics; exact host match (fx-rates-service ≠ fx-rates-cache) |
| Attribute (R2) | `core/attribution.py` | Candidates by **mechanism** (field catalogue) on the exact object; gating checks mechanism, direction and binding; timing supports only (Section 17 item 10); co-changed fields; retries are "contributing", never a cause; declines with `missing_evidence` |
| Decide (R3) | `core/blast.py` | Blast radius, internal vs user-visible rate, amplification (per reading), severity from the ladder, never from log volume |
| Plan (R4) | `core/ladder.py` | Ordered recovery ladder with idempotency, reversibility, blast radius; rejected alternatives with reasons |
| Guard (R4/R5) | `core/safety.py` | Chain of Responsibility: HumanRecency, Emergency, SelfHealOwnership, SyncWindow, Idempotency, BlastRadius, Autonomy, Approval. All guards run and are recorded |
| Lifecycle | `core/lifecycle.py` | Section 9 transitions only; anything else raises `InvalidTransition` (409) |
| Explain | `adapters/reasoning/rules.py` | Commit intent + narrative + unknowns from computed facts (advisory; never policy) |

## Decisions (for Nabin's ADRs)

1. **Recompute, don't store results.** The store keeps the exact ingested bytes (`observation_sets`) and an
   append-only event log (SQLite triggers refuse UPDATE/DELETE). `GET /incidents/{id}` re-runs the pipeline
   from the stored bytes with the current config, so changing the objective recomputes everything without
   re-ingest. Status comes from folding the incident's events.
2. **Both readings, chosen per replay.** `reading: part1 | corrected` in the request (default from
   `config/slo.yaml`). part1 extrapolates the 5-minute window into tier 1 and marks wider tiers
   INSUFFICIENT_DATA; corrected assumes a clean prior and projects the page time (A → 02:06:05).
3. **Severity:** SEV-1 when a tier fires **or** is projected to page within
   `severity.projected_page_horizon_minutes` (15). A 14.2 % outage that pages in 65 s is not a SEV-2.
4. **Timing is supporting evidence, not a gate.** Part I scenario A has errors from 02:00 but the commit at
   02:01; we attribute by mechanism and list the contradiction under `unknowns`.
5. **Replay suppression (R5).** The same bytes + reading return the existing incident (`deduplicated: true`)
   and record `replay_suppressed`.
6. **No arbitrary file reads.** `fixtures_dir` must be inside an allowed root; unknown scenarios and record IDs
   return 404 `UNKNOWN_REFERENCE`, never a guess.
7. **Who is human** comes from the fixture (`context.human_principals`) and `safety.non_human_author_patterns`;
   **who owns the object** (self-heal) comes from the environment (`context.controllers`), never from config.

## Endpoints (all under `/api`)

`GET /healthz`, `GET /readyz`, `GET /platform/status`, `POST /replays {scenario, reading?, fixtures_dir?, overrides?}`,
`GET /incidents`, `GET /incidents/{id}`, `GET /incidents/{id}/history` (= `/history/{id}`), `GET /services`,
`GET /revisions?object=Kind/name`, `GET|PUT /config/slo`, `GET /config/agent`, `POST /autonomy {level}`,
`POST /kill-switch {on}`. Errors: `{"error": CODE, "message": text, "detail": {...}}`.

## Not built yet (honest list)

Approvals/execution/verification endpoints (T2-S2/S3), LLM and fault reasoning adapters + output guardrails
(T2-S4, T3-S2), agent loop (T3-S1), Git-PR saga (T3-S3), Part II advanced fixtures (only partially parsed today:
they answer NEEDS_REVIEW), live telemetry adapters (T4-S1), self-observability (T4-S2). DI from
`config/adapters.yaml` is still hard-wired in `app/main.py`.
