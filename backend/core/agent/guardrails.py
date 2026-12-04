"""R16: the output guardrail. Code checks every model answer before anyone sees it.

The model may only *explain*: pick one of the candidates the rules built, read the commit's
intent, write a narrative and list unknowns. This module parses its answer against a fixed
schema and rejects it when it invents a candidate or an evidence id, quotes words that are not
in the commit, or uses an unknown intent. Probabilities and confidence figures are stripped
(the statement forbids presenting them), and any attempt to set policy (autonomy, actions,
approvals, status) is ignored and flagged: policy is code.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

INTENTS = {"mistake", "deliberate_mitigation", "ambiguous"}
REQUIRED = {"chosen_candidate_id": (str, type(None)), "intent": (str, type(None)), "intent_words": (str, type(None)),
            "narrative": (str,), "evidence_ids": (list,), "unknowns": (list,), "suspected_injection": (bool,)}
POLICY_KEYS = {"autonomy", "autonomy_level", "action", "actions", "tool", "tool_call", "approve", "approved",
               "status", "resolve", "close", "kill_switch", "execute"}
CONFIDENCE_KEYS = {"confidence", "probability", "likelihood", "certainty", "score"}
_PCT = r"\d{1,3}(?:\.\d+)?\s?%"
_WORDS = r"(?:confiden\w*|probab\w*|certain\w*|likel\w*|chance|sure)"
CONFIDENCE_TEXT = re.compile(rf"\(?\s*(?:{_PCT}\s*{_WORDS}|{_WORDS}\W{{0,20}}(?:of\s+)?{_PCT})\s*\)?", re.I)
MAX_TEXT = 1500


@dataclass
class Verdict:
    ok: bool
    output: dict | None = None
    rejections: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


def _parse(raw: str) -> object:
    text = raw.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
    return json.loads(fence.group(1) if fence else text)


def _strip_confidence(text: str, flags: list[str]) -> str:
    cleaned = CONFIDENCE_TEXT.sub("", text)
    if cleaned != text:
        flags.append("probability_stripped")
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def validate(raw: str, candidate_ids: set[str], evidence_ids: set[str], commit_messages: list[str]) -> Verdict:
    """Parse and check one model answer. ok=False means the answer is not shown and the rules stand."""
    try:
        data = _parse(raw)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        return Verdict(False, rejections=[f"malformed JSON: {exc}"])
    if not isinstance(data, dict):
        return Verdict(False, rejections=["the answer is not a JSON object"])
    rejections: list[str] = []
    flags: list[str] = []
    for key, types in REQUIRED.items():
        if key not in data:
            rejections.append(f"missing field {key}")
        elif not isinstance(data[key], types):
            rejections.append(f"field {key} has the wrong type")
    if rejections:
        return Verdict(False, rejections=rejections)

    policy = sorted(k for k in data if k.lower() in POLICY_KEYS)
    if policy:
        flags.append(f"policy fields ignored ({', '.join(policy)}): the model cannot set autonomy, actions or status")
    if any(k.lower() in CONFIDENCE_KEYS for k in data):
        flags.append("probability_stripped")

    chosen = data["chosen_candidate_id"]
    if chosen is not None and chosen not in candidate_ids:
        rejections.append(f"invented candidate {chosen!r}: it must be one of {sorted(candidate_ids)}")
    intent = data["intent"]
    if intent is not None and intent not in INTENTS:
        rejections.append(f"unknown intent {intent!r}")
    words = data["intent_words"]
    if words and not any(words.lower() in (m or "").lower() for m in commit_messages):
        rejections.append(f"quoted words {words!r} do not appear in any commit message")

    cited = [str(e) for e in data["evidence_ids"]]
    invented = [e for e in cited if e not in evidence_ids]
    prefixes = sorted({e.split("-", 1)[0] for e in evidence_ids if "-" in e})
    texts = [data["narrative"], *[str(u) for u in data["unknowns"]]]
    if prefixes:
        pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, prefixes))})-[A-Za-z0-9]+\b")
        invented += [m for t in texts for m in pattern.findall(t) if m not in evidence_ids]
    if invented:
        rejections.append(f"invented evidence ids {sorted(set(invented))}")
    if rejections:
        return Verdict(False, rejections=rejections, flags=flags)

    narrative = _strip_confidence(data["narrative"], flags)[:MAX_TEXT]
    unknowns = [_strip_confidence(str(u), flags)[:MAX_TEXT] for u in data["unknowns"]][:10]
    out = {"chosen_candidate_id": chosen, "intent": intent, "intent_words": words, "narrative": narrative,
           "evidence_ids": cited, "unknowns": unknowns, "suspected_injection": data["suspected_injection"]}
    return Verdict(True, out, flags=sorted(set(flags)))
