# Agentic workflow and guardrails

Two different agents are described here: the one **in the product** (the Sardar) and the **coding and QA agents the team used to build it**. What is not built is listed as not built.

## 1. In the product

```
observations ─► rules (cause, plan, 8 safety guards) ─► view, at once
                      │
                      ├─► explain step: brief (untrusted text wrapped) ─► model ─► output guardrail ─► note
                      └─► agent loop: step ─► input ─► output ─► tool ─► policy ─► budget ─► trajectory
A person approves (at L3 the agent may run a ready, reversible, idempotent action) ─► worker ─► simulated cluster or Git ─► verification ─► a person closes
```

The loop runs a rules reasoner, a Gemini crew (triage, investigator, planner, critic) or the scenario R fault replay (ADR-006). Each step works under a runbook in `skills/*/SKILL.md`, which lists the only tools it may use.

| Guardrail | Where (`backend/`) | What it stops | Shown by |
|---|---|---|---|
| Input | `core/agent/injection.py` | Orders hidden in commit messages and logs: flagged, wrapped, never obeyed | scenario Q, `test_guardrails.py` |
| Output | `core/agent/guardrails.py` | Bad JSON, invented causes or evidence IDs, confidence figures | scenario R, `test_guardrails.py` |
| Tool | `core/agent/loop.py`, `core/agent/skills.py` | A tool the runbook does not list | scenario R |
| Policy | `core/safety.py`, autonomy ceiling in `config/agent.yaml` | Unsafe or unapproved actions; a model setting its own autonomy | scenario R, `test_agentic.py`, `test_chain.py` |
| Budget | `core/agent/loop.py`, `config/agent.yaml` | Repeated plans, runaway steps, calls and actions | scenario R |
| Human | kill switch, take over, plan edit, approval timeout | Anything a person wants stopped or changed; a timeout never approves | EVIDENCE EV-16 |
| Audit | `adapters/store/sqlite.py` | Editing or deleting history | `tests/unit/test_core.py` |

**Limits:** the model-free adapters were used for the recorded checks (the live crew run is in EV-16); remediation is simulated; there is no real Git revert; J is declined (its data shows no failure) and scenario R is started through the API, not from the Scenario Lab.

## 2. In how we built it

All AI tools are permitted by the rulebook; the team is responsible for the result.

| Piece | File | Role |
|---|---|---|
| Standing rules for every coding session | `CLAUDE.md` | Hexagonal boundary, nothing hard-coded, untrusted data, append-only history, secrets only in `.env` |
| Task board for agents and people | `docs/MASTER_PLAN.md` §6 | Task IDs, owners, acceptance criteria |
| Team skills for coding agents | `.claude/skills/backend-done`, `demo-reset`, `incident-drill`, `new-seed-check`, `preflight`, `r17-kill-test`, `r7-telemetry-faults`, `stack-smoke` | Repeatable procedures |
| One set of gates, a command guard and CI | `scripts/preflight.sh`, `.claude/hooks/guard.py`, `.github/workflows/ci.yml`, [ADR-007](adr/ADR-007-guardrails-for-repo-agents.md) | Every gate in one command; unsafe commands from a coding agent are blocked |
| QA skills | `.claude/skills/ai-guardrails`, `report-defect`, `evidence-entry` | Checking guardrails, filing defects, labelling claims, each with its own limits (added on 5 Dec) |
| Human gates | pull requests, GitHub Issues, `docs/EVIDENCE.md` | A person merges, owners close bugs, every claim carries a label |

## 3. Try it

```bash
cd backend
.venv/Scripts/python -m pytest tests/acceptance/test_guardrails.py -q      # .venv/bin on Linux/macOS
.venv/Scripts/python -m pytest tests/acceptance/test_part2.py -q -rs       # includes scenarios Q and R
```
No model key is needed.
