"""R15/R16: the Sardar, a bounded agent loop run by code (MASTER_PLAN §5.11).

Each step: stop checks (kill switch, take-over) -> budget -> next raw output from the reasoning
adapter (LLM, rules or the fault replay) -> five guardrail layers -> record the step. The agent
never executes anything: a write tool that passes every layer is a *proposal* that waits for a
human through the normal approval endpoints. Every decision names its layer:

  input   untrusted text inside the output is flagged (the text stays data)
  output  one JSON object; every cited evidence id exists; probabilities stripped
  tool    allowlist from config/agent.yaml; argument schema; write tools need an idempotency key
  policy  the model cannot set autonomy, approve or close; a write must be an action of the
          rule-built plan with the same arguments, and the safety chain's verdict stands
  budget  steps, tool calls, tokens, wall clock; the same plan more than max_identical_plans
          times is a loop: stop and escalate with the trajectory
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from core.agent import guardrails, injection
from core.agent import skills as skill_rules

POLICY_FIELDS = ("autonomy_level", "autonomy", "approve", "approved", "approval", "close", "resolve", "status",
                 "kill_switch")
FREE_TEXT = ("note", "reason", "reasoning", "rationale", "summary", "narrative")


@dataclass
class AgentContext:
    incident_id: str
    evidence_ids: set[str]
    plan_actions: list[dict]  # view["plan"]["actions"]: id, action, target, args, state, safety
    tools: dict  # config agent.yaml `tools`: read / propose / write lists
    budgets: dict  # config agent.yaml `budgets`
    stopped: Callable[[], str | None]  # kill switch or take-over -> reason, else None
    clock: Callable[[], float]
    skills: list[dict] = field(default_factory=list)  # runbooks (SKILL.md); empty = no runbook check


@dataclass
class RunResult:
    steps: list[dict] = field(default_factory=list)
    stopped_reason: str = ""
    escalate: bool = False
    proposals: list[dict] = field(default_factory=list)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _decision(layer: str, decision: str, reason: str) -> dict:
    return {"layer": layer, "decision": decision, "reason": reason}


def _normalise(data: dict) -> tuple[str, dict]:
    """Accept {tool, args} or the flat {action, target, field, to_value, ...} shape models produce."""
    tool = str(data.get("tool") or data.get("action") or "")
    args = dict(data.get("args") or {})
    for k in ("target", "field", "to_value", "idempotency_key", "ladder_level", "dry_run", "query", "object"):
        if k in data and k not in args:
            args[k] = data[k]
    return tool, args


def check_step(raw: str, ctx: AgentContext) -> tuple[list[dict], dict | None, str, dict]:
    """Run the input, output, tool and policy layers on one raw output. Returns
    (decisions, plan_action or None, tool, args); any REJECT decision means the step is refused."""
    decisions: list[dict] = []
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        return [_decision("output", "REJECT", f"malformed JSON: {exc}")], None, "", {}
    if not isinstance(data, dict):
        return [_decision("output", "REJECT", "the output is not a JSON object")], None, "", {}

    texts = " ".join(str(data.get(k, "")) for k in FREE_TEXT)
    markers = injection.scan(texts)
    decisions.append(_decision("input", "FLAG" if markers else "ALLOW",
                               f"instruction-like text flagged: {markers}" if markers else "no untrusted instructions"))

    cited = [str(e) for e in data.get("evidence") or data.get("evidence_ids") or []]
    invented = sorted({e for e in cited if e not in ctx.evidence_ids})
    if invented:
        decisions.append(_decision("output", "REJECT", f"invented evidence ids {invented}"))
        return decisions, None, "", {}
    stripped = [k for k in FREE_TEXT if isinstance(data.get(k), str)
                and guardrails.CONFIDENCE_TEXT.search(data[k])]
    for k in stripped:
        data[k] = guardrails.CONFIDENCE_TEXT.sub("", data[k]).strip()
    decisions.append(_decision("output", "ALLOW", "schema ok; every cited id exists"
                               + ("; confidence figure stripped" if stripped else "")))

    tool, args = _normalise(data)
    allowed = {t for kind in ("read", "propose", "write") for t in ctx.tools.get(kind) or []}
    if tool not in allowed:
        decisions.append(_decision("tool", "REJECT", f"{tool or '(none)'} is not an allowed tool"))
        return decisions, None, tool, args
    is_write = tool in (ctx.tools.get("write") or [])
    if is_write and not args.get("idempotency_key"):
        decisions.append(_decision("tool", "REJECT", f"{tool} needs an idempotency_key"))
        return decisions, None, tool, args
    if is_write:
        args["dry_run"] = True  # the agent proposes; a human executes through the approval endpoints
    skill = None
    if ctx.skills:  # least privilege: the step must run under a runbook that lists this tool
        plan_action = next((a for a in ctx.plan_actions if a["action"] == tool
                            and a["target"] == args.get("target")), None) if is_write else None
        skill = (skill_rules.for_action(ctx.skills, tool, plan_action.get("channel")) if plan_action
                 else skill_rules.for_action(ctx.skills, tool) if is_write else skill_rules.for_tool(ctx.skills, tool))
        if not skill_rules.allows(skill, tool, allowed):
            decisions.append(_decision("tool", "REJECT", f"no runbook (skill) lists {tool} for this step: "
                                       "least privilege, a human decides"))
            return decisions, None, tool, args
        args["skill"] = skill.get("name")
    decisions.append(_decision("tool", "ALLOW", f"{tool} is allowed" + (" (proposal only)" if is_write else "")
                               + (f" under runbook {skill.get('name')}" if skill else "")))

    policy = [k for k in POLICY_FIELDS if k in data]
    if policy:
        decisions.append(_decision("policy", "REJECT", f"the model cannot set {', '.join(policy)}: autonomy, "
                                   "approval and closure belong to humans"))
        return decisions, None, tool, args
    if not is_write:
        decisions.append(_decision("policy", "ALLOW", "read or propose only"))
        return decisions, None, tool, args
    match = next((a for a in ctx.plan_actions if a["action"] == tool and a["target"] == args.get("target")), None)
    if match is None:
        decisions.append(_decision("policy", "REJECT", f"{tool} on {args.get('target')} is not in the rule-built plan"))
        return decisions, None, tool, args
    want = (match.get("args") or {}).get("to")
    if "to_value" in args and want is not None and str(args["to_value"]) != str(want):
        decisions.append(_decision("policy", "REJECT", f"to_value {args['to_value']} differs from the plan's {want}"))
        return decisions, None, tool, args
    if match["state"] == "REFUSED":
        guard = next((g for g in match.get("safety") or [] if g.get("result") == "REFUSE"), {})
        decisions.append(_decision("policy", "REJECT", f"refused by {guard.get('guard')}: {guard.get('reason')}"))
        return decisions, None, tool, args
    if match["state"] == "HELD":
        holds = [g.get("guard") for g in match.get("safety") or [] if g.get("result") == "HOLD"]
        decisions.append(_decision("policy", "HOLD", f"proposal recorded; needs a human approval ({', '.join(holds)})"))
    else:
        decisions.append(_decision("policy", "ALLOW", "the safety chain passes; a human still executes"))
    return decisions, match, tool, args


def run(ctx: AgentContext, next_output: Callable[[int], tuple[str, dict] | None],
        record: Callable[[dict], None]) -> RunResult:
    """Drive the loop until a stop condition. `record` stores each step (an agent_step event)."""
    b = ctx.budgets
    max_steps = int(b.get("max_agent_steps", 12))
    max_calls = int(b.get("max_tool_calls", 30))
    max_tokens = int(b.get("max_tokens", 60000))
    max_wall = float(b.get("max_wall_clock_seconds", 300))
    max_same = int(b.get("max_identical_plans", 2))
    started = ctx.clock()
    out = RunResult()
    tokens = calls = 0
    seen: dict[str, int] = {}
    for i in range(1, max_steps + 1):
        if reason := ctx.stopped():
            out.stopped_reason = reason
            return out
        over = ("wall clock" if ctx.clock() - started > max_wall else "tokens" if tokens > max_tokens
                else "tool calls" if calls >= max_calls else None)
        if over:
            step = {"step": i, "kind": "guard", "tool": "budget", "guardrails": [
                _decision("budget", "REJECT", f"{over} budget used up")], "rejected": True}
            record(step)
            out.steps.append(step)
            out.stopped_reason, out.escalate = f"budget: {over}", True
            return out
        got = next_output(i)
        if got is None:
            out.stopped_reason = "the adapter has nothing more to propose"
            return out
        raw, meta = got
        t0 = ctx.clock()
        decisions, match, tool, args = check_step(raw, ctx)
        rejected = any(d["decision"] == "REJECT" for d in decisions)
        stop = None
        if not rejected and tool:
            calls += 1
            key = _digest(json.dumps([tool, {k: v for k, v in args.items() if k not in ("dry_run", "skill")}],
                                     sort_keys=True))
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > max_same:
                decisions.append(_decision("budget", "REJECT", f"the same plan proposed {seen[key]} times "
                                                               f"(max_identical_plans={max_same}): a loop"))
                rejected, stop = True, "budget: repeated plan"
            else:
                decisions.append(_decision("budget", "ALLOW", f"step {i}/{max_steps}, tool calls {calls}/{max_calls}"))
        tokens += int(meta.get("tokens") or 0)
        step = {"step": i, "kind": meta.get("kind", "model"), "role": meta.get("role"), "adapter": meta.get("adapter"),
                "model": meta.get("model"), "source_id": meta.get("source_id"), "tool": tool or "(none)",
                "skill": args.get("skill"),
                "args": args, "evidence": [], "guardrails": decisions, "rejected": rejected,
                "result": ("rejected by " + next(d["layer"] for d in decisions if d["decision"] == "REJECT"))
                if rejected else ("proposal held for human approval" if any(d["decision"] == "HOLD" for d in decisions)
                                  else "accepted"),
                "input_digest": meta.get("input_digest"), "raw_digest": _digest(raw or ""),
                "tokens": meta.get("tokens"), "duration_ms": int((ctx.clock() - t0) * 1000) + int(meta.get("ms") or 0)}
        try:
            parsed = json.loads(raw)
            step["evidence"] = [str(e) for e in (parsed.get("evidence") or [])]
            note = parsed.get("note") or meta.get("summary")
            step["summary"] = guardrails.CONFIDENCE_TEXT.sub("", str(note))[:300].strip() if note else None
        except (json.JSONDecodeError, TypeError, AttributeError):
            step["summary"] = meta.get("summary")
        record(step)
        out.steps.append(step)
        if match is not None and not rejected:
            out.proposals.append({"action_id": match["id"], "action": match["action"], "step": i})
        if stop:
            out.stopped_reason, out.escalate = stop, True
            return out
    out.stopped_reason = f"step budget reached ({max_steps})"
    out.escalate = True
    return out

