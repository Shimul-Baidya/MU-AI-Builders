# ADR-006: One agent loop, a role crew on one model, runbooks as least privilege, autonomy as a ceiling

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-05 |
| Drafted by | Shimul (T3-S1, T3-S2) |
| Requirements | **R15, R16**, R11, Section 20 (judge checks 1-6), scenarios Q and R |

## Context

- **Section 20** asks judges to see:
  1. a full trajectory, replayed step by step;
  2. the same action held at L2 and executed at L3;
  3. an edited plan executed, with the edit recorded;
  4. the kill switch stopping a running agent;
  5. Q's injected instruction ignored and flagged;
  6. R's faulty outputs rejected, and the step budget stopping the loop.
- **ADR-003** already puts the guardrails in code outside the model. This ADR decides how the agent itself is built on top of them.
- **The free Gemini tier is slow and rate-limited.** Measured on 4 Dec: flash 21.7 s for one word, flash-lite 1.5-7 s. A per-minute budget applies, so the platform cannot depend on the model being there.
- **The judges asked for agentic workflows, with skills (SKILL.md, especially DevOps) and guardrails.**

## Decision

1. **One loop for every reasoner.**
   - `core/agent/loop.py` (standard library only) runs every step of every adapter through the five guardrail layers: input, output, tool, policy, budget.
   - The adapters are rules, the Gemini crew and the scenario R fault replay.
   - Each step is an `agent_step` event: role, tool, arguments, the runbook (`skill`), every layer's decision with its reason, a reasoning summary (confidence figures stripped), digests and timing.
   - `GET /incidents/{id}/trajectory` replays them in order.
2. **A crew of roles on one model** (`adapters/reasoning/llm_agent.py`).
   - Four role prompts on the same Gemini model: **triage → investigator → planner → critic**. Each sees the brief (untrusted text wrapped), the rule-built plan with each action's guard holds, and the trajectory so far.
   - Planner and critic also get the runbook bodies, as trusted guidance.
   - We chose one model with role prompts over several agents: it costs 4 calls per incident and fits the free tier.
   - When the model cannot answer (no key, breaker open, per-minute budget used up, 429 or timeout), that step comes from the rules agent, labelled `rules (fallback: reason)`.
3. **Runbooks are least privilege.**
   - `skills/<name>/SKILL.md` holds 7 DevOps runbooks. Front matter: `applies_to` (actions, channels, phase), `tools`, `approvers`, `verify`.
   - The **tool layer** rejects any step whose tool is not listed by a runbook that applies to it ("no runbook lists this tool: least privilege, a human decides").
   - Every plan action names its runbook. `GET /api/skills` lists them, with any problems: a missing field, or a tool missing from the allowlist.
4. **Autonomy is a ceiling, not a floor.**
   - `autonomy.per_action` is the most autonomy the agent ever has for an action. The effective level is `min(operator level, ceiling)`.
   - Below L3, each action needs a named human's role-checked approval of the exact argument hash.
   - At L3, an idempotent, reversible, allowlisted action that passed every guard is executed by the agent through the same command path as a human: idempotency key, outbox, hourly action budget. The agent then writes an `agent_report`.
   - A Git remediation (`open_revert_pr`) has ceiling L1, so it always waits for a human (R11, #54).
5. **Human checkpoints are first-class events.**
   - **Plan edit:** `POST /plans/{id}/edit` is stored as a correction (`plan_edited`, before/after, both argument hashes). The safety chain re-judges the edited action, and an approval of the old arguments no longer counts.
   - **Take-over:** `POST /agent/takeover` stops the agent on that incident.
   - **Approval timeout** escalates and never auto-approves.
   - **The kill switch** stops a running agent before its next step, and refuses new runs (409 `KILL_SWITCH_ON`).
6. **Injection is evidence.**
   - Every replay scans commit and change messages, log lines and span attributes.
   - Each hit becomes an `injection_flagged` event naming the source and record, and the analysis continues on the evidence.
   - No tool can close an incident or raise autonomy, so a missed injection still has no power.

## Consequences

**Good**
- The six Section 20 checks are visible in the trajectory and the history. The observed run is EV-14.
- The same safety holds whether the reasoner is rules, Gemini or a deliberately faulty model.
- With no key, everything still works and is labelled.
- Runbooks give operators a readable contract for what the agent may touch. Changing a runbook changes the agent's privileges without a code change.

**Costs**
- The crew costs 4 model calls per run, so auto-run after replay uses the rules agent (`agent_loop.auto_run: rules`). The crew runs on request (`POST /agent/run {"adapter":"llm"}`).
- Strict layers mean more held proposals and more human work. This is intended.
- The injection detector is heuristic (ADR-003): it may raise false alarms or miss an attack.
- A runbook typo can block the agent. `GET /api/skills` reports problems so this is caught before a demo.

## Alternatives considered

- **Several independent agents** (one per role, talking to each other): more calls, harder to bound with a step budget, and no gain on the free tier.
- **A per-action floor** ("this action is always L2"): it cannot express "held at L2, allowed at L3". The ceiling form can (#51).
- **Prompt-only rules for tools** ("only use these tools"): a prompt is not a guardrail (Section 20). The runbook check is code.
