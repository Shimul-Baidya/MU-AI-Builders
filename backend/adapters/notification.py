"""Notification port adapters. Selected by `ports.notification` in config/adapters.yaml.

`console` prints each new notice once per process, on the dispatcher (API or worker).
`in_app` prints nothing: the notices are read from GET /api/notifications.
Both are best effort and never stop the platform. No external channel (mail, chat) is wired.
"""

from __future__ import annotations

NAMES = ("console", "in_app")


class ConsoleNotification:
    name = "console"

    def __init__(self, write=None) -> None:
        self._write = write or (lambda line: print(line, flush=True))

    def send(self, notice: dict) -> None:
        try:
            self._write(f"notify: {notice['headline']} [{notice['incident_id']}] at {notice['ts']}")
        except Exception:  # noqa: BLE001 - a broken output must not break dispatching
            pass


class InAppNotification:
    name = "in_app"

    def send(self, notice: dict) -> None:
        return None


def build(selected: str | None) -> ConsoleNotification | InAppNotification:
    selected = selected or "console"
    if selected not in NAMES:
        raise ValueError(f"unknown notification adapter {selected!r}; use one of {NAMES}")
    return ConsoleNotification() if selected == "console" else InAppNotification()
