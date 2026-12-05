"""R11: the revert goes through a real Git repository as a saga; failures compensate; replays change nothing."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from adapters.fixtures import FixtureSource
from adapters.remediation.git_pr import GitPrRemediation
from adapters.remediation.simulated_cluster import SimulatedCluster
from adapters.store.sqlite import SqliteStore
from core.saga import SagaFailed, Step, run_saga

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def test_compensations_run_in_reverse():
    undone: list[str] = []

    def boom():
        raise RuntimeError("CI failed")

    steps = [Step("a", lambda: "1", lambda: undone.append("a")), Step("b", lambda: "2", lambda: undone.append("b")),
             Step("c", boom)]
    with pytest.raises(SagaFailed) as failure:
        run_saga(steps)
    assert undone == ["b", "a"]
    assert [r["state"] for r in failure.value.records] == ["done", "done", "failed", "compensated", "compensated"]


def setup(tmp_path):
    bundle, _ = FixtureSource(FIXTURES).load("A", "part1")
    store = SqliteStore(tmp_path / "s.db")
    adapter = GitPrRemediation(SimulatedCluster(store), tmp_path / "infra-mesh")
    change = next(c for c in bundle.changes if c.field and c.previous_value)
    action = {"action": "open_revert_pr", "target": change.object_ref, "idempotency_key": "k1",
              "args": {"field": change.field, "to": change.previous_value},
              "approval": {"actor": "sre", "role": "sre-oncall"}}
    return bundle, adapter, action


def merges(repo: Path) -> int:
    out = subprocess.run(["git", "-C", str(repo), "log", "main", "--merges", "--oneline"], capture_output=True,
                         text=True, check=True).stdout
    return len(out.splitlines())


def test_revert_is_merged_once_even_when_redelivered(tmp_path):
    bundle, adapter, action = setup(tmp_path)
    first = adapter.apply("INC-1", bundle, action)
    assert [s["step"] for s in first["steps"]] == ["pr_opened", "ci_passed", "approved", "merged", "synced"]
    assert first["after"][action["args"]["field"]] == action["args"]["to"]
    adapter.apply("INC-1", bundle, action)
    assert merges(adapter.repo) == 1


def test_hostile_object_names_stay_inside_the_repository():
    path = GitPrRemediation.file_for("../../etc", "Kind/../../passwd")
    assert ".." not in path and path.startswith("mesh/")
