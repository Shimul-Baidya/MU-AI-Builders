# CHA-BAGAN OPS AI

A bounded AI incident commander for a service mesh, built for the AI Builders Hackathon 2026 Grand Finale.
It works out whether an SLO is really burning, attributes the failure to a specific configuration change, proposes a safe recovery and refuses to act when a human or another controller owns the outcome.
**The Sardar runs the work; the Owner makes the big decisions.**

> Work in progress. Setup, demo roles, AI approach and known limitations will be filled in during the event (MASTER_PLAN T4-SH1).

## Quick start (backend)

Requires Python 3.10+ and [uv](https://docs.astral.sh/uv/) (or pip).

```bash
cp .env.example .env                       # then put your own key in .env (never commit it)
cd backend
uv sync --extra dev                        # or: python -m venv .venv && .venv/bin/pip install -r requirements.txt
source .venv/bin/activate
ruff check . && pytest -q
```

Check the fixtures against the statement (standard library only, run from the repo root):

```bash
python tools/check_fixtures.py             # every check should PASS
python tests/check_cases.py                # acceptance numbers agree with the fixtures
python tools/load_fixture.py A             # inspect one scenario
```

## Layout

| Path | Contents |
|---|---|
| `docs/PROBLEM_STATEMENT.md`, `docs/MASTER_PLAN.md` | The statement (source of truth) and our plan |
| `config/` | `slo.yaml` (objective, exclusions, ladder, safety), `agent.yaml` (autonomy, tools, budgets), `adapters.yaml` (port → adapter) |
| `backend/` | `core/` (pure-Python domain), `adapters/`, `app/` (API), `worker/`, `tests/` |
| `fixtures/`, `tools/`, `tests/`, `stack/` | Organiser-supplied data, tools, acceptance cases and telemetry stack (see Attribution) |

## Attribution

The following come from the organisers' challenge repository
[LotifurShabbir/pset_final](https://github.com/LotifurShabbir/pset_final) (commit `c8f9c46`), used as supplied for this challenge:
`fixtures/`, `tools/check_fixtures.py`, `tools/make_fixtures.py`, `tools/replay_otlp.py`, `tools/counters_to_openmetrics.py`,
`tools/load_fixture.py` (from `starter/`), `tests/check_cases.py`, `tests/acceptance/`, `stack/`, `docs/FIXTURE_FORMAT.md`, `docs/examples/api/`.
`config/slo.yaml` and `config/agent.yaml` are adapted from the organisers' `starter/config/*.example.yaml`.
Kolapata Pay and every person, service and record in the fixtures are fictional.
