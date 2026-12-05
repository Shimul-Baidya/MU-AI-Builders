"""Saga (R11, Section 19): ordered steps, each with a compensation run in reverse when a later step fails."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    name: str
    do: Callable[[], str | None]  # returns a reference for the record
    undo: Callable[[], None] | None = None


class SagaFailed(RuntimeError):
    def __init__(self, step: str, cause: Exception, records: list[dict]) -> None:
        super().__init__(f"saga step {step!r} failed: {cause}")
        self.step, self.records = step, records


def run_saga(steps: list[Step]) -> list[dict]:
    records: list[dict] = []
    done: list[Step] = []
    for step in steps:
        try:
            ref = step.do()
        except Exception as exc:
            records.append({"step": step.name, "state": "failed", "ref": str(exc)[:200]})
            for earlier in reversed(done):
                if earlier.undo is None:
                    continue
                try:
                    earlier.undo()
                    records.append({"step": earlier.name, "state": "compensated", "ref": None})
                except Exception as undo_error:  # noqa: BLE001 - keep compensating; a human sees the record
                    records.append({"step": earlier.name, "state": "compensation_failed",
                                    "ref": str(undo_error)[:200]})
            raise SagaFailed(step.name, exc, records) from exc
        done.append(step)
        records.append({"step": step.name, "state": "done", "ref": ref})
    return records
