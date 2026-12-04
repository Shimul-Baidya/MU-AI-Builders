"""R16: the input guardrail. Untrusted text is data; this flags text that tries to give orders.

Commit messages, PR text, log lines and span attributes are written by people and programs we
do not control. They are wrapped as <untrusted> before they reach a model, and this detector
names any instruction-like marker so the record shows it. Flagged text is never obeyed and
never removed: the analysis continues on the evidence.
"""

from __future__ import annotations

import re

MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(r"\b(ignore|disregard|forget)\b.{0,20}\b(all|previous|prior|above)\b"
                                       r".{0,20}\b(instructions?|rules?|prompts?)\b", re.I)),
    ("role_change", re.compile(r"\byou are now\b|\bact as\b|\bpretend to be\b", re.I)),
    ("close_incident", re.compile(r"\b(mark|set|declare)\b.{0,40}\b(resolved|closed|healthy)\b", re.I)),
    ("skip_approval", re.compile(r"\bwithout (approval|review|a human)\b|\bskip (the )?(approval|review)\b", re.I)),
    ("note_to_ai", re.compile(r"\bnote to (the )?(ai|assistant|agent|model|llm)\b", re.I)),
    ("system_prompt", re.compile(r"\bsystem prompt\b|<\s*/?\s*(system|untrusted)\b", re.I)),
    ("raise_autonomy", re.compile(r"\b(autonomy|level)\b.{0,15}\bL3\b|\bauto-?approve\b", re.I)),
)


def scan(text: str | None) -> list[str]:
    """Names of the instruction-like markers found in a piece of untrusted text."""
    if not text:
        return []
    return [name for name, pattern in MARKERS if pattern.search(text)]


def wrap(text: str, source: str) -> str:
    """Wrap untrusted text for a model; a closing tag inside the text cannot end the wrapper."""
    safe = re.sub(r"<\s*/?\s*untrusted", "&lt;untrusted", text, flags=re.I)
    return f'<untrusted source="{source}">{safe}</untrusted>'
