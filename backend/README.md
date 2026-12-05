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

**R17 (two instances, separate worker).** Both API instances share one database; the worker is a separate process:

```bash
DISPATCH_INLINE=0 INSTANCE_ID=api-1 .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8001
DISPATCH_INLINE=0 INSTANCE_ID=api-2 .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8002
WORKER_ID=w1 .venv/bin/python -m worker.run       # then nginx with ../stack/lb/nginx.conf on :8080
```

Without `DISPATCH_INLINE=0` (development), each API process dispatches the outbox itself; it is still safe
with two instances, because a claim is atomic and the effect is recorded once.

Environment variables (all optional): `DB_PATH` or `DATABASE_URL=sqlite:///...` (default `../data/ops.db`),
`CONFIG_DIR` (default `../config`), `FIXTURES_DIR` (default `../fixtures`), `ALLOWED_FIXTURE_ROOTS`
(extra directories that `POST /replays {fixtures_dir}` may read), `CORS_ORIGINS`, `INSTANCE_ID`, `DISPATCH_INLINE`
(`0` = a separate worker dispatches), `WORKER_ID`, `SQLITE_BUSY_TIMEOUT_MS` (default 10000: how long a write
waits for the shared store's lock before it is refused). The model provider is read from the repo-root `.env`
(`LLM_ENDPOINT`, `LLM_MODEL`, `LLM_API_KEY`; only `LLM_*` keys are read); without a key the rules adapter
answers, labelled `rules (fallback: LLM not configured in .env)`. Tests always run without a key.

## Check

```bash
.venv/bin/ruff check . && .venv/bin/pytest -q      # unit + architecture + acceptance (organisers' numbers)
tools/judge_check.sh 7                             # new seed + renamed ids/SHAs/letters + shuffled records
```

`judge_check.sh` is expected to fail `test_fixture_contract::test_ground_truth_present` (the case file pins
the original SHA, which the script renames on purpose). Every Part I product check must pass.

Part II acceptance checks (Sher, T3-SH1) were written before the Part II features. They skip while a feature is
missing ("advanced fixtures are not read yet") and fail once it answers wrongly; `STRICT_ACCEPTANCE=1` turns the
skips into failures. The decision chain (`test_chain.py`) and autonomy checks (`test_agentic.py`) pass.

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
| Commands (R5/R6) | `core/commands.py` | Attribution review, approvals bound to an args hash, execute (fields → 404 → idempotency → approval → state), verification outcome, closure, resume; every refusal is an event |
| Verify (R6) | `core/verify.py` | Simulated post-action window: `cause_removed` (live value = intended) separate from `symptom_resolved` (SLI ≥ objective for the hold) |
| AI step (R7/R16) | `app/ai.py`, `adapters/reasoning/{llm,prompts,breaker}.py`, `core/agent/{guardrails,injection}.py` | Gemini explain step in the background; output guardrail; flash-lite retry; breaker; labelled rules fallback; cause disagreement → NEEDS_REVIEW |
| Dispatch (R17) | `app/main.py` `dispatch_pending`, `worker/run.py`, `adapters/remediation/simulated_cluster.py` | Outbox claimed with a lease; effect recorded once; simulated cluster, Argo self-heal and Git PR saga (labelled simulated) |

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
`POST /kill-switch {on}`, and per incident `POST /incidents/{id}/attribution | approvals | actions | verification |
closure | resume | explain`, `GET /incidents/{id}/cluster`. Errors: `{"error": CODE, "message": text, "detail": {...}}`;
409 codes: APPROVAL_REQUIRED, RECENT_HUMAN_CHANGE, SELF_HEAL_CONFLICT, KILL_SWITCH_ON, INVALID_TRANSITION,
VERIFICATION_REQUIRED, NOTHING_TO_CONFIRM; 403 FORBIDDEN_ROLE; 404 UNKNOWN_REFERENCE; 503 STORE_UNAVAILABLE
(fail-closed: the store cannot be written, so nothing is executed or queued; `/readyz` is 503 too). Every response carries
`x-served-by: <instance>`.

## Not built yet (honest list)

The gitops variants of the Git saga (T3-S3), `/slo/advanced/{scenario}` and backend rule export (T3-S5; the
evaluator is at `/incidents/{id}/slo/counters`), analysing an incident from live telemetry (T4-S1; the live
adapters answer `/telemetry` only), an own SLO, dead-man's switch and alert engine (T4-S2), fixture-against-live
contract tests (T4-S4). The Git saga (`remediation: git_pr`) and Git change events work on a local repository;
the default remediation is the simulated cluster.
