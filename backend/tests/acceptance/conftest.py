"""Shared fixtures: one platform per session, one replay per (fixture, reading)."""

from __future__ import annotations

from pathlib import Path

import pytest

from . import oracle, oracle_part2
from .driver import NotReady, make_platform, target
from .paths import cases_dir, fixture_file, fixtures_dir, not_ready, strict


def pytest_report_header(config) -> list[str]:
    who = target()
    lines = [(f"acceptance: target={who} fixtures={fixtures_dir()} cases={cases_dir()} "
              f"strict={'yes' if strict() else 'no'}")]
    if who == "selftest":
        lines.append("acceptance: SELFTEST run: the platform is an oracle stand-in, "
                     "NOT our product. Do not quote these results as evidence.")
    return lines


def ingested_nothing(view: dict) -> bool:
    """True if the platform took nothing from the fixture: it cannot read that format yet.

    Every advanced fixture holds 72 h of traffic and several changes, so a view with no
    requests, no candidates and no evidence means the data never got in.
    """
    raw = (view.get("indicator") or {}).get("raw") or {}
    return not raw.get("total") and not view.get("candidates") and not view.get("evidence")


class Replays:
    """Replays each fixture once per reading and caches the incident view (or the refusal)."""

    def __init__(self, platform) -> None:
        self.platform = platform
        self._seen: dict[tuple[str, str], dict | None | NotReady] = {}

    def doc(self, case: dict, reading: str) -> tuple[dict, Path]:
        path = fixture_file(case["fixture"], reading)
        if not path.exists():
            pytest.skip(f"no {reading} fixture {path}")
        return oracle.load(path), path

    def view(self, case: dict, reading: str) -> dict | None:
        key = (case["fixture"], reading)
        if key not in self._seen:
            doc, path = self.doc(case, reading)
            try:
                self._seen[key] = self.platform.replay(doc, path, reading)
            except NotReady as exc:
                self._seen[key] = exc
        return self._unwrap(key)

    def advanced(self, case: dict) -> tuple[dict, dict | None]:
        """A Part II case (fixtures/advanced): the fixture and the incident view, replayed once."""
        path = fixtures_dir() / case["fixture"]
        if not path.exists():
            pytest.skip(f"no fixture {path}")
        doc = oracle_part2.load(str(path))
        key = (case["fixture"], "")
        if key not in self._seen:
            try:
                view = self.platform.replay(doc, path, None)
                if view is not None and ingested_nothing(view):
                    view = NotReady(f"advanced fixtures are not read yet: replaying {case['fixture']} "
                                    "returns an incident with 0 requests, no candidates, no evidence")
                self._seen[key] = view
            except NotReady as exc:
                self._seen[key] = exc
        return doc, self._unwrap(key)

    def _unwrap(self, key: tuple[str, str]) -> dict | None:
        seen = self._seen[key]
        if isinstance(seen, NotReady):
            not_ready(str(seen))
        return seen  # type: ignore[return-value]


@pytest.fixture(scope="session")
def platform():
    try:
        p = make_platform()
    except NotReady as exc:
        not_ready(str(exc))
    yield p
    p.close()


@pytest.fixture(scope="session")
def replays(platform) -> Replays:
    return Replays(platform)
