# Skills: the agent's runbooks

Each folder holds one `SKILL.md`: a DevOps runbook the Sardar (our bounded agent) must follow. The YAML front
matter is machine-checked; the body is the procedure, given to the model as trusted guidance.

| Field | Enforced by | Meaning |
|---|---|---|
| `name`, `description` | `core/agent/skills.py` | identity; shown on the plan and in the trajectory |
| `applies_to.actions` / `channels` / `phase` | `core/agent/skills.py` | which plan actions (or the investigation phase) this runbook covers |
| `tools` | **tool guardrail** in `core/agent/loop.py` | least privilege: a write tool runs only under a runbook that lists it, and only for the plan action it covers |
| `approvers` | shown to humans; approval roles are enforced in `core/commands.py` | who signs |
| `verify` | `core/verify.py` | what "fixed" means: cause removed and/or symptom resolved |

A skill can never raise autonomy: the levels live in `config/agent.yaml` and the safety chain decides. A plan
action that no skill covers is not proposed by the agent: a human decides. `GET /api/skills` lists them, with any
problems found (an unknown tool, a missing field).
