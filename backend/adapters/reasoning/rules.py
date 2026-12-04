"""Deterministic Reasoning adapter: the baseline the LLM adapter is compared against, and its fallback.

It reads commit intent with keyword rules and writes a templated narrative from the facts the
core computed. It never sees raw log text as instructions; the commit message is quoted, not
obeyed. Every sentence states only what the evidence shows; gaps go to `unknowns`.
"""

from __future__ import annotations

import re

INTENT_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^EMERGENCY-", re.I), "deliberate emergency change by a human"),
    (re.compile(r"\b(cap|tighten|limit|reduce|lower|throttle)\b", re.I), "deliberately reduce a limit"),
    (re.compile(r"\b(raise|increase|restore|bump)\b", re.I), "raise or restore a limit"),
    (re.compile(r"\b(rollout|canary)\b", re.I), "progressive rollout of a new version"),
    (re.compile(r"\bretr(y|ies)\b", re.I), "add retries for resilience"),
    (re.compile(r"\b(revert|rollback|roll back)\b", re.I), "undo an earlier change"),
]


def commit_intent(message: str | None) -> str | None:
    if not message:
        return None
    for pattern, intent in INTENT_RULES:
        if pattern.search(message):
            return intent
    return "unclear from the message"


class RulesReasoner:
    name = "rules"

    def explain(self, facts: dict) -> dict:
        ch = facts.get("change") or {}
        message = ch.get("message")
        unknowns = list(facts.get("unknowns") or [])
        if not facts.get("mechanism"):
            missing = facts.get("missing_evidence") or []
            narrative = (f"{facts.get('service')} returns errors at {facts.get('user_visible_rate', 0):.2%} "
                         f"user-visible (burn {facts.get('burn', 0):.1f}x). No configuration change explains them "
                         "through a known mechanism, so the platform does not name a cause. Missing: "
                         + ("; ".join(missing) if missing else "a mechanism that links a change to the failures") + ".")
            return {"adapter": self.name, "intent": None, "intent_quote": None, "narrative": narrative,
                    "unknowns": unknowns + missing}
        what = f"{facts['object']} {facts['field']} {facts.get('old')} -> {facts.get('new')}"
        who = ""
        if ch.get("author"):
            who = f", committed by {ch['author'].split('@', 1)[0]} at {ch.get('committed_at')}"
            if ch.get("sha"):
                who += f" ({ch['sha']})"
        co = facts.get("co_changed") or []
        also = "".join(f"; the same commit also set {c['field']} {c['old']} -> {c['new']}" for c in co)
        narrative = (f"{facts['service']} returns errors at {facts['user_visible_rate']:.2%} user-visible "
                     f"(burn {facts['burn']:.1f}x, {facts['severity']}). Cause: {facts['mechanism_text']}, from "
                     f"{what}{who}{also}.")
        if facts.get("distinguishing_metric"):
            narrative += f" The distinguishing signal is {facts['distinguishing_metric']}."
        intent = commit_intent(message)
        if message and intent == "unclear from the message":
            unknowns.append("the commit message does not state why the value changed")
        return {"adapter": self.name, "intent": intent, "intent_quote": message, "narrative": narrative,
                "unknowns": unknowns}
