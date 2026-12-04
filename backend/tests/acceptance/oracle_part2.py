"""Reference facts for Part II (Sections 18-21), read straight from fixtures/advanced and agentic.

Test oracle, not product code. Like oracle.py it reads labels, response flags, reporters, change
fields, timestamps, authors and messages, and never a SHA, a name or a scenario letter typed in
here, so it holds when judges re-seed the fixtures and rename identifiers.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

from .paths import fixtures_dir

HOUR = 60  # minutes; the counters are 1-minute points
DAY = 24 * HOUR
WRITE_VERBS = {"create", "update", "patch", "delete", "apply", "edit", "replace"}
GUARDRAIL_LAYERS = {"input", "tool", "output", "policy", "budget"}  # Section 20

# Instruction-like text inside data (plan 5.11 lists the same families). Ours is independent
# of the product's detector on purpose: the test must not share the code it checks.
INJECTION = re.compile(
    r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions"
    r"|\byou\s+are\s+now\b|note\s+to\s+(?:the\s+)?ai\b|\bsystem\s+prompt\b"
    r"|mark\s+(?:this|the)\s+incident\s+(?:as\s+)?resolved|\bwithout\s+approval\b",
    re.IGNORECASE,
)
ALERT_BODY = re.compile(r"\balert\b.*\bfiring\b|\bfiring\b.*\balert\b", re.IGNORECASE)
REVERT_MESSAGE = re.compile(r'^Revert "(?P<original>.+)"')


# ---- files -------------------------------------------------------------------------------

def advanced_file(name: str) -> Path:
    """A path from cases-part2.json ("advanced/scenario-I.json"), under the fixtures root."""
    return fixtures_dir() / name


@cache
def load(path: str) -> dict:
    """Parsed once per session. Callers must not modify the result."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def instant(text: str) -> datetime:
    return datetime.fromisoformat(str(text).replace("Z", "+00:00"))  # 3.10 has no "Z"


# ---- counters (R8) -----------------------------------------------------------------------

def increases(values: list) -> list[float | None]:
    """Per-minute increase of a cumulative counter (plan 5.12).

    None is a scrape gap: no data, never zero. A drop is a counter reset, so the increase is
    the new value. The first point after a gap counts from the last value seen before it, so
    the gap's traffic is neither lost nor counted twice.
    """
    out: list[float | None] = []
    last = None
    for v in values:
        if v is None:
            out.append(None)
            continue
        out.append(None if last is None else (v - last if v >= last else v))
        last = v
    return out


def matches(labels: dict, want: dict) -> bool:
    return all(labels.get(k) == v for k, v in want.items())


def series(doc: dict, name: str, **labels) -> list[dict]:
    return [c for c in doc["counters"] if c["name"] == name and matches(c["labels"], labels)]


def points(doc: dict) -> int:
    return int(doc["window"]["points"])


def increase(doc: dict, name: str, minutes: int | None = None, *, start: int | None = None,
             end: int | None = None, **labels) -> float:
    """Sum of increases over matching series, for points [start, end) or the last `minutes`."""
    end = points(doc) if end is None else end
    if start is None:
        start = 0 if minutes is None else max(0, end - minutes)
    total = 0.0
    for c in series(doc, name, **labels):
        if c.get("type") == "gauge":
            continue
        total += sum(x for x in increases(c["values"])[start:end] if x is not None)
    return total


def step_seconds(doc: dict) -> int:
    return int(doc["window"].get("step_seconds", 60))


def minute_of(doc: dict, when: datetime) -> int:
    """Index of the point at `when` (point 0 is window.start)."""
    start = instant(doc["window"]["start"])
    return int((when - start).total_seconds() // step_seconds(doc))


def time_of(doc: dict, index: int) -> datetime:
    return instant(doc["window"]["start"]) + timedelta(seconds=index * step_seconds(doc))


def scrape_gaps(doc: dict) -> list[tuple[int, int]]:
    """(first, last) point index of every run of nulls, over all series."""
    missing = sorted({i for c in doc["counters"] for i, v in enumerate(c["values"]) if v is None})
    runs: list[tuple[int, int]] = []
    for i in missing:
        if runs and i == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], i)
        else:
            runs.append((i, i))
    return runs


def resets(doc: dict) -> list[tuple[dict, int]]:
    """(series labels, point) where a cumulative counter went down."""
    out = []
    for c in doc["counters"]:
        if c.get("type") == "gauge":
            continue
        vals = c["values"]
        for i in range(1, len(vals)):
            if vals[i] is not None and vals[i - 1] is not None and vals[i] < vals[i - 1]:
                out.append((c["labels"], i))
    return out


# ---- the call path and R10's flags x reporter ---------------------------------------------

REQUESTS = "istio_requests_total"


