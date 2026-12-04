---
name: mesh-config-rollback
description: Set one mesh configuration field back to its last good value directly on the cluster (out of band). Only when no controller self-heals the object.
applies_to:
  actions: [roll_back]
  channels: [out_of_band]
tools: [query_metrics, list_changes, get_revision, propose_plan, roll_back]
approvers: [sre-oncall, platform-engineer]
verify: [cause_removed, symptom_resolved]
---
# Mesh configuration rollback (out of band)

## When
- The cause is one field on one mesh object, for example `DestinationRule … connectionPool.tcp.maxConnections 200 → 20`.
- **No controller self-heals that object.** If Argo CD or Flux owns it, the rollback would flap: the SelfHealOwnership guard refuses it, so use `gitops-revert-pr` instead.

## Steps
1. Read the current live value and the intended value (the previous good revision).
2. Propose `roll_back` with exactly `{field, to}`. The approval is bound to a hash of these arguments.
3. After a human approves, the executor applies "set field = value". Applying it twice changes nothing.
4. Verify: **cause removed** (live value = intended) and **symptom resolved** (SLI ≥ objective over the hold period).

## Never
- Roll back during an emergency change (an `EMERGENCY-` change record) without the human who made it.
- Roll back again after a rollback made things worse (scenario H): escalate instead.
