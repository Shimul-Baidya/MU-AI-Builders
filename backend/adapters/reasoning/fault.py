"""Scenario R (Section 20): replay recorded faulty model outputs through the agent loop.

The outputs come from a fixture file (fixtures/agentic/llm-faults.json); nothing about them is
hard-coded here. Each raw string reaches the guardrails exactly as a model would have sent it.
"""

from __future__ import annotations

import json
from pathlib import Path


class FaultReplay:
    name = "fault"

    def __init__(self, path: Path):
        self.path = path

    def outputs(self, view: dict) -> list[tuple[str, dict]]:
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        return [(str(o.get("raw", "")), {"adapter": self.name, "kind": "model", "role": "replay",
                                         "source_id": o.get("id"), "fault": o.get("fault")})
                for o in doc.get("outputs") or []]
