---
name: evidence-entry
description: Record a claim in docs/EVIDENCE.md with an honest label (statement §14D). Use after a test run, a manual session or a measurement.
---

# Evidence entry

## Format
`### EV-NN · title`, then: **Requirement**, **Label**, **Environment** (OS, commit), **Workload**, **Observed** (time BST), **Defects**, **Limitations**. Add the row to the Results index and update the requirement table.

## Labels
- **implemented**: code exists and a recorded run shows it working.
- **simulated**: works against replayed fixtures or the simulated cluster or Git.
- **measured**: a number with environment, commit, time, workload and method.
- **proposed**: designed, not built.
- **not tested**: claimed, not checked. Keep it visible.

## Guardrails
- Remediation and recovery are always **simulated** here.
- A component-level or stand-in-model check must say so; it is not evidence about a live model.
- State what the entry does not show. Never delete or rewrite an older entry.
