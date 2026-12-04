"""Remediation adapter: a simulated cluster (and GitOps controller) per incident. Labelled SIMULATED.

There is no real Kubernetes or Argo CD (the statement does not require one). Each incident gets
its own copy of the live object state, seeded from the observed configuration changes (the last
value each field reached). Applying an action changes that state and returns before/after, so
verification can check that the cause was really removed.

- roll_back (out of band): set the field(s) back. If a self-healing controller owns the path, it
  puts the Git value back right after (the flap the SelfHealOwnershipGuard exists to prevent;
  reachable only if a guard were bypassed).
- open_revert_pr (Git): a simulated pull request with saga steps; the controller syncs the merged
  value. The real Git repository and compensations are T3-S3.
- abort_canary / quarantine: set the canary weight / take the pod out of endpoints.
All operations are "set X to V", so applying twice has the effect of applying once.
"""

from __future__ import annotations

from core.model import Bundle


def _effective(ch):
    return ch.synced_at or ch.merged_at or ch.committed_at


class SimulatedCluster:
    name = "simulated_cluster"

    def __init__(self, store) -> None:
        self.store = store

    def seed(self, incident_id: str, bundle: Bundle) -> None:
        latest: dict[tuple[str, str], str | None] = {}
        for ch in sorted((c for c in bundle.changes if c.field), key=lambda c: (_effective(c) is None, _effective(c))):
            latest[(ch.object_ref, ch.field)] = ch.current_value
        for (obj, fld), value in latest.items():
            self.store.sim_set(incident_id, obj, fld, value, seed=True)

    def read(self, incident_id: str, object_ref: str, field: str) -> str | None:
        return self.store.sim_get(incident_id, object_ref, field)

    def _owner(self, bundle: Bundle, action: dict) -> dict | None:
        return next((c for c in bundle.context.get("controllers") or [] if c.get("self_heal")), None)

    def apply(self, incident_id: str, bundle: Bundle, action: dict) -> dict:
        """Returns {before, after, intended, steps, reverted_by}. Never raises for a known action."""
        self.seed(incident_id, bundle)
        name, target, args = action["action"], action["target"], action.get("args") or {}
        changes: dict[str, str | None] = {}
        if name in ("roll_back", "open_revert_pr"):
            changes[args["field"]] = args.get("to")
            for fld, value in (args.get("also") or {}).items():
                changes[fld] = value
        elif name == "abort_canary":
            changes["canary_weight_percent"] = str(args.get("canary_weight_percent", 0))
        elif name == "quarantine":
            changes["endpoints"] = "removed (quarantined)"
        before = {f: self.read(incident_id, target, f) for f in changes}
        steps: list[dict] = []
        if name == "open_revert_pr":
            ref = f"sim-pr/revert-{args.get('revert_of') or 'change'}"
            owner = self._owner(bundle, action)
            steps = [{"step": "pr_opened", "state": "done", "ref": ref},
                     {"step": "ci_passed", "state": "done", "ref": ref},
                     {"step": "approved", "state": "done",  # the recorded human approval, never the executor
                      "ref": "{actor} ({role})".format(**action["approval"]) if action.get("approval") else None,
                      "rationale": (action.get("approval") or {}).get("rationale")},
                     {"step": "merged", "state": "done", "ref": ref},
                     {"step": "synced", "state": "done",
                      "ref": f"{owner.get('name')} sync" if owner else "applied from Git"}]
        for fld, value in changes.items():
            self.store.sim_set(incident_id, target, fld, value)
        reverted_by = None
        owner = self._owner(bundle, action)
        if name == "roll_back" and owner:  # the controller restores what Git says: the fix flaps
            for fld, value in before.items():
                self.store.sim_set(incident_id, target, fld, value)
            reverted_by = f"{owner.get('name')} self-heal within {owner.get('revert_within_seconds', '?')} s"
        after = {f: self.read(incident_id, target, f) for f in changes}
        return {"before": before, "after": after, "intended": changes, "steps": steps, "reverted_by": reverted_by,
                "simulated": True}
