---
name: pod-quarantine
description: Take one crashing pod out of load balancing while the rest of the service keeps serving. Not idempotent, so it always needs a human approval.
applies_to:
  actions: [quarantine]
tools: [query_metrics, query_logs, get_trace, propose_plan, quarantine]
approvers: [sre-oncall, service-owner]
verify: [cause_removed, symptom_resolved]
---
# Quarantine one pod

## When
- One pod (named in the evidence) produces the errors; its siblings are healthy.

## Steps
1. Name the pod from metrics, logs or traces, with evidence IDs.
2. Propose `quarantine` for that pod only. Blast radius: one pod.
3. It is **not idempotent** (the replacement pod gets a new name), so it stays at L2: a named human approves it.
4. Verify that the errors from that pod stop and the service SLI recovers.

## Never
- Quarantine more than one pod at once, or a pod that isn't named by the evidence.
