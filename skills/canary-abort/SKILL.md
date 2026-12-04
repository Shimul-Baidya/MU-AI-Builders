---
name: canary-abort
description: Send all traffic back to the stable version when a canary fails. Idempotent, reversible, one route, so it may run at L3 within guardrails.
applies_to:
  actions: [abort_canary]
tools: [query_metrics, get_trace, list_changes, propose_plan, abort_canary]
approvers: [sre-oncall, platform-engineer, service-owner]
verify: [cause_removed, symptom_resolved]
---
# Abort a failing canary

## When
- The errors come from the **canary** subset only, and the stable subset is healthy.
- Users at the edge may see a small burn. Blame the canary, not the service.

## Steps
1. Confirm with `query_metrics` that the canary's error ratio is far above stable's.
2. Propose `abort_canary` (`canary_weight_percent: 0`). Setting the weight to 0 twice equals once, and it can be undone by re-enabling the rollout.
3. At **L3** (the operator chose it) the agent may execute it within guardrails, then report. At L2 or below, a named human approves it first.
4. Verify that the canary's share is 0 and the edge SLI recovers.

## Never
- Abort a canary another human is actively steering (recent human change). The safety chain holds that.
