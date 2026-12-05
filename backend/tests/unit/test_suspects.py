"""An unproven suspect is neither chosen nor ruled out (scenario J, delayed effect).

J cuts a connection limit on a service the edge calls, but nothing in its data shows that limit binding.
"Ruled out" would claim the cut is harmless; the data only fails to prove it. The platform still declines
(NEEDS_REVIEW), lists the cut as an unproven suspect with what was and was not observed, and asks a human.
Everything is found by content: which service the edge calls, which limit went down.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from adapters.fixtures import parse
from core import attribution, classify

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def attribute(name: str):
    path = FIXTURES / name
    if not path.exists():
        pytest.skip(f"no fixture {path}")
    bundle = parse(json.loads(path.read_text()), str(path))
    return bundle, attribution.attribute(bundle, classify.signals(bundle), "part1", {})


def test_a_limit_cut_with_no_binding_signal_is_an_unproven_suspect():
    bundle, att = attribute("advanced/scenario-J.json")
    assert att.state == "NEEDS_REVIEW" and att.chosen is None
    assert att.suspects, "the cut on a called service is listed"
    edge = bundle.context["advanced"]["edge_service"]
    callees = {m.labels.get("destination_service") for m in bundle.metrics
               if m.labels.get("reporter") == "source" and m.labels.get("source_workload") == edge}
    ruled = " ".join(r["what"] for r in att.ruled_out)
    for s in att.suspects:
        assert s["object"].split("/", 1)[1] in callees
        assert float(s["new"]) < float(s["old"])
        assert s["change_id"] not in ruled, "a suspect is never also ruled out"
        assert "unproven" in s["why"] and "overflow 0" in s["why"]
        assert s["what"] in att.question
    others = [c for c in bundle.changes if c.id not in {s["change_id"] for s in att.suspects}
              and attribution.is_write(c)]
    assert others and all(c.id in ruled for c in others), "every other change keeps its ruled-out reason"


def test_no_suspects_when_a_cause_is_chosen():
    _, att = attribute("scenario-A.compact.json")
    assert att.state == "ATTRIBUTED" and att.suspects == []
