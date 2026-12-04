# File map: what lives where, and where to point a judge

Read this once and you can find the file behind any judge question. Section 1 shows the tree. Section 2 follows one request through the code. Section 3 is folder by folder. Section 4 maps "judge asks X" to "open file Y".

---

## 1. The tree at a glance

```
MU-AI-Builders/
├── CLAUDE.md                 rules for everyone (hexagon, no hard-coding, branches, history)
├── README.md                 setup and credits
├── .env.example              secret names with placeholders (real .env is git-ignored)
├── config/                   ALL behaviour knobs (objective, ladder, exclusions, safety, autonomy, adapters)
├── fixtures/                 organisers' recorded telemetry: A–H, corrected/, advanced/ (I–Q), agentic/ (R)
├── backend/                  Python 3.12 + FastAPI (Shimul)
│   ├── core/                 the brain: pure Python, no frameworks (tested)
│   ├── adapters/             plugs: fixtures loader, SQLite store, rules reasoner, YAML config
│   ├── app/main.py           FastAPI wiring: every /api endpoint
│   ├── worker/               (empty) outbox worker, CP2+
│   ├── tests/                unit, architecture, acceptance (Sher)
│   └── tools/                judge rehearsal: new seed + renamed IDs
├── frontend/                 React + TypeScript + Vite (Ziad)
├── docs/                     statement, plan, ADRs, C4, team notes, deck
├── tests/acceptance/         organisers' answer keys: cases-part1.json, cases-part2.json
├── tools/                    organisers' tools: fixture generator, checkers, OTLP replayer
├── stack/                    organisers' telemetry stack: Collector, Prometheus, Loki, Tempo, Grafana, nginx (Nabin)
├── scripts/                  team scripts (new_seed_check.sh)
└── .github/scripts/          create_task_issues.py (board from MASTER_PLAN §6)
```

**Branches:**
- `main`: docs, plans, shared assets, and what we demo.
- `backend` (Shimul), `frontend` (Ziad), `dev-ops` (Nabin): each merges into main by PR with a **merge commit**.

---

## 2. One request through the code (scenario A)

```
UI  Scenario Lab (frontend/src/pages/ScenarioLab.tsx)
 │  POST /api/replays {"scenario":"A","reading":"part1"}      via frontend/src/api/client.ts
 ▼
backend/app/main.py  replay()
 │  1. allowed_fixture_root()       refuses any folder outside fixtures/ (422)
 │  2. FixtureSource.load()         adapters/fixtures.py: JSON → typed Bundle (core/model.py)
 │  3. store.put_observations()     adapters/store/sqlite.py: exact bytes, sha256; same bytes = deduplicated
 │  4. pipeline.run()               core/pipeline.py ↓
 │        core/slo/exclusions.py    which requests are not user-visible (canary, 429, retries)
 │        core/slo/indicator.py     SLI at the edge + "without this rule" + metric-path cross-check
 │        core/slo/budget.py        error budget allowed / consumed
 │        core/slo/burn.py          4-tier ladder, both readings, projected page time
 │        core/classify.py          failure signals: Envoy flag × reporter, log phrases, metrics
 │        core/attribution.py       candidates by mechanism → chosen / co-changed / contributing / ruled out
 │        core/blast.py             blast radius, amplification, severity
 │        core/ladder.py            recovery plan (least → most invasive) + rejected options
 │        core/safety.py            8 guards on every action → PASS / HOLD / REFUSE
 │        adapters/reasoning/rules.py  narrative, commit intent, unknowns (Gemini later, same port)
 │        core/lifecycle.py         allowed status moves (DETECTED → … → AWAITING_APPROVAL)
 │  5. store.append()               every step = one append-only event
 ▼
GET /api/incidents/{id}  view_of(): recompute from stored bytes + current config; status = fold(events)
 ▼
UI  Incident Commander (frontend/src/pages/IncidentCommander.tsx)
```

---

## 3. Folder by folder

