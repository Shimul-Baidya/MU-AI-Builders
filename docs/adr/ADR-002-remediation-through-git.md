# ADR-002: Remediate through Git so we never fight the GitOps controller

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-04 |
| Drafted by | Nabin (T1-N1) |
| Requirements | R4, R5, **R11**, scenario G, variants `gitops-revert-conflict`, `gitops-sync-window`, `gitops-flux-slow`, 14B alert 3. Section 19 requires this ADR. |

## Context

- **Git is the source of truth for the mesh config.** In scenario G, the Argo CD application `infra-mesh` owns the path `infra/mesh` with `auto_sync: true` and `self_heal: true`. It reverts live drift within about 30 s, with a growing backoff (2, 6, 18, 54, 162, 300 s in the corrected fixture).
- **The bad value is in Git.** If the platform patches the live `DestinationRule` back to the good value (an "out-of-band" fix), the controller puts the bad value back. The corrected reading (errata #9) describes the result: the error rate flaps between about 0.7% and 14%, while the budget keeps burning and the audit trail shows two systems undoing each other. The fixture records this as `argocd_app_sync_total{initiated_by="self-heal"}` = 6.
- **Other controller behaviours change the right answer:**
  - In `gitops-sync-window`, a **deny window** is active. Self-heal will not fight an out-of-band fix, but a merged PR also will not sync until the window ends.
  - In `gitops-flux-slow`, Flux reconciles every **10 minutes**. An out-of-band fix looks like it worked, then silently regresses at the next reconcile.
- **Reverting a whole commit or revision is too blunt.** In `gitops-revert-conflict`, a later `EMERGENCY-1142` commit (change record CHG-2207) by a different person changed another field of the same object. Rolling the object back to an older revision would also undo that deliberate emergency change.

## Decision

1. **Git is the only write channel for an object a controller owns.** The Remediation port has two adapters: `git_pr` (default for config rollbacks) and `simulated_cluster` (direct changes, used only for objects no controller owns, or when a human explicitly chooses it).
2. **The safety chain decides by channel, not just by action.** `SelfHealOwnershipGuard` (guard 3 of 8) REFUSEs an out-of-band action when a controller with `self_heal: true` owns the path. The refusal names the guard and attaches the evidence: `argocd_app_info self_heal=true`, the self-heal sync count and the flap log lines. The incident escalates. The same rollback through the `git_pr` channel passes this guard.
3. **Controller ownership is observed, not configured.** It comes from the environment (fixture `context.controllers`, or the adapter's live state). A static entry in `config/slo.yaml` would make the guard refuse in scenarios that have no controller.
4. **Field-level revert, not `git revert`.** `open_revert_pr` creates a branch that sets **only the implicated field** back to its previous value. CI checks two things: the YAML is valid, and the change does not undo a later `EMERGENCY-` change. If the emergency change touched the same field, the action is HELD and names the change record.
5. **Remediation is a Saga with compensations**, run in reverse if a later step fails:

   | Step | Action | Compensation |
   |---|---|---|
   | 1 | Safety chain | none |
   | 2 | Open revert PR (field-level) | Close the PR, delete the branch |
   | 3 | Human approval (L1 by default) and CI | none |
   | 4 | Merge | Re-apply the previous revision |
   | 5 | Controller sync confirmed | Re-enable auto-sync, if a human had paused it |
   | 6 | Verify (ADR-005 evaluator, hold period) | none |

6. **Predict, don't guess, controller timing.** `SyncWindowGuard` annotates a PR with the time the deny window ends and does not false-refuse out-of-band fixes during it. For a Flux-style interval, the plan states that an out-of-band fix "will silently regress at the next reconcile (~10 min)".
7. **"Cause removed" means the live state matches Git after a confirmed sync.** It is recorded separately from "symptom resolved" (R12). If the controller reverts a platform action anyway, alert 3 ("a self-healing controller reverts a platform action") fires.

## Consequences

**Good**
- There is no flapping and no tug-of-war. Desired state and live state converge once, through the controller itself.
- Every remediation is a reviewed, attributable Git change. Rolling back the remediation is just another PR.
- The platform needs no controller admin rights, such as pausing auto-sync. That is least privilege.
- The same mechanism handles Argo CD, sync windows and Flux, because the guard reads the controller's observed behaviour.

**Costs**
- It is slower than a live patch: PR, approval, CI, merge and sync take minutes, not seconds. For a SEV-1 this is a real trade-off, so the UI shows the expected sync time.
- A human may still decide to pause auto-sync and patch live. That is the human's call, recorded as their decision, never the agent's.
- The Git host, CI and controller are simulated (`sim/infra-mesh/` and a simulated controller). `docs/EVIDENCE.md` labels these results "simulated".

## Alternatives considered

| Option | Why not |
|---|---|
| Patch live, out-of-band | The controller reverts it (scenario G). The flap burns budget and confuses the audit trail. |
| Pause auto-sync, then patch live | Git still holds the bad value, so the next re-enable or sync restores the outage. It also needs controller admin rights and hides drift. It stays available only as a held, human-approved step. |
| `git revert <sha>` or roll back to the previous revision | It can undo unrelated or deliberate changes on the same object (`gitops-revert-conflict`, CHG-2207). |
| Race the controller by re-patching after each self-heal | It never converges and is the opposite of a bounded agent. |

## How we check it

Update 5 Dec: the `git_pr` adapter and the Saga are built and selected with `remediation: git_pr` in `config/adapters.yaml` (default `simulated_cluster`). G was run through it on the Docker stack (EVIDENCE EV-20); compensation order is covered by `tests/unit/test_git_pr.py`. The gitops variants below are still planned.

Checks:
- **G:** out-of-band rollback REFUSED by `SelfHealOwnershipGuard`, escalated, Git PR path proposed at L1, then approve, merge, sync confirmed and verify. Alert 3 fires (T2-S1, T3-S3, T4-S2).
- **`gitops-revert-conflict`:** the PR diff touches one field only. The emergency change is untouched or named in a HOLD (T3-S3).
- **`gitops-sync-window`:** no false refusal, and the expected sync time is shown (T3-S3).
- **`gitops-flux-slow`:** the "silent regression in about 10 minutes" prediction is shown (T3-S3).
- **Saga compensation:** fail the merge step in a test and assert the PR is closed and the branch deleted, in reverse order (T3-S3).
- **UI:** Saga timeline and safety-chain chips naming the guard (T3-Z1, T2-Z1).