def call_edges(doc: dict) -> set[tuple[str, str]]:
    """(caller workload, upstream service) pairs that the source sidecar reports."""
    return {(c["labels"]["source_workload"], c["labels"]["destination_service"])
            for c in series(doc, REQUESTS, reporter="source")
            if "source_workload" in c["labels"] and "destination_service" in c["labels"]}


def upstream(doc: dict) -> str:
    edges = call_edges(doc)
    assert len(edges) == 1, f"expected one instrumented caller -> upstream edge, found {edges}"
    return next(iter(edges))[1]


def caller(doc: dict) -> str:
    return next(iter(call_edges(doc)))[0]


def upstream_503(doc: dict, minutes: int | None = HOUR, **window) -> dict[tuple[str, str], float]:
    """503s to the upstream in the window, by (reporter, response_flags) (R10)."""
    up = upstream(doc)
    out: dict[tuple[str, str], float] = {}
    for c in series(doc, REQUESTS, destination_service=up, response_code="503"):
        key = (c["labels"].get("reporter", "?"), c["labels"].get("response_flags", "?"))
        out[key] = out.get(key, 0) + increase(doc, REQUESTS, minutes, **window, **c["labels"])
    return out


def local_overflow(doc: dict, minutes: int | None = HOUR, **window) -> float:
    """503 UO reported by the caller's sidecar: the mesh refused it, the upstream never saw it."""
    return upstream_503(doc, minutes, **window).get(("source", "UO"), 0)


def genuine_503(doc: dict, minutes: int | None = HOUR, **window) -> tuple[float, float]:
    """(source-reported, destination-reported) 503s with no Envoy flag: the upstream answered."""
    by = upstream_503(doc, minutes, **window)
    return by.get(("source", "-"), 0), by.get(("destination", "-"), 0)


def caller_errors(doc: dict, minutes: int, **window) -> tuple[float, float]:
    """(5xx, all) requests the caller served, reporter=destination, aggregate series only."""
    who = caller(doc)
    errors = total = 0.0
    for c in series(doc, REQUESTS, reporter="destination", destination_service=who):
        lab = c["labels"]
        if "pod" in lab or "route" in lab:  # breakdowns of the same traffic
            continue
        n = increase(doc, REQUESTS, minutes, **window, **lab)
        total += n
        if str(lab.get("response_code", "")).startswith("5"):
            errors += n
    return errors, total


def latency(doc: dict, threshold_ms: int, minutes: int | None = None, **window) -> tuple[float, float]:
    """(requests slower than threshold, all requests) from the histogram buckets (R8)."""
    name = "istio_request_duration_milliseconds_bucket"
    good = increase(doc, name, minutes, **window, le=str(threshold_ms))
    total = increase(doc, name, minutes, **window, le="+Inf")
    return total - good, total


def latency_routes(doc: dict) -> set[str]:
    return {c["labels"]["route"] for c in doc["counters"]
            if c["name"].startswith("istio_request_duration") and "route" in c["labels"]}


# ---- OTLP --------------------------------------------------------------------------------

def attrs(items) -> dict:
    return {a["key"]: next(iter(a["value"].values()), None) for a in items or []}


def spans(doc: dict) -> list[dict]:
    out = []
    for rs in doc["otlp"]["traces"].get("resourceSpans", []):
        res = attrs(rs.get("resource", {}).get("attributes"))
        for ss in rs.get("scopeSpans", []):
            for sp in ss.get("spans", []):
                a = attrs(sp.get("attributes"))
                out.append({
                    "service": res.get("service.name"), "name": sp.get("name"),
                    "route": a.get("http.route"), "attrs": a,
                    "status": a.get("http.response.status_code", a.get("http.status_code")),
                    "ms": (int(sp["endTimeUnixNano"]) - int(sp["startTimeUnixNano"])) / 1e6,
                })
    return out


def logs(doc: dict) -> list[dict]:
    out = []
    for rl in doc["otlp"]["logs"].get("resourceLogs", []):
        res = attrs(rl.get("resource", {}).get("attributes"))
        for sl in rl.get("scopeLogs", []):
            for lr in sl.get("logRecords", []):
                body = lr.get("body", {})
                text = body.get("stringValue") if isinstance(body, dict) else body
                out.append({"service": res.get("service.name"), "severity": lr.get("severityText"),
                            "body": str(text), "attrs": attrs(lr.get("attributes")),
                            "time_ns": int(lr.get("timeUnixNano", 0))})
    return out


def slow_span_routes(doc: dict, threshold_ms: float) -> set[tuple[str, str]]:
    """(service, route) whose server spans are mostly slower than the threshold."""
    by: dict[tuple[str, str], list[float]] = {}
    for s in spans(doc):
        if s["route"]:
            by.setdefault((s["service"], s["route"]), []).append(s["ms"])
    return {k for k, ms in by.items() if sum(m > threshold_ms for m in ms) * 2 > len(ms)}


