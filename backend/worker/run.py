"""R17: the outbox worker, a separate process.  Run from backend/:  python -m worker.run [--once]

It claims queued actions from the shared store (lease-based, so a second worker or a restarted
one takes over a dead worker's claims), applies them through the Remediation adapter and
records the effect once. It writes a heartbeat every poll, which /readyz and /platform/status
read. Stopping it never loses work: actions wait in the outbox and run when it returns. Run the
API instances with DISPATCH_INLINE=0 so this process is the only dispatcher.
"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import time

from app import main  # the worker never serves HTTP, so the API's in-process dispatcher never starts here

_stop = False


def _halt(*_: object) -> None:
    global _stop
    _stop = True


def name() -> str:
    return f"worker@{os.environ.get('WORKER_ID') or socket.gethostname() + '-' + str(os.getpid())}"


def tick(worker: str) -> int:
    """One pass: dispatch what is queued and beat. Returns how many actions were applied."""
    applied = main.dispatch_pending(worker)
    main.housekeeping()  # approval timeouts escalate, never auto-approve
    return applied


def run(once: bool = False) -> None:
    worker = name()
    signal.signal(signal.SIGTERM, _halt)
    signal.signal(signal.SIGINT, _halt)
    print(f"{worker}: dispatching from {main.store.path}", flush=True)
    while not _stop:
        try:
            applied = tick(worker)
            if applied:
                print(f"{worker}: applied {applied} action(s)", flush=True)
        except Exception as exc:  # a transient store error must not kill the worker
            print(f"{worker}: pass failed: {exc}", flush=True)
        if once:
            return
        time.sleep(float(main.worker_cfg().get("poll_seconds", 1)))
    print(f"{worker}: stopped", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CHA-BAGAN OPS AI outbox worker")
    parser.add_argument("--once", action="store_true", help="one pass, then exit")
    run(parser.parse_args().once)
