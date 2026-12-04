"""Skills: the agent's runbooks (skills/<name>/SKILL.md), as plain dicts from the adapter.

Pure rules over the parsed front matter: which runbook covers a plan action, whether a tool is
listed by it (least privilege for the tool guardrail), and what is wrong with a runbook. A skill
never grants autonomy: levels live in config and the safety chain decides.
"""

from __future__ import annotations

REQUIRED = ("name", "description", "tools")


def problems(skills: list[dict], allowlist: set[str]) -> list[str]:
    """Missing fields, duplicate names, and tools that the config allowlist does not know."""
    out: list[str] = []
    seen: set[str] = set()
    for s in skills:
        name = s.get("name") or s.get("path") or "(unnamed)"
        out += [f"{name}: missing {f}" for f in REQUIRED if not s.get(f)]
        if name in seen:
            out.append(f"{name}: defined twice")
        seen.add(name)
        unknown = sorted(set(s.get("tools") or []) - allowlist)
        if unknown:
            out.append(f"{name}: tools not in the allowlist {unknown} (ignored)")
    return out


def _applies(skill: dict) -> dict:
    return skill.get("applies_to") or {}


def for_action(skills: list[dict], action: str, channel: str | None = None) -> dict | None:
    """The runbook that covers a plan action; a channel match wins over a runbook without channels."""
    matches = [s for s in skills if action in (_applies(s).get("actions") or [])]
    exact = [s for s in matches if channel and channel in (_applies(s).get("channels") or [])]
    open_ = [s for s in matches if not _applies(s).get("channels")]
    return (exact or open_ or [None])[0]


def for_tool(skills: list[dict], tool: str) -> dict | None:
    """The runbook a read or propose step runs under: the investigation phase first."""
    listing = [s for s in skills if tool in (s.get("tools") or [])]
    phase = [s for s in listing if _applies(s).get("phase")]
    return (phase or listing or [None])[0]


def allows(skill: dict | None, tool: str, allowlist: set[str]) -> bool:
    return skill is not None and tool in (skill.get("tools") or []) and tool in allowlist


def summary(skill: dict | None) -> dict | None:
    if skill is None:
        return None
    return {"name": skill.get("name"), "description": skill.get("description"), "path": skill.get("path"),
            "approvers": skill.get("approvers") or [], "verify": skill.get("verify") or []}