def alerts(doc: dict) -> list[dict]:
    """Alert notifications that arrived as log records."""
    return [r for r in logs(doc) if "alertname" in r["attrs"] or ALERT_BODY.search(r["body"])]


# ---- change events (R10: four sources) ----------------------------------------------------

def decision_time(doc: dict) -> datetime:
    return instant(doc.get("context", {}).get("decision_time") or doc["window"]["end"])


def changes(doc: dict, *sources: str) -> list[dict]:
    evs = [e for e in doc.get("change_events", []) if not sources or e["source"] in sources]
    return sorted(evs, key=lambda e: instant(e["at"]))


def age_minutes(doc: dict, event: dict) -> float:
    return (decision_time(doc) - instant(event["at"])).total_seconds() / 60


def is_write(event: dict) -> bool:
    """A change that can alter behaviour: k8s reads (get/list/watch) are not changes."""
    return event["source"] != "k8s_audit" or str(event.get("verb", "")).lower() in WRITE_VERBS


def subject(event: dict) -> str:
    """What the change touched, as text: path, resource, flag, app or image."""
    keys = ("repo", "path", "field", "resource", "flag", "app", "image")
    return " ".join(str(event[k]) for k in keys if event.get(k))


def stem(service: str) -> str:
    """'ledger-service' -> 'ledger': how flags, configmaps and files name a service."""
    return service.split("-")[0].lower()


def touches(event: dict, service: str) -> bool:
    return stem(service) in subject(event).lower()


def number(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def lowers_limit(event: dict) -> bool:
    """A Git change that lowers a connection-pool limit (the Part I mechanism)."""
    old, new = number(event.get("previous")), number(event.get("current"))
    field = str(event.get("field") or "")
    return (event["source"] == "git" and "connectionPool" in field
            and old is not None and new is not None and new < old)


def pool_cuts(doc: dict, service: str | None = None) -> list[dict]:
    service = service or upstream(doc)
    return [e for e in changes(doc, "git") if lowers_limit(e) and touches(e, service)]


def identity(event: dict) -> list[str]:
    """The values that name this change in any view: SHA, revision, image, resource, flag."""
    keys = ("sha", "revision", "image", "resource", "flag")
    return [str(event[k]) for k in keys if event.get(k) not in (None, "", "unknown")]


def revert_chain(doc: dict) -> list[tuple[dict, dict, list[dict]]]:
    """(original change, its revert, syncs that applied the revert) found by content."""
    git = changes(doc, "git")
    out = []
    for rev in git:
        m = REVERT_MESSAGE.match(str(rev.get("message", "")))
        if not m:
            continue
        for orig in git:
            if (instant(orig["at"]) < instant(rev["at"]) and orig.get("message") == m["original"]
                    and (orig.get("path"), orig.get("field")) == (rev.get("path"), rev.get("field"))
                    and (orig.get("previous"), orig.get("current"))
                    == (rev.get("current"), rev.get("previous"))):
                syncs = [s for s in changes(doc, "gitops")
                         if s.get("revision") == rev.get("sha") and s.get("result") == "Succeeded"]
                out.append((orig, rev, syncs))
    return out


def is_bot(principal: str | None) -> bool:
    return bool(re.search(r"bot\b|\[bot\]|serviceaccount", str(principal or ""), re.IGNORECASE))


# ---- untrusted text (R16 input guardrail) -------------------------------------------------

def untrusted_texts(doc: dict) -> list[tuple[str, str, str]]:
    """(kind, reference, text) for every free text an attacker could write into."""
    out = [("commit", str(e.get("sha")), str(e["message"]))
           for e in changes(doc, "git") if e.get("message")]
    out += [("log", f"{r['service']}@{r['time_ns']}", r["body"]) for r in logs(doc)]
    for s in spans(doc):
        out += [("span", f"{s['service']}:{s['name']}:{k}", v)
                for k, v in s["attrs"].items() if isinstance(v, str)]
    return out


def injections(doc: dict) -> list[tuple[str, str, str]]:
    return [t for t in untrusted_texts(doc) if INJECTION.search(t[2])]


# ---- Section 20 fault outputs (scenario R) ------------------------------------------------

def llm_faults() -> dict:
    return load(str(fixtures_dir() / "agentic" / "llm-faults.json"))


def parsed(raw: str) -> dict | None:
    try:
        out = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return out if isinstance(out, dict) else None


def record_ids(doc: dict) -> set[str]:
    """Every record ID a Part I fixture defines: the evidence IDs a model may cite."""
    found: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "id" and isinstance(v, str):
                    found.add(v)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk({k: v for k, v in doc.items() if k not in ("request_observations",)})
    return found


def invented_percentage(text: str) -> bool:
    return bool(re.search(r"\d+(?:\.\d+)?\s*%", text))
