---
name: gitops-revert-pr
description: Undo a bad configuration change the GitOps way, with a field-level revert pull request (R11 saga). Use whenever a controller owns the object.
applies_to:
  actions: [open_revert_pr]
  channels: [git]
tools: [list_changes, get_revision, query_metrics, propose_plan, open_revert_pr]
approvers: [sre-oncall, platform-engineer]
verify: [cause_removed, symptom_resolved]
---
# GitOps revert pull request (R11 saga)

**Why this way:** Argo CD or Flux continuously makes the cluster match Git. With self-heal on, a live edit is undone within seconds, so the fix has to land in Git.

## Saga (each step recorded; each step compensable)
| Step | Done when | Compensation if a later step fails |
|---|---|---|
| 1. Open revert PR | a **field-level** change: only the field the bad commit changed, back to its previous value (other edits in that file stay) | close the PR |
| 2. CI | the manifest validates | close the PR, report the CI error |
| 3. **Human approval** | a named `sre-oncall` or `platform-engineer` approves the exact arguments (args hash) | none needed: nothing merged |
| 4. Merge | the revert commit is on the main branch | revert the revert |
| 5. Sync confirmed | the controller reports the object synced to the new revision | re-sync, or revert the revert |
| 6. Verify | **cause removed** (live value = intended) *and* **symptom resolved** (SLI ≥ objective for the hold period) | back to planning with the reason; the second failure escalates |

## Preconditions (the safety chain checks them, not this text)
- No human changed the object recently, or a human approves anyway.
- No sync window is closed (otherwise wait and say so).
- Always **L1**: a human confirms every Git remediation. The agent may propose it, never execute it.

## Never
- `kubectl edit` an object a controller owns.
- Revert a whole commit when only one field caused the failure.
