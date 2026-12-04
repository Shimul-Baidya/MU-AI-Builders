"""Deterministic Reasoning adapter: the baseline the LLM adapter is compared against, and its fallback.

It reads commit intent with keyword rules and writes a templated narrative from the facts the
core computed. It never sees raw log text as instructions; the commit message is quoted, not
obeyed. Every sentence states only what the evidence shows; gaps go to `unknowns`.
"""

from __future__ import annotations

import re

# Intent vocabulary is MASTER_PLAN §5 item 9: mistake | deliberate_mitigation | ambiguous.
# First match wins. "hotfix" without an EMERGENCY- change number is a hint, not a verified
# mitigation (statement §7), so it stays ambiguous: the LLM prompt carries the same rule.
INTENT_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^EMERGENCY-\d+", re.I), "deliberate_mitigation"),
    (re.compile(r"\b(typo|mistake|accident(al(ly)?)?|oops|unintended|wrong value)\b", re.I), "mistake"),
    (re.compile(r"\bhot-?fix\b", re.I), "ambiguous"),
]


def commit_intent(message: str | None) -> tuple[str | None, str | None]:
    """(intent, the words relied on). No matching words -> ambiguous: never guess a motive."""
    if not message:
        return None, None
    for pattern, intent in INTENT_RULES:
        m = pattern.search(message)
        if m:
            return intent, m.group(0)
    return "ambiguous", None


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
        intent, words = commit_intent(message)
        if intent == "ambiguous":
            unknowns.append(f"whether the change was a deliberate mitigation: the message says {words!r} but carries "
                            "no EMERGENCY- change number" if words else
                            "why the value changed: the commit message does not say")
        quote = message.splitlines()[0] if message else None
        return {"adapter": self.name, "intent": intent, "intent_quote": quote, "intent_words": words,
                "narrative": narrative, "unknowns": unknowns}
