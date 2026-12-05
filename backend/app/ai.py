"""Wiring for the AI step (R7, R15, R16): .env settings, bulkhead, circuit breaker, guardrail, events.

The rules adapter always produces the incident view, so a GET never waits on a model and never
changes with the network. The LLM runs once in the background after a replay, and again on
POST /incidents/{id}/explain. Its answer is checked by core.agent.guardrails and stored as a
`reasoning_completed` event keyed by a hash of exactly what it was shown; the view shows it only
while that hash still matches (a config change makes it stale, labelled). Every failure is
recorded and answered with the rules output, labelled "rules (fallback: ...)". The model never
changes the attribution, the plan or the status: disagreement only requests a human review.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as PoolTimeout
from pathlib import Path

from adapters.reasoning import prompts
from adapters.reasoning.breaker import CircuitBreaker
from adapters.reasoning.llm import LlmClient, LlmError
from core import commands, lifecycle
from core.agent import guardrails

ACTOR, ROLE = "sardar", "agent"
AI_EVENTS = ("reasoning_completed", "guardrail_rejected", "reasoning_failed", "reasoning_skipped")


def load_env(path: Path, prefix: str = "LLM_") -> None:
    """Minimal .env reader for the model provider's settings only (KEY=VALUE lines starting with `prefix`).

    Other keys in .env (DATABASE_URL, ...) are for the container stack and are left alone, so the
    local database never moves. A variable that is already set always wins.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith(prefix) or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class Sardar:
    def __init__(self, get_store: Callable[[], object], load_config: Callable[[str], dict],
                 client_factory=LlmClient.from_env) -> None:
        self.get_store = get_store
        self.load_config = load_config
        self.client_factory = client_factory
        self.breaker = CircuitBreaker()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="llm")  # bulkhead: provider calls only
        self.jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llm-job")  # background explanations
        self._calls: deque[float] = deque()  # provider call times, for the per-minute budget
        self._calls_lock = threading.Lock()

    def _slot(self, wait_seconds: float) -> bool:
        """Take a provider call slot within reasoning.llm.max_calls_per_minute, waiting up to wait_seconds."""
        limit = int((self._cfg().get("llm") or {}).get("max_calls_per_minute", 5))
        deadline = time.monotonic() + wait_seconds
        while True:
            with self._calls_lock:
                now = time.monotonic()
                while self._calls and now - self._calls[0] >= 60:
                    self._calls.popleft()
                if len(self._calls) < limit:
                    self._calls.append(now)
                    return True
                retry_in = 60 - (now - self._calls[0])
            if time.monotonic() + retry_in > deadline:
                return False
            time.sleep(max(0.05, retry_in))

    # ---- configuration ----------------------------------------------------------------------
    def _cfg(self) -> dict:
        r = self.load_config("agent").get("reasoning") or {}
        b = r.get("breaker") or {}
        self.breaker.configure(b.get("failure_threshold", 3), b.get("reset_after_seconds", 60))
        return r

    def configured(self) -> str:
        return str(self._cfg().get("adapter", "rules"))

    def client(self) -> LlmClient | None:
        return self.client_factory(self._cfg().get("llm") or {})

    def status(self) -> dict:
        configured = self.configured()
        client = self.client() if configured == "llm" else None
        if configured != "llm":
            active = "rules"
        elif client is None:
            active = "rules (fallback: LLM not configured in .env)"
        elif not self.breaker.allow():
            active = "rules (fallback: circuit breaker open)"
        else:
            active = f"llm ({client.model})"
        return {"configured": configured, "active": active, "breaker": self.breaker.state,
                "breaker_detail": self.breaker.snapshot(), "model": client.model if client else None}

    # ---- one AI step --------------------------------------------------------------------------
    def explain(self, incident_id: str, view: dict, emergency_pattern: str | None, actor: str = ACTOR,
                wait_seconds: float = 0.0) -> dict:
        """Run the model on the incident, record the outcome, return the overlaid ai block."""
        if self.configured() != "llm":
            return view["attribution"]["ai"]
        client = self.client()
        if client is None:
            return self._label(view["attribution"]["ai"], "rules (fallback: LLM not configured in .env)")
        b = prompts.brief(view, emergency_pattern)
        msgs = prompts.messages(b)
        fh = prompts.facts_hash(msgs, client.model)
        base = {"facts_hash": fh, "model": client.model, "injection_markers": b["markers"], "requested_by": actor}
        if not self.breaker.allow():
            self._record(incident_id, "reasoning_skipped", {**base, "reason": "circuit breaker open",
                                                             "fallback": "rules"})
            return self.overlay(view, self.get_store().stream(incident_id), emergency_pattern)
        if not self._slot(wait_seconds):
            reason = "per-minute call budget used up (reasoning.llm.max_calls_per_minute)"
            self._record(incident_id, "reasoning_skipped", {**base, "reason": reason, "fallback": "rules"})
            return self.overlay(view, self.get_store().stream(incident_id), emergency_pattern)
        timeout = client.timeout * getattr(client, "attempts", 1) + 5
        try:
            text, meta = self.pool.submit(client.complete, msgs).result(timeout=timeout)
        except (LlmError, PoolTimeout, Exception) as exc:  # any failure falls back to rules, labelled
            reason = (str(exc) or type(exc).__name__) if not isinstance(exc, PoolTimeout) else f"timeout ({timeout}s)"
            self.breaker.failure(reason)
            self._record(incident_id, "reasoning_failed", {**base, "error": reason, "fallback": "rules",
                                                           "breaker": self.breaker.state})
            return self.overlay(view, self.get_store().stream(incident_id), emergency_pattern)
        candidates = {c["id"] for c in view.get("candidates") or []}
        messages = [(c.get("change") or {}).get("message") or "" for c in view.get("candidates") or []]
        verdict = guardrails.validate(text, candidates, set(view.get("evidence") or {}), messages)
        digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        if not verdict.ok:
            self.breaker.failure("output rejected by the guardrail")
            self._record(incident_id, "guardrail_rejected", {**base, "layer": "output", "reasons": verdict.rejections,
                                                             "flags": verdict.flags, "raw_digest": digest,
                                                             "raw_excerpt": text[:300], "fallback": "rules"})
            return self.overlay(view, self.get_store().stream(incident_id), emergency_pattern)
        self.breaker.success()
        out = verdict.output
        rules_ai = view["attribution"]["ai"]
        disagreements = []
        if out["chosen_candidate_id"] != view["attribution"].get("candidate_id"):
            disagreements.append({"field": "cause", "rules": view["attribution"].get("candidate_id"),
                                  "llm": out["chosen_candidate_id"]})
        if out["intent"] != rules_ai.get("intent"):
            disagreements.append({"field": "intent", "rules": rules_ai.get("intent"), "llm": out["intent"]})
        self._record(incident_id, "reasoning_completed",
                     {**base, "adapter": "llm", "output": out, "flags": verdict.flags, "raw_digest": digest,
                      "latency_ms": meta["latency_ms"], "tokens": meta["tokens"], "model_used": meta["model"],
                      "disagreements": disagreements})
        if disagreements:
            self._record(incident_id, "ai_disagreement",
                         {"facts_hash": fh, "disagreements": disagreements,
                          "resolution": "the rules' attribution and plan stand; a human review is requested"})
        cause = next((d for d in disagreements if d["field"] == "cause"), None)
        if cause:  # MASTER_PLAN §5.3 step 9: show both readings and set NEEDS_REVIEW (when the lifecycle allows it)
            status = lifecycle.fold(self.get_store().stream(incident_id))
            if status and commands.can_move(status, "NEEDS_REVIEW"):
                self._record(incident_id, "review_requested",
                             {"by": ACTOR, "reason": "the AI and the rules chose different causes; a human decides",
                              "rules": cause["rules"], "llm": cause["llm"],
                              "status": lifecycle.transition(status, "NEEDS_REVIEW")})
        return self.overlay(view, self.get_store().stream(incident_id), emergency_pattern)

    def schedule(self, incident_id: str, view_fn: Callable[[], tuple[dict, str | None]]) -> None:
        """After a replay: explain in the background so the replay answers at once."""
        if self.configured() != "llm" or self.client() is None:
            return

        def job() -> None:
            try:
                view, pattern = view_fn()
                done = [e for e in self.get_store().stream(incident_id) if e["type"] == "reasoning_completed"]
                if done and done[-1]["payload"].get("facts_hash") == self._hash(view, pattern):
                    return  # already explained for these exact facts
                self.explain(incident_id, view, pattern, wait_seconds=120)  # background work may queue
            except Exception:  # a background explanation never breaks the platform
                pass

        self.jobs.submit(job)

    def _hash(self, view: dict, pattern: str | None) -> str | None:
        client = self.client()
        return prompts.facts_hash(prompts.messages(prompts.brief(view, pattern)), client.model) if client else None

    # ---- the view ---------------------------------------------------------------------------
    def overlay(self, view: dict, events: list[dict], emergency_pattern: str | None) -> dict:
        """Put the stored AI answer on the view when it matches the current facts; label everything else."""
        rules_ai = view["attribution"]["ai"]
        ai_events = [e for e in events if e["type"] in AI_EVENTS]
        view["agent"]["steps"] = view["agent"].get("steps", 0) + len(ai_events)  # explain calls + agent steps
        rejected = [e for e in ai_events if e["type"] == "guardrail_rejected"]
        if rejected:
            view["agent"]["last_guardrail"] = "; ".join(rejected[-1]["payload"].get("reasons") or [])
        if self.configured() != "llm":
            return rules_ai
        client = self.client()
        if client is None:
            return self._label(rules_ai, "rules (fallback: LLM not configured in .env)")
        fh = prompts.facts_hash(prompts.messages(prompts.brief(view, emergency_pattern)), client.model)
        current = [e for e in ai_events if e["payload"].get("facts_hash") == fh]
        if not current:
            done = [e for e in ai_events if e["type"] == "reasoning_completed"]
            if done:
                stale = self._label(rules_ai, "rules (the AI answer is stale: the facts changed; "
                                              "POST /incidents/{id}/explain to refresh)")
                stale["stale_llm"] = {"narrative": done[-1]["payload"]["output"]["narrative"], "ts": done[-1]["ts"]}
                return stale
            return self._label(rules_ai, "rules (AI analysis pending)")
        completed = [e for e in current if e["type"] == "reasoning_completed"]
        last = completed[-1] if completed else current[-1]
        retry = current[-1] if completed and current[-1] is not last else None
        p = last["payload"]
        if last["type"] != "reasoning_completed":
            why = {"reasoning_failed": f"provider failed: {p.get('error')}",
                   "guardrail_rejected": "the model's answer was rejected by the output guardrail",
                   "reasoning_skipped": p.get("reason", "skipped")}[last["type"]]
            return self._label(rules_ai, f"rules (fallback: {why})")
        out = p["output"]
        ai = {"adapter": f"llm ({p.get('model_used') or p.get('model')})", "intent": out["intent"],
              "intent_quote": rules_ai.get("intent_quote"), "intent_words": out["intent_words"],
              "narrative": out["narrative"], "unknowns": out["unknowns"], "evidence_ids": out["evidence_ids"],
              "chosen_candidate_id": out["chosen_candidate_id"],
              "suspected_injection": bool(out["suspected_injection"] or p.get("injection_markers")),
              "injection_markers": p.get("injection_markers") or {}, "guardrail_flags": p.get("flags") or [],
              "disagreements": p.get("disagreements") or [], "review_requested": bool(p.get("disagreements")),
              "generated_at": last["ts"], "latency_ms": p.get("latency_ms"),
              "rules_baseline": {"intent": rules_ai.get("intent"), "narrative": rules_ai.get("narrative"),
                                 "unknowns": rules_ai.get("unknowns")}}
        if retry:  # the same facts were asked again and that attempt failed: keep the answer, say so
            ai["retry_failed"] = {"type": retry["type"], "ts": retry["ts"],
                                  "error": retry["payload"].get("error") or retry["payload"].get("reason")}
        view["attribution"]["ai"] = ai
        return ai

    @staticmethod
    def _label(rules_ai: dict, adapter: str) -> dict:
        rules_ai["adapter"] = adapter
        return rules_ai

    def _record(self, incident_id: str, type_: str, payload: dict) -> None:
        self.get_store().append(incident_id, type_, payload, ACTOR, ROLE)
