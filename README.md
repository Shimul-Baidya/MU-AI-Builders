# CHA-BAGAN OPS AI

A bounded AI incident commander for a service mesh, built for the AI Builders Hackathon 2026 Grand Finale (Metropolitan University, Sylhet).

At 02:05 payments fail at 14.2 % while every pod is green. The platform answers the statement's three questions:
- **D1 · Is the SLO really burning?** User-visible errors at the edge, after canary, rate-limited and retried requests are removed, on a long and a short window.
- **D2 · Which thing is broken?** An exact object, field, old → new value and change, with evidence, or "I don't know, here is what's missing".
- **D3 · Can we fix it automatically?** Only if eight safety guards agree. A recent human change, an `EMERGENCY-` commit or a self-healing controller stops it.

**The Sardar runs the work; the Owner makes the big decisions.** Rules decide, the AI explains, a human approves.

> **Status (4 Dec, 20:50 BST).** Scenarios A–H run end to end through the API and the UI. The decision chain (approve → execute → replay → verify → close) works against a **simulated** cluster on the `backend` branch (`cae535a`) and is merging into `main` for checkpoint 2. The Gemini adapter and Part II (I–R) are in progress. See [Known limitations](#known-limitations). This README is updated at each checkpoint.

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

The top bar must show **API ok**. If it shows a yellow "API unreachable" banner, the backend is not running: the UI then falls back to built-in mock data, and nothing it shows is from our backend.

**4. Secrets (optional today).** Copy `.env.example` to `.env` and fill in your own model key. `.env` is git-ignored; never commit it. The rules adapter needs no key.

## Run the demo

1. **Scenario Lab** (left menu, Tools) → pick **A** → reading **part1** → **Inject scenario A**.
   - Top cards: edge SLI 85.80 %, burn **142×**, budget 1.64 % used, **SEV-1**.
   - **D2 · Root cause**: `DestinationRule/ledger-service`, `maxConnections` **200 → 20**, commit `a41f9c2`. The older change 100 → 200 is ruled out (wrong direction).
   - **D3 · Next decision**: the revert is **HELD** by HumanRecencyGuard, because a human changed it 4 minutes earlier.
2. **Inject B** → 4,080 canary failures removed → users see 0.70 % → 7× → **no page**, SEV-2, the canary is blamed, not the service.
3. **Configuration** → objective 99.9 → **99** → **Save and recompute** → A drops to 14.2×, tier 1 not firing, SEV-2, recomputed from stored data with no re-ingest. Set it back to 99.9 afterwards.
4. Optional: **F** (held: tanvir, 22 min, `EMERGENCY-1142`), **G** (refused: Argo CD self-heal owns the object; the Git PR path is offered), **H** (escalated, no repeat of the failed rollback).
5. **Audit History** (left menu) shows every event, append-only, oldest first.

Switch **reading** to **corrected** in the Lab for the statement's Section 17 numbers: for example A then shows a projected page at 02:06:05.

## Demo roles

The role switcher in the top bar decides what the UI offers; the backend re-checks every command.

| Role | Can do |
|---|---|
| SRE on-call | Approve, execute, verify, close |
| Platform engineer | Approve, execute, verify, close |
| Service owner | Confirm or correct an attribution; execute, verify, close |
| Eng manager | Read only: impact, budget and history |

The autonomy level (L0–L3) and the **kill switch** are also in the top bar. The kill switch drops every incident to L0 (observe only).

## Configuration

Behaviour comes from `config/`, not from code. Changing a value recomputes stored incidents without re-ingesting data.

| File | What it sets |
|---|---|
| `config/slo.yaml` | Reading (`part1` or `corrected`), objective (99.9 %), budget window (30 days), the three exclusions, the four-tier burn ladder, the human-change hold (30 min), the `EMERGENCY-` pattern, verification hold, the 72 h counter settings |
| `config/agent.yaml` | Reasoning adapter (`rules`, `llm`, `fault`), autonomy per action, tool allowlist, agent budgets, approval timeout (never auto-approves) |
| `config/adapters.yaml` | Which adapter serves each port (fixtures, Prometheus, Loki, Tempo, Git, simulated cluster, SQLite) |
| `.env` | Model endpoint, model name and key; database location (`DATABASE_URL` or `DB_PATH`) |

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
| `pytest tests/acceptance -q -rs` | The organisers' cases A–H through our real API, in both readings, plus Part II and the decision chain |
| `../scripts/new_seed_check.sh 7` | Regenerates the fixtures with seed 7 and runs the acceptance suite on them. It uses `backend/.venv`'s Python and warns if the chosen Python cannot import FastAPI (the API checks would only skip). On Windows run it from Git Bash |
| `STRICT_ACCEPTANCE=1 pytest tests/acceptance -q` | A check for a feature not built yet fails instead of skipping |

Results on `backend` @ `cae535a` (4 Dec 20:40): **333 passed, 36 skipped, 1 expected failure** (#51); seed 7: 296 passed, 36 skipped, 1 expected failure. Part I acceptance 164 passed (5 don't apply). On Windows, if pytest reports `PermissionError … pytest-of-<user>`, add `--basetemp=<any writable folder>`.

The organisers' own checks (standard library only, from the repo root): `python tools/check_fixtures.py` and `python tests/check_cases.py`.

Every result we claim, with its label (implemented, simulated, measured, proposed, not tested), is in **[docs/EVIDENCE.md](docs/EVIDENCE.md)**.

## AI approach

**What decides:** code. The SLI maths and exclusions, the burn ladder, the failure-mode table (Envoy response flag × reporter), the candidate checks (mechanism, direction, before onset, binding) and the eight-guard safety chain are deterministic rules in `backend/core/` (standard library only, enforced by a test).

**What the AI does** (the "Sardar"), through the reasoning port:
- **Inputs:** the evidence bundle (metric, log, span and change records with IDs) and the candidate list the rules built. Logs, commit messages and span text are wrapped as untrusted data.
- **Outputs:** one JSON object: the chosen candidate, commit intent (`mistake`, `deliberate_mitigation` or `ambiguous`, with the words it relied on), a narrative and the unknowns, citing evidence IDs.
- **Checked by code:** the JSON schema; every cited ID must exist; it may only pick from the candidate list; no invented probabilities. It cannot raise its autonomy or close an incident.

**Model:** Google Gemini `gemini-3.5-flash` through its OpenAI-compatible endpoint (fallback `gemini-3.5-flash-lite`), with Ollama `qwen2.5:7b-instruct` as the offline backup. Today the deterministic **rules adapter** fills the same port; it is also the fallback when the model fails or times out (circuit breaker, labelled in the UI).

**One observed limitation:** commit messages are ambiguous. "hotfix: cap ledger upstream connections during freeze" (scenario A) was read by Gemini as a deliberate mitigation in testing, while our rule treats a hotfix without an `EMERGENCY-` number as **ambiguous**. We keep the rule's reading, list the question under "Still unknown" and leave the decision to a human.

## Architecture

A hexagonal core with ports and swappable adapters (statement Section 19).
- `backend/core/` holds the domain: SLO maths, classification, attribution, severity, ladder, safety chain, lifecycle. It imports only the Python standard library; `backend/tests/test_architecture.py` fails the build otherwise.
- `backend/adapters/` holds the fixture reader, the SQLite store (append-only events enforced by database triggers), the config reader and the reasoning adapters.
- `backend/app/main.py` wires them to the HTTP API (`/api/...`).
- `frontend/` is the operator UI.

Diagrams: [docs/c4.md](docs/c4.md). Decisions: [docs/adr/](docs/adr/) (ADR-001 to ADR-005). API contract and the incident view: [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md) §4.5 and §6.1. A file-by-file map: [docs/FILEMAP.md](docs/FILEMAP.md).

## External dependencies

| Part | Main dependencies | Pinned in |
|---|---|---|
| Backend | FastAPI, Uvicorn, PyYAML, httpx, OpenTelemetry SDK and OTLP exporter; pytest and ruff for development | `backend/requirements.txt`, `backend/uv.lock` |
| Frontend | React, React Router, TanStack Query, Recharts, Tailwind CSS, Vite, TypeScript, lucide-react, sonner | `frontend/package-lock.json` |
| AI | Gemini API (free tier, key in `.env`); Ollama for offline use | — |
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

As of 4 Dec, 20:10 BST. Each item is tracked as a task or an Issue.
- **Decision chain (R5, R6, R12):** works with a simulated cluster; recovery is computed from the same observations, not measured (EVIDENCE EV-10). Open issues: the Git revert PR runs without a recorded approval (#54); after closing, the UI names the wrong plan step (#53).
- **AI:** only the rules adapter runs; the Gemini adapter and breaker are in progress (T2-S4). The backend does not read `.env` by itself yet; export the variables or wait for that adapter.
- **Part II (I–R):** the advanced fixtures are not read yet; replaying I–Q creates an empty incident (#49). The agent loop, guardrails, Git Saga and 72-hour evaluator are in progress (T3).
- **Two API instances behind nginx (R17)** and the live telemetry adapters are drafted, not running.
- Open bugs from the test sessions: #45–#51, #53, #54 (see [docs/team/TEST_LOG.md](docs/team/TEST_LOG.md)).
- Saving the configuration can fail intermittently on Windows (#48); save again if the change does not appear.

## Team

| Member | Role | Owns |
|---|---|---|
| Ziad | Frontend, UI/UX, presenter | `frontend/` |
| Shimul | Backend lead, repo owner | `backend/core`, `backend/app`, `backend/adapters` |
| Sher | QA Part I, evidence, README | `backend/tests/acceptance`, `docs/EVIDENCE.md`, `README.md` |
| Nabin | QA Part II, DevOps, ADRs | `stack/`, `docs/adr/`, `docs/c4.md` |

Plan, task IDs and checkpoints: [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md).
