---
name: escalate-to-human
description: Hand the incident to a human with the full trajectory when no safe automated step exists, a budget is used up, or a fix already failed.
applies_to:
  actions: [escalate]
tools: [ask_operator, propose_plan]
approvers: []
verify: []
---
# Escalate to a human

## When
- The only step left would repeat a fix that already failed (scenario H).
- A refusal leaves no safe alternative.
- The agent's budget is used up, or it detected a loop.
- An approval request timed out. It escalates; it never auto-approves.

## Steps
1. Stop proposing actions.
2. Hand over with the trajectory: what was observed, what was tried, what each guardrail decided, and what is still unknown.
3. Ask the operator one specific question if one would unblock the next step.
