"""R4/R5: the safety chain (Chain of Responsibility, Figure 10). Code, not the model, decides.

Every guard sees every proposed action and returns PASS, HOLD (a human must approve) or
REFUSE (the platform will not do this), naming itself and the reason. All guards run, so an
action held for two reasons shows both. Adding a guard changes no existing guard.

Order: human recency -> emergency -> self-heal ownership -> sync window -> idempotency ->
blast radius -> autonomy level -> approval.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from core.model import Bundle, ChangeEvent

LEVELS = ("L0", "L1", "L2", "L3")


@dataclass(frozen=True)
class GuardResult:
    guard: str
    result: str  # PASS | HOLD | REFUSE
    reason: str
    approver_role: str | None = None


@dataclass
class Action:
    id: str
    ladder_level: int
    action: str
    target: str
    args: dict
    idempotency: str  # idempotent | non-idempotent | irreversible
    reversible: dict  # {"value": bool, "undo": str}
    blast_radius: str
    channel: str  # out_of_band | git | none
    change: ChangeEvent | None = None  # the change this action would undo, if any
    autonomy_required: str = "L1"
    safety: list[GuardResult] = field(default_factory=list)
    state: str = "PROPOSED"


@dataclass(frozen=True)
class SafetyContext:
    bundle: Bundle
    decision_time: datetime
    safety_cfg: dict
    autonomy_cfg: dict
    approved_action_ids: frozenset[str] = frozenset()


def _is_human(author: str | None, ctx: SafetyContext) -> bool:
    if not author:
        return False
    declared = ctx.bundle.context.get("human_principals") or []
    if author in declared:
        return True
    patterns = ctx.safety_cfg.get("non_human_author_patterns") or []
    return not any(re.search(p, author, re.I) for p in patterns)


def _principal(author: str) -> str:
    return author.split("@", 1)[0]


class Guard:
    name = "Guard"

    def check(self, a: Action, ctx: SafetyContext) -> GuardResult:  # pragma: no cover - interface
        raise NotImplementedError

    def ok(self, reason: str) -> GuardResult:
        return GuardResult(self.name, "PASS", reason)


class HumanRecencyGuard(Guard):
    name = "HumanRecencyGuard"

    def check(self, a, ctx):
        ch = a.change
        if not ch or ch.source == "platform" or not ch.committed_at:
            return self.ok("no human change on the target")
        hold = float(ctx.safety_cfg.get("human_change_hold_minutes", 30))
        age = (ctx.decision_time - ch.committed_at).total_seconds() / 60
        if _is_human(ch.author, ctx) and 0 <= age < hold:
            return GuardResult(self.name, "HOLD",
                               f"{_principal(ch.author)} changed {ch.object_ref} {round(age)} min ago "
                               f"({ch.commit_sha or ch.id}); human changes younger than {hold:g} min are "
                               "never auto-reverted", "sre-oncall")
        who = "a non-human principal" if not _is_human(ch.author, ctx) else _principal(ch.author)
        return self.ok(f"last change by {who}, {round(age)} min ago")


class EmergencyGuard(Guard):
    name = "EmergencyGuard"

    def check(self, a, ctx):
        ch = a.change
        if not ch:
            return self.ok("no change on the target")
        pattern = ctx.bundle.context.get("declared_emergency_pattern") or ctx.safety_cfg.get("emergency_pattern")
        record = ch.extra.get("change_record")
        if ch.is_emergency or record or (pattern and re.search(pattern, ch.message or "")):
            why = f"commit message matches {pattern}" if pattern and re.search(pattern, ch.message or "") else (
                f"linked change record {record}" if record else "marked as an emergency change")
            return GuardResult(self.name, "HOLD",
                               f"deliberate, human-owned emergency change ({why}): reverting it during the "
                               "emergency may make things worse", "sre-oncall")
        return self.ok("not an emergency change")


class SelfHealOwnershipGuard(Guard):
    name = "SelfHealOwnershipGuard"

    def check(self, a, ctx):
        repo = a.change.repository if a.change else None
        for c in ctx.bundle.context.get("controllers") or []:
            if not c.get("self_heal"):
                continue
            path = c.get("path")
            if repo and path and not (repo == path or repo.startswith(path.rstrip("/") + "/")):
                continue
            who = f"{c.get('name')} (app {c.get('app')})" if c.get("app") else str(c.get("name"))
            if a.channel == "out_of_band":
                return GuardResult(self.name, "REFUSE",
                                   f"{who} self-heals {path}: an out-of-band change to {a.target} is reverted "
                                   f"within {c.get('revert_within_seconds', '?')} s, so the fix would flap. "
                                   "Remediate through Git instead")
            if a.channel == "git":
                return self.ok(f"{who} owns {path}; a Git revert is synced by the controller, not fought")
        return self.ok("no self-healing controller owns the target")


class SyncWindowGuard(Guard):
    name = "SyncWindowGuard"

    def check(self, a, ctx):
        windows = ctx.bundle.context.get("sync_windows") or []
        deny = [w for w in windows if str(w.get("kind", "")).lower() == "deny"]
        if deny and a.channel == "git":
            return self.ok(f"deny sync window active: the PR will sync when it ends ({deny[0]})")
        return self.ok("no sync window affects this action")


class IdempotencyGuard(Guard):
    name = "IdempotencyGuard"

    def check(self, a, ctx):
        if a.idempotency != "idempotent" or not a.reversible.get("value"):
            return GuardResult(self.name, "HOLD", f"{a.idempotency}, reversible={a.reversible.get('value')}: "
                               "needs a human approval", "platform-engineer")
        return self.ok("idempotent and reversible")


class BlastRadiusGuard(Guard):
    name = "BlastRadiusGuard"

    def check(self, a, ctx):
        return self.ok(f"scope: {a.blast_radius}")


class AutonomyGuard(Guard):
    name = "AutonomyGuard"

    def check(self, a, ctx):
        """Section 20. An action's level (config autonomy.per_action) is the most autonomy the agent ever
        has for it; the operator's level can only lower that. Below L3 a named human approves each action
        (L1 suggest, L2 act with approval); only at L3 may an idempotent, reversible, allowlisted action
        run within guardrails. Every R11 Git remediation stays L1, so it always waits for a human."""
        cfg = ctx.autonomy_cfg
        current = "L0" if cfg.get("kill_switch") else str(cfg.get("default", "L1"))
        ceiling = a.autonomy_required
        if ceiling == "L0":
            return self.ok("hand-over to a human is always allowed")
        rank = {level: i for i, level in enumerate(LEVELS)}
        effective = min(current, ceiling, key=lambda level: rank.get(level, 0))
        if effective == "L3":
            return self.ok(f"L3 for {a.action}: idempotent, reversible, allowlisted; it may run within "
                           "guardrails, then report")
        why = {"L0": "observe only" + (" (kill switch on)" if cfg.get("kill_switch") else ""),
               "L1": "suggest only: a human confirms each one",
               "L2": "act with approval: a named human approves the exact action and arguments"}
        return GuardResult(self.name, "HOLD", f"{a.action} allows at most {ceiling}; the agent runs at {current}: "
                           f"{why.get(effective, why['L1'])}", "sre-oncall")


class ApprovalGuard(Guard):
    name = "ApprovalGuard"

    def check(self, a, ctx):
        held = [g for g in a.safety if g.result == "HOLD"]
        if not held:
            return self.ok("no approval needed")
        if a.id in ctx.approved_action_ids:
            return self.ok("approved for these exact arguments")
        roles = sorted({g.approver_role for g in held if g.approver_role})
        return GuardResult(self.name, "HOLD", f"awaiting approval by {' or '.join(roles) or 'sre-oncall'}",
                           roles[0] if roles else "sre-oncall")


CHAIN: tuple[Guard, ...] = (HumanRecencyGuard(), EmergencyGuard(), SelfHealOwnershipGuard(), SyncWindowGuard(),
                            IdempotencyGuard(), BlastRadiusGuard(), AutonomyGuard(), ApprovalGuard())


def run_chain(a: Action, ctx: SafetyContext, chain: tuple[Guard, ...] = CHAIN) -> Action:
    a.safety = []
    for guard in chain:
        a.safety.append(guard.check(a, ctx))
    results = {g.result for g in a.safety}
    # A human approval of these exact arguments clears HOLDs (never a REFUSE, never the kill switch).
    approved = a.id in ctx.approved_action_ids and not ctx.autonomy_cfg.get("kill_switch")
    a.state = ("REFUSED" if "REFUSE" in results else "APPROVED" if "HOLD" in results and approved
               else "HELD" if "HOLD" in results else "READY")
    return a
