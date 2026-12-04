# ADR-004: Event sourcing and a transactional outbox on SQLite in WAL mode

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-04 |
| Drafted by | Nabin (T1-N1) |
| Requirements | Section 9 (history), R5 (idempotency), R13, **R17** (shared store), 14A (nothing lost), 14C (fail-closed), 14D (one effect, two records) |

## Context

- **History is evidence.** Section 9 requires an append-only history: who did what, in which role, when, with before and after values. Reopening an incident must preserve the earlier closure. Agent trajectories must be replayable.
- **Idempotency (R5, 14D).** Two identical submissions with the same idempotency key must produce one effect and two records, even when they arrive at the same moment.
- **Two API instances and a worker (R17, 14A).** Any instance must serve any request. Remediation must not run inline in a request handler. An interrupted action must not apply its side effect twice.
- **Restart loses nothing (14A)**, including the error budget already consumed.
- **Fail-closed (14C).** If the platform cannot write its state and audit trail, it must refuse to act.
- **Constraints.** One night, four laptops, 8 GB of RAM on some of them, and judges who must run it from the README.

## Decision

1. **One shared SQLite database file** for both API instances and the worker:
   - WAL mode, so readers never block the single writer;
   - a 10-second busy timeout, short transactions, and `BEGIN IMMEDIATE` for writes;
   - one retry on `database is locked`.
2. **Event store.** `events(seq, stream_id, type, payload, actor, role, ts)` is append-only, with `ts` in UTC. Incidents, plans, actions and agent runs are streams. Nothing is updated or deleted: database triggers refuse any `UPDATE` or `DELETE` on `events`, so even a bug cannot rewrite history. Ingested observations are stored as the exact bytes received and cannot be updated either, so every view can be recomputed from them.
3. **Projections (CQRS).** Read models such as `incident_view` are folds over the events. They can be dropped and rebuilt at any time; `POST /admin/rebuild-projections` proves it.
4. **Transactional outbox.** A command that should cause a side effect writes its event **and** an `outbox` row in the **same transaction**. The worker claims outbox rows, calls the adapter, and appends the result event (`action_executed` with before and after values). Dispatch is at least once, so every `Remediation.execute` is idempotent on the command's key.
5. **Idempotency table.** `INSERT OR IGNORE` on `idempotency(key)` picks the winner between concurrent submissions. A replay returns the stored result, appends `action_replayed`, and applies nothing. The key is checked **before** state preconditions, so a replay after the incident has moved on still returns the original 200.
6. **Fail-closed.** If the store or audit log cannot be written, execution is refused. Analysis continues in a clearly labelled read-only mode. `/api/readyz` reports "DB writable" so the balancer and the UI can see it.
7. **One host, one volume.** WAL relies on shared memory between processes, so all three processes must share one filesystem on one machine:
   - on a laptop, `data/platform.db`;
   - in `stack/compose.platform.yml`, the named volume `platform-data`, never a network filesystem.
   The `AuditStore` port keeps Postgres open as a later swap.

### Built so far (4 Dec, `main` `bdbbdf2`)

| Part | Status |
|---|---|
| One SQLite file in WAL mode, path from `DATABASE_URL` or `DB_PATH` | built (`backend/adapters/store/sqlite.py`) |
| Append-only `events`, enforced by triggers; immutable `observation_sets` | built |
| Recompute from stored observations when config changes | built (`backend/app/main.py`) |
| Outbox, idempotency table, `action_replayed`; `BEGIN IMMEDIATE` transactions | built. Checked across two API instances and a separate worker in the R17 kill tests (`docs/EVIDENCE.md` EV-12) |
| Separate worker process with a 30 s claim lease | built (`backend/worker/run.py`). Killing it leaves actions queued; on restart each runs once (EV-12). The lease takeover has a unit test (`backend/tests/unit/test_worker.py`) |
| Worker heartbeat and "store writable" in `/api/readyz`; `worker_stalled` alert | built. Readiness goes `degraded`, not unready, when the worker is stale, so the balancer keeps both instances |
| Retry on `database is locked` | built (PR #61): WAL setup and the schema step are retried when processes start together on a new database (`backend/tests/unit/test_store_resilience.py`) |
| Fail-closed refusal of actions when the store cannot be written | built (PR #61): the write is refused with 503 `STORE_UNAVAILABLE`, and nothing is executed or queued (same test file) |
| Stored projections and `POST /admin/rebuild-projections` | not built. The incident view is computed on each read from stored observations and events. The replay test is T4-S4 |

## Consequences

**Good**
- Nothing to install or operate. The whole state is one file, easy to reset for a clean demo.
- A full audit trail and replayable trajectories come for free from the event stream.
- Any API instance can serve any request, because keys and the outbox are shared. Killing one instance loses nothing (R17 demo).
- Rebuilding projections from events doubles as a replay test.

**Costs**
- SQLite allows one writer at a time. That is fine for a handful of incidents and a few operators, not for production fan-in.
- Every process must be on the same machine. Scaling out needs the Postgres adapter.
- At-least-once dispatch puts the burden on adapters to be idempotent. The `Remediation` port contract says so, and contract tests check it.
- Changing an event's shape later needs upcasting, because old events are never rewritten.

## Alternatives considered

| Option | Why not |
|---|---|
| Postgres (with LISTEN/NOTIFY) | A better long-term choice, but one more service to run on every laptop and in the README. The `AuditStore` port keeps it open. |
| Redis or Kafka queue next to a database | The dual-write problem: the state change and the message can disagree after a crash, which is exactly what the outbox avoids. It also means more containers and RAM. |
| In-memory state | Restart loses incidents and the budget consumed (fails 14A), and two instances cannot share it (fails R17). |
| Ordinary CRUD tables updated in place | Loses history and lets a bug rewrite the past. Section 9 forbids it. |

## How we check it

- **Double submit:** the same action twice with the same key gives one `action_executed` and one `action_replayed` (**exists** on `backend`: `backend/tests/unit/test_commands.py`, `backend/tests/acceptance/test_chain.py`).
- **Closure without verification:** 409 `VERIFICATION_REQUIRED` and a `closure_refused` event (**built**, PR #56: `backend/tests/unit/test_commands.py`, `backend/tests/acceptance/test_chain.py`).
- **Replay test:** rebuilding projections from events gives the same incident view (planned, T4-S4).
- **Restart:** stop everything, start again, and the incident and budget are still there (**exists**: `docs/EVIDENCE.md` EV-07).
- **R17 kill test:** kill API instance 1 mid-incident. The UI keeps working through instance 2, and a replayed action is applied once. Run with `scripts/kill_one_api.sh` (**done** 4 Dec, 22:44 BST on `b5bd88f`: 20/20 requests ok; replay applied once; `docs/EVIDENCE.md` EV-12).
- **Chaos:** kill the worker mid-incident; queued work resumes when it returns, with nothing lost or duplicated (**done by hand** 4 Dec, 22:46 BST, EV-12; the automated chaos test is T4-S4).
