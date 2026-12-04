"""Exclusion rules as composable Specifications built from config (R1, Section 19).

config/slo.yaml:
    - id: canary-route
      enabled: true
      match: { is_canary: true }              # field equality
      metric_match: { rollout: canary }       # the same exclusion on the metric path (A.3)
    - id: retried-attempt
      match: { attempt_number_gt: 1 }         # suffix operators: _gt _gte _lt _lte _ne _in
Composition: { all: [...] }, { any: [...] }, { not: {...} }.
"""

from __future__ import annotations

import operator
from collections.abc import Callable
from dataclasses import dataclass, fields
from typing import Any

from core.model import RequestObs

FIELDS = {f.name for f in fields(RequestObs)}
OPS: dict[str, tuple[Callable[[Any, Any], bool], str]] = {
    "gt": (operator.gt, ">"),
    "gte": (operator.ge, ">="),
    "lt": (operator.lt, "<"),
    "lte": (operator.le, "<="),
    "ne": (operator.ne, "!="),
    "in": (lambda a, b: a in b, "in"),
}


class ConfigError(ValueError):
    """Configuration that cannot be turned into a rule. The message names the bad key."""


class Spec:
    def matches(self, req: RequestObs) -> bool:  # pragma: no cover - interface
        raise NotImplementedError

    def describe(self) -> str:  # pragma: no cover - interface
        raise NotImplementedError


@dataclass(frozen=True)
class FieldSpec(Spec):
    field: str
    op: str
    value: Any

    def matches(self, req: RequestObs) -> bool:
        return OPS[self.op][0](getattr(req, self.field), self.value) if self.op != "eq" else (
            getattr(req, self.field) == self.value)

    def describe(self) -> str:
        if self.op == "eq":
            return self.field if self.value is True else f"{self.field} = {self.value}"
        return f"{self.field} {OPS[self.op][1]} {self.value}"


@dataclass(frozen=True)
class AllSpec(Spec):
    parts: tuple[Spec, ...]

    def matches(self, req: RequestObs) -> bool:
        return all(p.matches(req) for p in self.parts)

    def describe(self) -> str:
        return " and ".join(p.describe() for p in self.parts)


@dataclass(frozen=True)
class AnySpec(Spec):
    parts: tuple[Spec, ...]

    def matches(self, req: RequestObs) -> bool:
        return any(p.matches(req) for p in self.parts)

    def describe(self) -> str:
        return "(" + " or ".join(p.describe() for p in self.parts) + ")"


@dataclass(frozen=True)
class NotSpec(Spec):
    part: Spec

    def matches(self, req: RequestObs) -> bool:
        return not self.part.matches(req)

    def describe(self) -> str:
        return f"not ({self.part.describe()})"


def build_spec(match: Any, where: str = "match") -> Spec:
    if not isinstance(match, dict) or not match:
        raise ConfigError(f"{where}: expected a non-empty mapping")
    parts: list[Spec] = []
    for key, value in match.items():
        if key == "all":
            parts.append(AllSpec(tuple(build_spec(v, f"{where}.all") for v in value)))
        elif key == "any":
            parts.append(AnySpec(tuple(build_spec(v, f"{where}.any") for v in value)))
        elif key == "not":
            parts.append(NotSpec(build_spec(value, f"{where}.not")))
        else:
            name, op = key, "eq"
            base, _, suffix = key.rpartition("_")
            if suffix in OPS and base in FIELDS:
                name, op = base, suffix
            if name not in FIELDS:
                raise ConfigError(f"{where}: unknown request field {key!r}; known: {sorted(FIELDS)}")
            parts.append(FieldSpec(name, op, value))
    return parts[0] if len(parts) == 1 else AllSpec(tuple(parts))


@dataclass(frozen=True)
class ExclusionRule:
    id: str
    enabled: bool
    spec: Spec
    metric_match: dict[str, str] | None = None

    def matches(self, req: RequestObs) -> bool:
        return self.spec.matches(req)

    def explain(self, removed: int) -> str:
        return f"removed {removed:,} requests: {self.spec.describe()}"


def rules_from_config(items: list[dict]) -> list[ExclusionRule]:
    rules, seen = [], set()
    for i, item in enumerate(items or []):
        rid = item.get("id")
        if not rid:
            raise ConfigError(f"exclusions[{i}]: missing id")
        if rid in seen:
            raise ConfigError(f"exclusions[{i}]: duplicate id {rid!r}")
        seen.add(rid)
        mm = item.get("metric_match")
        rules.append(ExclusionRule(
            id=rid,
            enabled=bool(item.get("enabled", True)),
            spec=build_spec(item.get("match"), f"exclusions[{rid}].match"),
            metric_match={str(k): str(v) for k, v in mm.items()} if mm else None,
        ))
    return rules