### 3.1 `config/`: behaviour lives here, not in code
| File | What it controls | Judge-visible example |
|---|---|---|
| `slo.yaml` | Default reading (`part1`/`corrected`); objective (0.999); 30-day window; edge service; **exclusions** (canary-route, mesh-local-rate-limit, retried-attempt); second metric path; **burn ladder** (14.4/6/3/1); **safety** (30-min human hold, `^EMERGENCY-`, bot-author patterns); severity horizon (15 min); verification hold; 72 h counter settings | Change `objective` to 0.99 → A stops paging, with no re-ingest |
| `agent.yaml` | Reasoning adapter (`rules` \| `llm` \| `fault`); LLM breaker; **autonomy** (default L1, per-action levels, `kill_switch`); tool allowlist; budgets (steps, tokens, actions per hour); approvals | `POST /api/kill-switch {"on":true}` writes `kill_switch: true` → everything L0 |
| `adapters.yaml` | Which adapter fills each port (fixtures vs Prometheus/Loki/Tempo, simulated cluster vs Git PR, sqlite, clock) | Live adapter swap (Part II); still read by hand in `app/main.py` today |

⚠️ Saving config from the UI rewrites `slo.yaml` and drops its comments. After a demo, run `git checkout config/slo.yaml`.

### 3.2 `fixtures/`: the data (from the organisers; never edited)
| Path | What |
|---|---|
| `scenario-A…H.compact.json` | Part I scenarios: requests (compact rows), metrics, logs, spans, config revisions, context (decision time, human principals, controllers) |
| `corrected/` | The same A–H with the errata fixes (the "corrected" reading) |
| `advanced/scenario-I…Q.json`, `advanced/variants/` | Part II scenarios (72 h counters, change events from 4 sources, injection text). Only partly read by us so far |
| `agentic/llm-faults.json` | Scenario R: faulty model outputs our guardrails must reject |
| `index.json` | Scenario id → file. We look scenarios up by the `id` field, not by file name |

The judges regenerate these with `tools/make_fixtures.py --seed N`, so **no code may depend on a specific ID, SHA or name.**

