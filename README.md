# CHA-BAGAN OPS AI

A bounded AI incident commander for a service mesh, built for the AI Builders Hackathon 2026 Grand Finale (Metropolitan University, Sylhet).

At 02:05 payments fail at 14.2 % while every pod is green. The platform answers the statement's three questions:
- **D1 · Is the SLO really burning?** User-visible errors at the edge, after canary, rate-limited and retried requests are removed, on a long and a short window.
- **D2 · Which thing is broken?** An exact object, field, old → new value and change, with evidence, or "I don't know, here is what's missing".
- **D3 · Can we fix it automatically?** Only if eight safety guards agree. A recent human change, an `EMERGENCY-` commit or a self-healing controller stops it.

**The Sardar runs the work; the Owner makes the big decisions.** Rules decide, the AI explains, a human approves.

> **Status (5 Dec, 09:08 BST, `main` @ `49f5dc1`).** Scenarios A–H run end to end through the API and the UI: detect → attribute → plan → safety chain → approve → execute → idempotent replay → verify → close, against a **simulated** cluster, with an append-only history that survives a restart. The AI step runs on Gemini with a labelled rules fallback. Two API instances and a separate worker run behind nginx (kill tests in EVIDENCE EV-12). The agent loop runs on the backend: every step passes five guardrail layers (input, output, tool, policy, budget) under seven SKILL.md runbooks, with kill switch, take over, plan edit and approval timeout; the six Section 20 checks are observed in EV-16. Part II fixtures (I–R) are read and replayed, including a latency SLI from histogram buckets (scenario N). Live Prometheus, Loki and Tempo query adapters, the platform's own telemetry and a Git saga over a local repository are built behind `config/adapters.yaml` (the defaults stay the fixtures and the simulated cluster, EV-20). Not built yet: analysing incidents from live telemetry, a hosted Git pull request, and an own SLO with a dead-man's switch. See [Known limitations](#known-limitations).

## Contents
- [Quick start](#quick-start)
- [Run the demo](#run-the-demo)
- [Demo roles](#demo-roles)
- [Configuration](#configuration)
- [Reset and seed the data](#reset-and-seed-the-data)
- [Tests](#tests)
- [AI approach](#ai-approach)
- [Architecture](#architecture)
- [External dependencies](#external-dependencies)
- [Attribution](#attribution)
- [Known limitations](#known-limitations)
- [Team](#team)

## Quick start

You need **Python 3.10+**, **Node.js 20.19+ or 22.12+** with npm (Vite 8), and Git. Docker is only needed for the optional telemetry stack.

**1. Get the code**
```bash
git clone https://github.com/Shimul-Baidya/MU-AI-Builders.git
cd MU-AI-Builders
```

**2. Backend** (FastAPI, port 8001)

macOS / Linux:
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8001
```
Windows (PowerShell):
```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001
```
With [uv](https://docs.astral.sh/uv/) instead: `uv sync --extra dev`, then `uv run uvicorn app.main:app --port 8001`.

Check it: http://localhost:8001/api/healthz returns `{"status":"ok", ...}`.

**3. Frontend** (React + Vite, port 5173), in a second terminal:
```bash
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173**. On Windows PowerShell, use `npm.cmd` if `npm` is blocked by the script policy.

The top bar must show **API ok** and the sidebar switch must say **Real API**. If you see a yellow "API unreachable" banner, the backend is not running and the UI is showing built-in mock data. The **Simulated backend** switch is an in-browser simulator, labelled whenever it is on; keep it off. Nothing shown while it is on, or under that banner, comes from our backend.

**4. AI key (optional).** Copy `.env.example` to `.env` in the repo root and set `LLM_MODEL=gemini-3.5-flash-lite` and your own `LLM_API_KEY` (Google AI Studio, free tier). The backend reads the `LLM_*` lines at start-up. `.env` is git-ignored; never commit it. Without a key everything still works: the explanation comes from the rules adapter and is labelled `RULES FALLBACK`.

## Run the demo

1. **Scenario Lab** (left menu, Tools) → pick **A** → reading **part1** → **Inject scenario A**.
   - Top cards: edge SLI 85.80 %, burn **142×**, budget 1.64 % used, **SEV-1**.
   - **D2 · Root cause**: `DestinationRule/ledger-service`, `maxConnections` **200 → 20**, commit `a41f9c2`. The older change 100 → 200 is ruled out (wrong direction).
   - **D3 · Next decision**: the revert is **HELD** by HumanRecencyGuard, because a human changed it 4 minutes earlier.
2. **The decision chain on A** (role: SRE on-call):
   - **Execute** first: refused with `RECENT_HUMAN_CHANGE` (who, how long ago).
   - **Approve**: the dialog shows the exact arguments and their hash; a rationale is required.
   - **Execute**: the simulated cluster applies it.
   - **Re-submit (same key)**: "replayed, no effect"; the original outcome comes back.
   - **Run verification**: *cause removed* ✓ and *symptom resolved* ✓, recorded separately.
   - **Close incident** (needs a verification first).
3. **Inject B** → 4,080 canary failures removed → users see 0.70 % → 7× → **no page**, SEV-2, the canary is blamed, not the service.
4. **F** (held: tanvir, 22 min, `EMERGENCY-1142`), **G** (rollback **refused**: Argo CD self-heal owns the object → *Resume to try open_revert_pr* → the Git revert path), **H** (escalated to a human, no repeat of the failed rollback).
5. **Configuration** → objective 99.9 → **99** → **Save and recompute** → A drops to 14.2×, tier 1 not firing, SEV-2, recomputed from stored data with no re-ingest. Set it back to 99.9 afterwards.
6. **Audit History** (left menu) shows every event, append-only, oldest first. Stop and restart the backend: incidents, budget and history are still there.

Switch **reading** to **corrected** in the Lab for the statement's Section 17 numbers: for example A then shows a projected page at 02:06:05.

## Demo roles

The role switcher in the top bar decides what the UI offers; the backend re-checks every command.

| Role | Can do |
|---|---|
| SRE on-call | Approve, execute, verify, close |
| Platform engineer | Approve, execute, verify, close |
| Service owner | Confirm or correct an attribution; execute and verify (not approve or close) |
| Eng manager | Read only: impact, budget and history |

The autonomy level (L0–L3) and the **kill switch** are also in the top bar. The kill switch drops every incident to L0 (observe only).

## Configuration

Behaviour comes from `config/`, not from code. Changing a value recomputes stored incidents without re-ingesting data.

| File | What it sets |
|---|---|
| `config/slo.yaml` | Reading (`part1` or `corrected`), objective (99.9 %), budget window (30 days), the three exclusions, the four-tier burn ladder, the human-change hold (30 min), the `EMERGENCY-` pattern, verification hold, the 72 h counter settings |
| `config/agent.yaml` | Reasoning adapter (`llm` by default, `rules`, `fault`), model call rate limit and timeout, circuit breaker, autonomy per action, tool allowlist, agent budgets, approval timeout (never auto-approves) |
| `config/adapters.yaml` | Which adapter serves each port (fixtures, Prometheus, Loki, Tempo, Git, simulated cluster, SQLite) |
| `.env` (repo root) | `LLM_ENDPOINT`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_FALLBACK_MODEL`. The backend reads only the `LLM_*` lines; a real environment variable wins |

Environment variables the backend reads:

| Variable | Default | Use |
|---|---|---|
| `DATABASE_URL` / `DB_PATH` | `data/ops.db` | SQLite file (event store, observations) |
| `CONFIG_DIR` | `config/` | Where the YAML files are read and saved |
| `FIXTURES_DIR` | `fixtures/` | Where scenarios are replayed from |
| `ALLOWED_FIXTURE_ROOTS` | — | Extra folders a replay may read (for a regenerated seed) |
| `CORS_ORIGINS` | `*` | Allowed UI origins |
| `VITE_API_BASE` (frontend) | `http://localhost:8001/api` | Where the UI calls the API |

Saving on the Configuration page rewrites `config/slo.yaml` without its comments. After a demo, restore it with `git checkout config/slo.yaml`, and never commit the rewritten file.

## Reset and seed the data

**Reset:** stop the backend, delete the database, start again. From the repo root:
```bash
rm -rf data            # Windows PowerShell: Remove-Item -Recurse data
```

**Seed** A–H through the API (the backend must be running):
```bash
for s in A B C D E F G H; do
  curl -s -X POST localhost:8001/api/replays -H 'content-type: application/json' \
       -d "{\"scenario\":\"$s\",\"reading\":\"part1\"}"; echo
done
```
Windows PowerShell:
```powershell
foreach ($s in "A","B","C","D","E","F","G","H") {
  Invoke-RestMethod -Method Post -Uri http://localhost:8001/api/replays -ContentType 'application/json' -Body "{`"scenario`":`"$s`",`"reading`":`"part1`"}"
}
```
Replaying the same data again returns the existing incident (`deduplicated: true`) instead of creating a duplicate.

**A regenerated seed** (as judges may do): `python tools/make_fixtures.py --seed 7 --out <folder>`, then start the backend with `FIXTURES_DIR=<folder>`.

## Tests

From `backend/`, with the virtual environment above:

| Command | What it checks |
|---|---|
| `ruff check .` | Lint |
| `pytest -q` | Everything: architecture rule, core unit tests, acceptance suite |
| `pytest tests/acceptance/test_guardrails.py -q` | AI guardrails: the organisers' faulty outputs and scenario Q's injected text through the API, with a stand-in model (no key) |
| `pytest tests/acceptance -q -rs` | The organisers' cases A–H through our real API, in both readings, plus Part II and the decision chain |
| `../scripts/new_seed_check.sh 7` | Regenerates the fixtures with seed 7 and runs the acceptance suite on them. It uses `backend/.venv`'s Python and warns if the chosen Python cannot import FastAPI (the API checks would only skip). On Windows run it from Git Bash |
| `STRICT_ACCEPTANCE=1 pytest tests/acceptance -q` | A check for a feature not built yet fails instead of skipping |

Final run on `main` @ `67094a1` (5 Dec 07:05–07:11, Windows; backend code of `6c58390`): **455 passed, 19 skipped, 1 expected failure** (J, see below); seed 7 acceptance: 327 passed, 19 skipped, 1 expected failure; `scripts/tests` (repo guardrails and skills): 70 passed. Skipped checks don't apply to a case. With IDs renamed as well (`backend/tools/judge_check.sh 7`), the 2 checks that pin the original commit SHA fail by design. On Windows, if pytest reports `PermissionError … pytest-of-<user>`, add `--basetemp=<any writable folder>`.

The organisers' own checks (standard library only, from the repo root): `python tools/check_fixtures.py` and `python tests/check_cases.py`.

Every result we claim, with its label (implemented, simulated, measured, proposed, not tested), is in **[docs/EVIDENCE.md](docs/EVIDENCE.md)**.

## AI approach

**What decides:** code. The SLI maths and exclusions, the burn ladder, the failure-mode table (Envoy response flag × reporter), the candidate checks (mechanism, direction, before onset, binding) and the eight-guard safety chain are deterministic rules in `backend/core/` (standard library only, enforced by a test).

**What the AI does** (the "Sardar"), through the reasoning port:
- **Inputs:** the evidence bundle (metric, log, span and change records with IDs) and the candidate list the rules built. Logs, commit messages and span text are wrapped as untrusted data.
- **Outputs:** one JSON object: the chosen candidate, commit intent (`mistake`, `deliberate_mitigation` or `ambiguous`, with the words it relied on), a narrative and the unknowns, citing evidence IDs.
- **Checked by code:** the JSON schema; every cited ID must exist; it may only pick from the candidate list; no invented probabilities. It cannot raise its autonomy or close an incident.

**How it runs:** the rules adapter always builds the incident view, so a page never waits on the model. The model runs once in the background after a replay, and again on **Ask AI again** (`POST /incidents/{id}/explain`). Its answer passes the output guardrail and is stored as a `reasoning_completed` event tied to a hash of exactly what it was shown; if the data or configuration changes, the note is marked stale. **The model never changes the attribution or the plan, and never approves or executes anything.** If it picks a different cause from the rules, the incident moves to **NEEDS_REVIEW** for a human to decide.

**The agent** (ADR-006): one loop runs every reasoner (rules, the Gemini crew, the scenario R fault replay) through five guardrail layers: input, output, tool, policy and budget. Each step is recorded with its runbook and every layer's decision (`GET /incidents/{id}/trajectory`).
- **Gemini crew:** one model with four role prompts: triage → investigator → planner → critic. It runs on request (`POST /incidents/{id}/agent/run {"adapter":"llm"}`, 4 calls). After each replay the free rules agent runs instead.
- **Runbooks:** `skills/*/SKILL.md` lists the tools each runbook may use. The tool layer rejects anything a runbook does not list (least privilege, `GET /api/skills`).
- **Autonomy:** each action's level in `config/agent.yaml` is a ceiling. Below L3 a named human approves the exact arguments. At L3 the agent executes a READY, reversible, idempotent action itself, within an hourly budget, and reports it. A Git revert always waits for a human.
- **Human control:** plan edits are stored as corrections; the kill switch stops a running agent; an approval that times out escalates and is never auto-approved.

Our acceptance checks also push the organisers' faulty outputs and scenario Q's injected commit and log text through the API: nothing changes the decision ([test_guardrails.py](backend/tests/acceptance/test_guardrails.py), EVIDENCE EV-18).

**Model:** Google Gemini `gemini-3.5-flash-lite` through its OpenAI-compatible endpoint. Each attempt has a 15 s timeout (`reasoning.llm.timeout_seconds`); a timeout, HTTP 429 or 5xx is retried once (`retry_model` in `config/agent.yaml`). A circuit breaker opens after 3 failures, and every failure is answered by the rules adapter, labelled **RULES FALLBACK · reason** in the UI. In our runs a call took 2–7 s; `gemini-3.5-flash` timed out on the free tier. The offline Ollama backup was dropped: it did not run on our team's hardware.

**Observed limitations:**
- Provider availability: on the free tier we hit HTTP 429 on a shared key, and on 4 Dec at about 22:46 the provider answered HTTP 503 and timed out for A, B and F in a row. Each time the note was labelled as the rules fallback, the breaker opened after the third failure, and no status, cause or plan changed.
- Latency: on 5 Dec at 00:14 a one-word prompt took 21.7 s on `gemini-3.5-flash` (our limit was 8 s then; it is 15 s now) and 1.5 s on `gemini-3.5-flash-lite`. With `gemini-3.5-flash` as the primary, two of four incident notes fell back to rules; this is why the quick start sets `gemini-3.5-flash-lite`.
- Commit messages are ambiguous. "hotfix: cap ledger upstream connections during freeze" (scenario A) was read by Gemini as a deliberate mitigation, while our rule treats a hotfix without an `EMERGENCY-` number as **ambiguous**. We keep the rule's reading, list the question under "Still unknown" and leave the decision to a human.

## Architecture

The product's agent and guardrails, and the coding and QA agents (skills in `.claude/skills/`) used to build it: [docs/AGENTIC_WORKFLOW.md](docs/AGENTIC_WORKFLOW.md).

A hexagonal core with ports and swappable adapters (statement Section 19).
- `backend/core/` holds the domain: SLO maths, classification, attribution, severity, ladder, safety chain, lifecycle. It imports only the Python standard library; `backend/tests/test_architecture.py` fails the build otherwise.
- `backend/adapters/` holds the fixture reader, the SQLite store (append-only events enforced by database triggers), the config reader and the reasoning adapters.
- `backend/app/main.py` wires them to the HTTP API (`/api/...`).
- `frontend/` is the operator UI.

Diagrams: [docs/c4.md](docs/c4.md). Decisions: [docs/adr/](docs/adr/) (ADR-001 to ADR-007). API contract and the incident view: [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md) §4.5 and §6.1. A file-by-file map: [docs/FILEMAP.md](docs/FILEMAP.md).

## External dependencies

| Part | Main dependencies | Pinned in |
|---|---|---|
| Backend | FastAPI, Uvicorn, PyYAML, httpx, OpenTelemetry SDK and OTLP exporter; pytest and ruff for development | `backend/requirements.txt`, `backend/uv.lock` |
| Frontend | React, React Router, TanStack Query, Recharts, Tailwind CSS, Vite, TypeScript, lucide-react, sonner | `frontend/package-lock.json` |
| AI | Gemini API (free tier, key in `.env`); without a key the rules adapter answers, labelled | — |
| Telemetry stack (optional) | OpenTelemetry Collector, Prometheus, Loki, Tempo, Grafana, nginx (Docker images) | `stack/docker-compose.yml` |

No paid service is required. The fixture adapters need no network.

## Attribution

The following come from the organisers' challenge repository
[LotifurShabbir/pset_final](https://github.com/LotifurShabbir/pset_final) (commit `c8f9c46`), used as supplied for this challenge:
`fixtures/`, `tools/check_fixtures.py`, `tools/make_fixtures.py`, `tools/replay_otlp.py`, `tools/counters_to_openmetrics.py`,
`tools/load_fixture.py` (from `starter/`), `tests/check_cases.py`, `tests/acceptance/`, `stack/`, `docs/FIXTURE_FORMAT.md`, `docs/examples/api/`.
`config/slo.yaml` and `config/agent.yaml` are adapted from the organisers' `starter/config/*.example.yaml`.
Open-source libraries are used under their own licences (see the dependency files above).
Kolapata Pay and every person, service and record in the fixtures are fictional.

## Known limitations

As of 5 Dec, 08:45 BST (after PR #78 and the 08:25 fixes). Each item is tracked as a task or an Issue.
- **Simulated remediation:** there is no real cluster. A simulated cluster holds the live configuration, and recovery after a fix is computed from the same observations, not measured (labelled *simulated* in [docs/EVIDENCE.md](docs/EVIDENCE.md), EV-10). The Git revert runs as simulated saga steps by default. With `ports.remediation: git_pr` in `config/adapters.yaml` it is a real branch, check, approval and merge in a local repository (`sim/infra-mesh`), applied once per idempotency key, with compensations in reverse on failure (unit-tested, not forced on the stack). The repository and the controller that syncs it are local stand-ins (EV-20).
- **Agent loop (R15, R16):** built on the backend (ADR-006, EV-16). The Gemini crew is one model with four role prompts; when it fails or its output is rejected, that step is answered by the rules agent and labelled. Approval timeout escalates and never approves.
- **Part II (I–R):** the advanced fixtures are read (decision window: the last 5 minutes of the 72 h counters). J's counters never show the pool limit binding, so the platform declines (NEEDS_REVIEW) instead of naming a cause the data does not show: the 200→60 cut is listed as an **unproven suspect** (neither chosen nor ruled out) for a human to decide, and the acceptance check that expects it chosen is marked as an expected failure. N's latency SLI (good = bucket `le=300`, objective `counters.latency_objective`) is evaluated like the availability ladder of the same incident, with the 72 h baseline shown.
- **Two API instances behind nginx (R17):** `stack/compose.platform.yml` runs two APIs, a separate worker and nginx on :8080; kill tests passed on one team laptop (EVIDENCE EV-12). Live Prometheus, Loki, Tempo and Git-log adapters exist behind the ports (`config/adapters.yaml`, default `fixtures`) and answer `GET /api/telemetry`; an unreachable backend is reported as a named gap. Incidents are still analysed from the replayed window, not from live telemetry. The platform's own request and action metrics export over OTLP when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (EV-20); there is no own SLO or dead-man's switch.
- **Open bugs** (re-tested 07:01–07:27, EV-19): #50 (owner shows *unknown* on B and E). Fixed and re-tested: #46, #47, #49, #51, #54, #60, #62, #65, #66, #72. Fixed at 08:25 (regression tests `test_config_save`, `test_review_fixes`, `test_latency`), not yet re-tested in the browser: #48 (a config save on Windows retries while another request reads the file, and otherwise answers a JSON 503 `CONFIG_BUSY` with nothing changed; the kill switch and autonomy buttons use the same save), the rest of #64 (a rejected action cannot be approved again; edit the plan to propose it again) and #76 (each latency tier also shows its burn measured on the real 72 h windows, and the severity reason says when tier 1 fires only under the part1 assumption: N's real 1 h burn is 11.0×).
- **Browser-side views:** the 72 h SLO Lab and the calibration on the Learn page are computed in the browser and say so; our acceptance suite does not check them.

## Team

| Member | Role | Owns |
|---|---|---|
| Ziad | Frontend, UI/UX, presenter | `frontend/` |
| Shimul | Backend lead, repo owner | `backend/core`, `backend/app`, `backend/adapters` |
| Sher | QA Part I, evidence, README | `backend/tests/acceptance`, `docs/EVIDENCE.md`, `README.md` |
| Nabin | QA Part II, DevOps, ADRs | `stack/`, `docs/adr/`, `docs/c4.md` |

Plan, task IDs and checkpoints: [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md).
