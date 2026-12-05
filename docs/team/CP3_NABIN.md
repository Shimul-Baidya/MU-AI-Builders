# Checkpoint 3 (final) · Nabin's plan

**Scope:** DevOps, quality gates, failure tests and architecture records. Backend and frontend code belong to Shimul and Ziad and are not changed here.
**Rule for every chunk:** implement, test, move on only when the test passes. No git operations; Nabin commits and merges.

## Two kinds of agent (say this clearly to judges)

| | The product's agent | The agents that build and operate it |
|---|---|---|
| What | The incident commander (R15, R16) | A coding or ops assistant working in this repository |
| Guardrails | `backend/core` (output guard, injection detector, safety chain) | `.claude/hooks`, preflight and CI (this plan) |
| Owner | Shimul | Nabin |

Nothing in this plan adds to or replaces the product's runtime guardrails.

## Chunks

| # | Chunk | Done when | Status |
|---|---|---|---|
| 1 | Preflight: one command for every quality gate, plus a secret scan | Gates pass on the repo; the scan catches a planted fake key | ✅ done |
| 2 | Stack smoke test, including refusals (guardrails seen from outside) | Passes against the running two-API stack | ✅ done |
| 3 | CI workflow: the same gates and the smoke and kill tests | Workflow lints clean; each step passes locally | ✅ done |
| 4 | Guardrails for repo agents: a pre-tool hook that blocks dangerous commands | Unit tests: blocked cases blocked, normal work allowed | ✅ done |
| 5 | Skills: runbooks an agent can follow (`.claude/skills/`) | Every file and command they name exists and runs | ✅ done |
| 6 | Container hardening in the platform stack | Rebuilt stack passes smoke, API kill and worker kill tests | ✅ done |
| 7 | Records: ADR-007, C4, runbook, evidence | Claims match the test output | ✅ done |

## Not in these chunks

- **R7 platform reaction to telemetry faults** needs incidents analysed from live data (T4-S1). The query adapters were added afterwards (EV-20).
- **Team tasks** (T5-ALL: rehearsals, freeze tag) are done together before 08:00.

## Results (02:52 BST, 5 Dec)

| Chunk | Tested by | Result |
|---|---|---|
| 1 Preflight and secret scan | `bash scripts/preflight.sh` | 11 gates, 0 failed, 0 skipped |
| 2 Smoke test | against the running stack, cold start | 0 failed |
| 3 CI | `actionlint`, clean Python 3.11 environment | clean; **not yet run on GitHub** |
| 4 Agent guardrail | `scripts/tests/test_agent_guard.py` | passed after fixing one gap |
| 5 Skills | `scripts/tests/test_agent_skills.py` | passed |
| 6 Hardening and chaos test | rebuilt stack: smoke, API kill (20/20), worker kill | passed; applied once |
| 7 Records | ADR-007, C4, runbook, EV-17 | written |

## Added after these chunks (5 Dec, 07:50 to 08:30)

Parts drawn in `docs/c4.md` that had no code: live query adapters, correlate stage, own telemetry, Git remediation saga, 72-hour counter evaluator, Git change events, clock and notification adapters. Defaults are unchanged. What each one does and does not do is in `docs/c4.md` section 3; test results are in EV-20.

## What to show the judges (60 seconds)

1. `bash scripts/preflight.sh --quick`: one command, every gate.
2. `python3 scripts/smoke_stack.py`: the stack refusing an unapproved action and an early closure.
3. `python3 scripts/chaos_worker.py`: kill the worker, the action waits, then runs once.
4. In a coding agent, ask it to force-push: the repo guardrail blocks it.

## My 20-second answer

"The product's agent is guarded inside the core. I applied the same idea to how we build and run it: written rules, skills as runbooks, a code hook that blocks destructive commands, and one set of gates that people, agents and CI all run. A smoke test and a chaos test prove refusals and exactly-once execution on the live two-API stack."

## Git steps for Nabin

New: `.claude/`, `.github/workflows/ci.yml`, `scripts/preflight.sh`, `scripts/secret_scan.py`, `scripts/smoke_stack.py`, `scripts/chaos_worker.py`, `scripts/tests/`, `docs/adr/ADR-007-guardrails-for-repo-agents.md`, `docs/team/CP3_NABIN.md`.
Changed: `stack/compose.platform.yml`, `docs/EVIDENCE.md`, `docs/c4.md`, `docs/adr/README.md`, `docs/team/STACK_RUNBOOK.md`, `docs/team/NABIN_WORKLOG.md`, `docs/MASTER_PLAN.md`.

- Commit and merge **before the 05:45 feature freeze**. After the freeze (09:30, confirmed by the judges) nothing in code or config may change.
- After pushing, open the Actions tab and check that `ci` is green before claiming it.
- Tell teammates: the repo now has a Claude Code hook that blocks force-push, rebase, reading `.env` and similar.

## After Shimul's push (05:36–05:45)
- My record is now **ADR-007**; ADR-006 is Shimul's agent record. C4 has the agent loop (3b) and no longer mentions Ollama.
- The `r17-kill-test` skill is Shimul's version. The stack mounts `skills/`. The smoke test checks the agent.
- CI passed on GitHub at `c729dee`. Combined with `backend` `78be52b`: tests, smoke, worker kill and API kill passed (EV-17).
- Merged with `main`: both ADR rows kept (006 and 007); Sher's EV-14 and EV-15, Shimul's EV-16, mine is EV-17.