### 3.3 `backend/core/`: the brain (pure standard-library Python)
| File | Lines | What it does | Requirement |
|---|---|---|---|
| `model.py` | 132 | Typed records: `RequestObs`, `MetricSample`, `LogLine`, `Span`, `ChangeEvent`, `Bundle` (one scenario's telemetry) | all |
| `timeutil.py` | 38 | Parse timestamps; store UTC, display BST (+06:00); "1h"/"5m" → seconds | §11 |
| `ports.py` | 61 | The sockets: `TelemetrySource`, `Reasoning`, `AuditStore`, `Clock`, plus stubs for Metrics/Log/Trace queries, ChangeEventSource, Remediation, Notification | §19 |
| `slo/exclusions.py` | 146 | Exclusion rules as **Specification pattern** (`FieldSpec`, `AllSpec`, `AnySpec`, `NotSpec`) built from YAML; each rule explains what it removed | R1 |
| `slo/indicator.py` | 107 | SLI at the edge: raw → minus each exclusion → user-visible; "SLI without this rule"; `metric_path()` recomputes from the edge counters and must agree | R1 |
| `slo/budget.py` | 28 | Allowed vs consumed failures for the window | R1 |
| `slo/burn.py` | 84 | `evaluate()`: the 4-tier ladder; FIRING only if long **and** short burn; Part I extrapolation vs corrected "clean prior"; `PROJECTED` state + `projected_fire_at` | R1, §17 |
| `classify.py` | 152 | `signals()`: turns raw records into failure **signals**: Envoy flags (UO/UH/UT/RL/URX/UC) × reporter, log phrases, metrics (canary errors, pod not ready, Argo self-heal). Exact host match (fx-rates-service ≠ fx-rates-cache) | R2, R10 |
| `attribution.py` | 365 | `attribute()`: builds **candidates** (object, field, old→new, commit) per mechanism: pool overflow, rate limit, retries, canary, crashed pod, failed remediation. Gating checks: **mechanism, direction, binding**; timing only supports. Picks one or **declines** with `missing_evidence`; lists ruled-out alternatives | R2 |
| `blast.py` | 89 | Blast radius (services, routes, pods); internal vs user-visible rate; amplification; `severity()`: SEV-1 if a tier fires or pages within 15 min, SEV-2 if confined (canary/pod/limiter) | R3 |
| `ladder.py` | 88 | `build()`: recovery plan per mechanism (roll back + revert PR, abort canary, quarantine pod, escalate) with idempotency, reversibility, blast radius, autonomy level; **rejected** options with reasons ("restart payments-api") | R4 |
| `safety.py` | 206 | **Chain of Responsibility**, 8 guards, all run and all recorded: HumanRecency, Emergency, SelfHealOwnership, SyncWindow, Idempotency, BlastRadius, Autonomy, Approval. Any REFUSE → refused; any HOLD → held for a human | R4, R5 |
| `lifecycle.py` | 52 | The statement's §9 status machine; `transition()` raises on an illegal move (API → 409); `fold(events)` = current status | §9 |
| `pipeline.py` | 241 | `run()`: chains everything above, emits the incident view (MASTER_PLAN §6.1 shape) and the events; `evidence_store()` gives every metric/log/span/change an ID the UI can open | R1–R6 |
| `agent/` | – | Empty. The bounded agent, tools and guardrails go here (CP2/CP3) | R15, R16 |

**Rule:** nothing in `core/` may import FastAPI, sqlite3, yaml, httpx, etc. `tests/test_architecture.py` fails the build if it does.

### 3.4 `backend/adapters/`: the plugs
| File | Port it fills | What it does |
|---|---|---|
| `fixtures.py` | TelemetrySource | Finds a scenario by its `id` in `index.json`; expands compact rows into typed records (IDs derived, never trusted); merges change sources (config revisions, change events, feature flags, K8s audit, GitOps). Unknown scenario → `UnknownScenario` → 404 |
| `store/sqlite.py` | AuditStore | SQLite in WAL mode. Tables: `observation_sets` (exact bytes, unique sha256 + reading), `incidents`, `events`. **Triggers refuse UPDATE/DELETE** on events. Reads `DATABASE_URL` / `DB_PATH` |
| `reasoning/rules.py` | Reasoning | Deterministic explainer: commit intent (`mistake` / `deliberate_mitigation` / `ambiguous`, quoting the words used); narrative from computed facts; unknowns. The baseline and fallback for Gemini |
| `config_yaml.py` | (config) | Reads `config/*.yaml` on every use (edits apply without restart); atomic save for PUT |

Coming next: `reasoning/llm.py` (Gemini, OpenAI-compatible), `reasoning/breaker.py`, `reasoning/fault.py` (scenario R), `remediation/simulated_cluster.py`, `remediation/git_pr.py`, `live/prometheus|loki|tempo.py`.

### 3.5 `backend/app/main.py`: the API (FastAPI, all under `/api`, port 8001)
| Endpoint | What |
|---|---|
| `GET /healthz`, `GET /readyz`, `GET /platform/status` | Liveness, readiness (DB ping), platform info |
| `POST /replays {scenario, reading?, fixtures_dir?, overrides?}` | Inject a scenario. 201 new, 200 + `deduplicated: true` on a repeat. `overrides` rewords commit/log text (the "rephrase" lab) |
| `GET /incidents`, `GET /incidents/{id}` | List; full view (recomputed live) |
| `GET /incidents/{id}/history` = `GET /history/{id}` | The append-only event stream |
| `GET /services`, `GET /revisions?object=Kind/name` | Service directory; config revisions of one object |
| `GET\|PUT /config/slo`, `GET /config/agent` | Read or change config (validated); writes a `config_changed` event |
| `POST /autonomy {level}`, `POST /kill-switch {on}` | Autonomy level and kill switch (writes `agent.yaml` + an event) |
| Errors | `{"error": CODE, "message": text, "detail": {...}}`: 404 `UNKNOWN_REFERENCE`, 409 invalid transition, 422 validation |

CP2 adds `POST /incidents/{id}/attribution | approvals | actions | verification | closure`. The UI already sends these bodies (see `frontend/PROGRESS.md`).

### 3.6 `backend/tests/`: proof
| Path | Count | What it proves | Owner |
|---|---|---|---|
| `unit/test_core.py` | 26 | Exact numbers A–E (both readings), exclusions explained, objective is config, projected page, attribution by mechanism, D declines, E names the pod, F/G/H guards, kill switch, lifecycle, append-only DB | Shimul |
| `test_architecture.py` | 2 | Core imports only stdlib (and the checker itself catches a bad import) | Shimul |
| `acceptance/test_part1.py` | 169 | Organisers' `cases-part1.json` through our **real HTTP API**, both readings | Sher |
| `acceptance/test_fixture_contract.py` | 74 | The fixtures say what the cases say (independent oracle) | Sher |
| `acceptance/test_part2_contract.py` | 55 | Part II situations found in the data by content | Sher |
| `acceptance/test_part2.py` | 13 | Part II behaviour (I, J, K, L, M, Q, R) through the API. Skips until built; `STRICT_ACCEPTANCE=1` shows them failing | Sher |
| `acceptance/oracle.py`, `oracle_part2.py`, `driver.py`, `conftest.py`, `paths.py` | – | Independent fact finders and the HTTP driver (they never import our core) | Sher |
| `tools/judge_check.sh 7` + `tools/perturb_fixtures.py` | – | New seed + renamed IDs/SHAs/letters + shuffled records → product checks still pass | Shimul |

Run: `cd backend && .venv/bin/ruff check . && .venv/bin/pytest -q`. On main today: **307 passed, 0 failed**.

### 3.7 `frontend/`: React + TypeScript + Vite + Tailwind (Ziad)
| Path | What |
|---|---|
| `src/App.tsx` | Routes: `/` Overview, `/incidents`, `/incidents/:id`, `/lab`, `/config`, `/history`; placeholders for Services, Changes, Agent, SLO Lab, Platform, Learn |
| `src/api/types.ts` | The API contract as TypeScript types (mirrors MASTER_PLAN §6.1) |
| `src/api/client.ts`, `hooks.ts`, `connection.ts` | HTTP client (`VITE_API_BASE`, default `http://localhost:8001/api`), TanStack Query hooks, falls back to mocks with a yellow banner if the API is down |
| `src/pages/IncidentCommander.tsx` | The main screen: D1/D2/D3 panel, observe card, attribution, blast radius, plan with guard chips, history |
| `src/pages/ScenarioLab.tsx` | Pick scenario + reading, optionally reword commit/log text, inject |
| `src/pages/Config.tsx` | Edit objective/exclusions/ladder → before/after recompute table |
| `src/pages/History.tsx` | Audit event timeline |
| `src/components/ops/*` | BurnLadderTable, ExclusionWaterfall, GuardChain, HypothesisCard, EvidenceDrawer, StatusChip, Timeline, VerifyChart… |
| `src/components/incident/*` | ActionControls, AttributionReview, PlanPanel, Verification (CP2 flow; mocks until the backend lands) |
| `src/mocks/` | Typed mock server for offline demos |
| `src/lib/roles.ts`, `hash.ts`, `incident.ts`, `format.ts` | Role names, args hash for approvals, view helpers, BST formatting |
| `PROGRESS.md` | Ziad's status, plus the request bodies the backend must accept |

Run: `cd frontend && npm install && npm run dev` → http://localhost:5173 (backend on :8001).

### 3.8 `docs/`
| File | What |
|---|---|
| `PROBLEM_STATEMENT.md` (+ `.docx`) | The official statement. **Part II (§17–21) overrides Part I** |
| `MASTER_PLAN.md` | Our plan: scoring map, timeline, screens, architecture, domain spec (§5), task board (§6), scenario matrix (§7), checkpoint playbooks (§8) |
| `c4.md` | C4 diagrams: context, containers, components (hexagon), 8-stage pipeline, failover sequence, deployment (Nabin) |
| `adr/ADR-001…005` | Decisions: hexagon, remediate via Git, guardrails outside the model, event sourcing on SQLite WAL, Part I vs corrected reading (Nabin) |
| `EVIDENCE.md` | What is implemented / simulated / measured / proposed, with proof (Sher) |
| `FIXTURE_FORMAT.md`, `examples/api/` | Organisers' fixture field guide; example API bodies |
| `FRONTEND_DESIGN.md` | Design tokens and visual rules (Ziad) |
| `RULEBOOK.md`, `mail_to_the_leader_important.txt` | Hackathon rules and organiser mail |
| `team/CP1_JUDGE_GUIDE.md` | What we present at CP1, with judge Q&A |
| `team/SCENARIOS_CHEATSHEET.md` | One line per scenario A–R (Sher) |
| `team/CP1_SHER.md`, `TEST_LOG.md`, `SHER_WORKLOG.md`, `NABIN_WORKLOG.md`, `STACK_RUNBOOK.md` | Team notes, test log, work logs, how to run the telemetry stack |
| `CHA-BAGAN OPS AI — Checkpoint 1 (1).pdf/.pptx` | The CP1 deck (Ziad) |

### 3.9 Organisers' tooling (copied, credited in README)
| Path | What |
|---|---|
| `tools/make_fixtures.py` | Regenerates every fixture; `--seed N` is what judges run |
| `tools/check_fixtures.py`, `tests/check_cases.py` | Sanity checks on fixtures and case files |
| `tools/load_fixture.py` | The organisers' reference loader |
| `tools/replay_otlp.py`, `counters_to_openmetrics.py` | Send a fixture into the OTel Collector (R7); backfill Prometheus with 72 h counters (R8) |
| `stack/` | `docker-compose.yml` for Collector + Prometheus + Loki + Tempo + Grafana; `faults/` (collector outage, R7); `lb/nginx.conf` (R17) |

---

## 4. "The judge asks…" → open this
| Judge asks | Open |
|---|---|
| Where is the SLI computed? What did you exclude? | `backend/core/slo/indicator.py`, `exclusions.py`, `config/slo.yaml` → `exclusions` |
| Show the burn ladder / two windows / projected page time | `backend/core/slo/burn.py` → `evaluate()` |
| Change the objective live | UI Config page, or `config/slo.yaml` → `defaults.objective`; recompute in `app/main.py` → `view_of()` |
| How do you know which change caused it? | `backend/core/classify.py` (signals) → `backend/core/attribution.py` → `attribute()` |
| Why was the other commit ruled out? | `attribution.py` → `_why_not()` ("wrong direction", "not binding") |
| When do you decline? | `attribution.py` (no valid candidate → `missing_evidence`); scenario D |
| How is severity set? | `backend/core/blast.py` → `severity()` |
| Why wasn't it auto-fixed? | `backend/core/safety.py` (8 guards), `config/slo.yaml` → `safety`, `config/agent.yaml` → `autonomy` |
| Kill switch / autonomy | `app/main.py` → `kill_switch()`, `set_autonomy()`; `safety.py` → `AutonomyGuard` |
| Can history be edited? | `backend/adapters/store/sqlite.py` → triggers; test `test_events_are_append_only` |
| Replaying twice? | `sqlite.py` → `put_observations()`; `app/main.py` → `replay()` (`deduplicated`) |
| Where is the AI? | `backend/adapters/reasoning/rules.py` today; `config/agent.yaml` → `reasoning`; LLM adapter next |
| Proof that nothing is hard-coded | `backend/tools/judge_check.sh 7`; `backend/tests/acceptance/` |
| Proof of the hexagon | `backend/core/ports.py`, `backend/tests/test_architecture.py`, `docs/adr/ADR-001` |
| Status rules | `backend/core/lifecycle.py` (statement §9) |
| Architecture diagrams / decisions | `docs/c4.md`, `docs/adr/` |
| What's done vs planned | `docs/MASTER_PLAN.md` §6 (ticks), `docs/EVIDENCE.md`, `backend/README.md` "Not built yet" |
