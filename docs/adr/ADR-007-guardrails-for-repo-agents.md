# ADR-007: Guardrails, skills and gates for the agents that build and operate the platform

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-05 |
| Drafted by | Nabin (T4-N1) |
| Requirements | Section 20 principle "guardrails are code outside the model", R17, Section 14 (optional CI job), "do not commit credentials" |

## Context

- The team builds this platform with coding agents, and operating it (restarts, kill tests, resets) is work an agent can do too.
- A mistake there has real cost: a force-push loses teammates' commits, `down -v` deletes the incident history we show as evidence, reading `.env` puts a key into a model's context, and a change after the code freeze breaks a competition rule (09:30 on 5 Dec: the rulebook prints 08:00, and the team reports the judges confirmed the later time).
- `CLAUDE.md` states these rules in text. ADR-003 already says a prompt is not a guardrail.

**This is not the product's agent.** The incident commander's runtime guardrails (R15, R16) live in `backend/core` and are covered by ADR-003. Nothing here adds to them.

## Decision

| Layer | What | Where |
|---|---|---|
| Rules (text) | What the agent should do | `CLAUDE.md` |
| Skills | Runbooks an agent loads for a task, with expected results and honesty rules | `.claude/skills/{preflight,stack-smoke,r17-kill-test,r7-telemetry-faults}` |
| Pre-tool guardrail (code) | Blocks force-push, rebase, hard reset, volume deletion, recursive delete of project folders, rewriting `events`, reading or writing `.env`, and changes after the freeze. Fails closed on input it cannot read | `.claude/hooks/guard.py`, wired in `.claude/settings.json` |
| Gates (code) | One script for secrets, lint, hexagonal boundary, tests, new seed, compose and UI build | `scripts/preflight.sh` |
| CI | Runs the gates, then the two-API stack with smoke, API-kill and worker-kill tests. No secrets; read-only token | `.github/workflows/ci.yml` |
| Containers | `no-new-privileges`, memory and process limits, rotated logs, an init process | `stack/compose.platform.yml` |

## Consequences

**Good**
- The same checks run for a person, an agent and CI.
- Rules that matter most do not depend on a model remembering them.

**Costs and limits**
- The hook matches command text. It stops mistakes, not a determined attacker: an obfuscated command or another tool gets past it. Permission prompts, review and branch protection are still needed.
- It can also block harmless text: during development it refused an edit script that only *wrote* the forbidden SQL into a file.
- It applies to Claude Code sessions in this repository and needs `python3` on the path. Other tools ignore it.
- CI has been linted and its steps run on a laptop; it has not run on GitHub until the workflow is pushed.
- Containers still run as root: changing the user would break the existing data volume and Linux bind mounts, too risky this close to the freeze.

## Alternatives considered

| Option | Why not |
|---|---|
| Written rules only | A prompt is not a guardrail (ADR-003). |
| Permission settings alone | Cannot express the freeze time or "reading `.env` through a shell command". |
| Logic written inside the CI workflow | Could not be run or tested on a laptop. |

## How we check it

- `scripts/tests/test_agent_guard.py`: blocked commands are blocked, normal work is allowed, bad input is refused.
- `scripts/tests/test_agent_skills.py`: every skill has front matter and every file it names exists.
- `scripts/tests/test_secret_scan.py`: planted keys are found and never printed.
- `scripts/smoke_stack.py`, `scripts/chaos_worker.py`: refusals and exactly-once execution seen from outside the running stack (`docs/EVIDENCE.md` EV-17).
