"""AuditStore adapter on SQLite (WAL): observation sets, incidents and an append-only event log.

Events are never updated or deleted: triggers make the database itself refuse it, so history
(timestamps, prior resolutions, operator decisions) cannot be rewritten even by a bug.
Observations are stored as the exact bytes ingested, so any view can be recomputed from them
when the configuration changes (no re-ingest). Timestamps are stored in UTC.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS observation_sets (
    id TEXT PRIMARY KEY, scenario TEXT NOT NULL, reading TEXT NOT NULL, source TEXT NOT NULL,
    sha256 TEXT NOT NULL, raw BLOB NOT NULL, created_at TEXT NOT NULL,
    UNIQUE (sha256, reading)
);
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY, observation_set_id TEXT NOT NULL REFERENCES observation_sets(id),
    scenario TEXT NOT NULL, reading TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, stream_id TEXT NOT NULL, type TEXT NOT NULL,
    payload TEXT NOT NULL, actor TEXT NOT NULL, role TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_stream ON events (stream_id, seq);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
    BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
    BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS observations_no_update BEFORE UPDATE ON observation_sets
    BEGIN SELECT RAISE(ABORT, 'observations are immutable'); END;
CREATE TABLE IF NOT EXISTS idempotency (
    key TEXT PRIMARY KEY, incident_id TEXT NOT NULL, request_hash TEXT NOT NULL, result TEXT NOT NULL,
    first_ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL, topic TEXT NOT NULL, payload TEXT NOT NULL,
    created_ts TEXT NOT NULL, claimed_by TEXT, dispatched_ts TEXT, attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
CREATE TABLE IF NOT EXISTS sim_objects (
    incident_id TEXT NOT NULL, object_ref TEXT NOT NULL, field TEXT NOT NULL, value TEXT,
    version INTEGER NOT NULL, updated_ts TEXT NOT NULL, PRIMARY KEY (incident_id, object_ref, field)
);
CREATE TABLE IF NOT EXISTS heartbeat (component TEXT PRIMARY KEY, ts TEXT NOT NULL);
"""


class StoreUnavailable(Exception):
    """The shared store cannot be written (locked past the timeout, read-only, disk full, I/O error).

    Fail-closed (Section 14C): the caller refuses the request; nothing is executed or queued,
    because a decision that cannot be recorded must not be acted on.
    """


def _busy(exc: sqlite3.OperationalError) -> bool:
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


def _retry_busy(fn, deadline_seconds: float):
    """Retry a statement that SQLite refuses with SQLITE_BUSY *without* calling the busy handler.

    Changing the journal mode of a brand-new database (and upgrading a read lock to a write lock)
    can fail at once when another process does the same at the same moment, e.g. two API
    instances and the worker starting together on an empty volume.
    """
    delay, start = 0.02, time.monotonic()
    while True:
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            if not _busy(exc) or time.monotonic() - start > deadline_seconds:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.5)


def _writes(fn):
    """A write that fails at the database becomes StoreUnavailable, which the API refuses with 503."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        try:
            return fn(self, *args, **kwargs)
        except sqlite3.OperationalError as exc:
            raise StoreUnavailable(f"the store cannot be written ({exc})") from exc
    return wrapper


def db_path_from_env(default: Path) -> Path:
    url = os.environ.get("DATABASE_URL", "")
    if url.startswith("sqlite:///"):
        return Path(url[len("sqlite:///"):])
    if os.environ.get("DB_PATH"):
        return Path(os.environ["DB_PATH"])
    return default


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class SqliteStore:
    name = "sqlite"

    def __init__(self, path: str | Path, busy_timeout_ms: int | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.busy_timeout_ms = int(busy_timeout_ms or os.environ.get("SQLITE_BUSY_TIMEOUT_MS") or 10000)
        self._local = threading.local()
        _retry_busy(self._migrate, self.busy_timeout_ms / 1000)

    def _migrate(self) -> None:
        """Create or upgrade the schema in one write transaction: several processes may start at once."""
        c = self._conn()
        try:
            c.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
            cols = {r["name"] for r in c.execute("PRAGMA table_info(outbox)")}
            if "claimed_ts" not in cols:  # databases created before the worker lease existed
                c.execute("ALTER TABLE outbox ADD COLUMN claimed_ts TEXT")
            c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=self.busy_timeout_ms / 1000, isolation_level=None,
                                   check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")  # before WAL: waits are bounded
            _retry_busy(lambda: conn.execute("PRAGMA journal_mode=WAL"), self.busy_timeout_ms / 1000)
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        return conn

    def ping(self) -> bool:
        return self._conn().execute("SELECT 1").fetchone()[0] == 1

    # observations -------------------------------------------------------------------------
    @_writes
    def put_observations(self, scenario: str, reading: str, source: str, raw: bytes) -> tuple[str, bool]:
        """Store the exact bytes once. Returns (id, already_stored) so replays are suppressed."""
        sha = hashlib.sha256(raw).hexdigest()
        c = self._conn()
        row = c.execute("SELECT id FROM observation_sets WHERE sha256=? AND reading=?", (sha, reading)).fetchone()
        if row:
            return row["id"], True
        oid = f"OBS-{sha[:12]}-{reading}"
        c.execute("INSERT OR IGNORE INTO observation_sets VALUES (?,?,?,?,?,?,?)",
                  (oid, scenario, reading, source, sha, raw, now_utc()))
        return oid, False

    def observations(self, oid: str) -> sqlite3.Row | None:
        return self._conn().execute("SELECT * FROM observation_sets WHERE id=?", (oid,)).fetchone()

    def all_observation_ids(self) -> list[str]:
        return [r["id"] for r in self._conn().execute("SELECT id FROM observation_sets ORDER BY created_at")]

    # incidents ----------------------------------------------------------------------------
    @_writes
    def create_incident(self, iid: str, oid: str, scenario: str, reading: str) -> None:
        self._conn().execute("INSERT INTO incidents VALUES (?,?,?,?,?)", (iid, oid, scenario, reading, now_utc()))

    def incident(self, iid: str) -> sqlite3.Row | None:
        return self._conn().execute("SELECT * FROM incidents WHERE id=?", (iid,)).fetchone()

    def incidents_for(self, oid: str) -> list[str]:
        return [r["id"] for r in self._conn().execute(
            "SELECT id FROM incidents WHERE observation_set_id=? ORDER BY created_at", (oid,))]

    def incidents(self) -> list[sqlite3.Row]:
        return list(self._conn().execute("SELECT * FROM incidents ORDER BY created_at DESC"))

    # events (append-only) -----------------------------------------------------------------
    @_writes
    def append(self, stream_id: str, type_: str, payload: dict, actor: str, role: str) -> int:
        cur = self._conn().execute(
            "INSERT INTO events (stream_id, type, payload, actor, role, ts) VALUES (?,?,?,?,?,?)",
            (stream_id, type_, json.dumps(payload, default=str), actor, role, now_utc()))
        return int(cur.lastrowid)

    def stream(self, stream_id: str) -> list[dict]:
        rows = self._conn().execute("SELECT * FROM events WHERE stream_id=? ORDER BY seq", (stream_id,))
        return [{"seq": r["seq"], "stream_id": r["stream_id"], "type": r["type"], "payload": json.loads(r["payload"]),
                 "actor": r["actor"], "role": r["role"], "ts": r["ts"]} for r in rows]

    # transactions ---------------------------------------------------------------------------
    @contextmanager
    def transaction(self):
        """One atomic unit (BEGIN IMMEDIATE): the state change, its events and its outbox row commit together."""
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")  # waits up to busy_timeout for the write lock, then fails closed
        except sqlite3.OperationalError as exc:
            raise StoreUnavailable(f"the store cannot be written ({exc})") from exc
        try:
            yield c
            c.execute("COMMIT")
        except BaseException as exc:
            if c.in_transaction:
                c.execute("ROLLBACK")
            if isinstance(exc, sqlite3.OperationalError):
                raise StoreUnavailable(f"the store cannot be written ({exc})") from exc
            raise

    # idempotency ------------------------------------------------------------------------------
    def idem_get(self, key: str) -> dict | None:
        row = self._conn().execute("SELECT * FROM idempotency WHERE key=?", (key,)).fetchone()
        return None if row is None else {"incident_id": row["incident_id"], "request_hash": row["request_hash"],
                                         "result": json.loads(row["result"]), "first_ts": row["first_ts"]}

    @_writes
    def idem_claim(self, key: str, incident_id: str, request_hash: str, result: dict) -> bool:
        """INSERT OR IGNORE decides the winner of two simultaneous submissions: True = this one won."""
        cur = self._conn().execute("INSERT OR IGNORE INTO idempotency VALUES (?,?,?,?,?)",
                                   (key, incident_id, request_hash, json.dumps(result, default=str), now_utc()))
        return cur.rowcount == 1

    # outbox -----------------------------------------------------------------------------------
    @_writes
    def outbox_add(self, incident_id: str, topic: str, payload: dict) -> int:
        cur = self._conn().execute("INSERT INTO outbox (incident_id, topic, payload, created_ts) VALUES (?,?,?,?)",
                                   (incident_id, topic, json.dumps(payload, default=str), now_utc()))
        return int(cur.lastrowid)

    @_writes
    def outbox_claim(self, worker: str, limit: int = 10, lease_seconds: float = 30.0) -> list[dict]:
        """Claim undispatched messages. A claim older than the lease belongs to a worker that died: take it over."""
        now = datetime.now(timezone.utc)
        expired = (now - timedelta(seconds=lease_seconds)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        with self.transaction() as c:
            rows = list(c.execute("SELECT * FROM outbox WHERE dispatched_ts IS NULL AND (claimed_by IS NULL OR "
                                  "claimed_ts IS NULL OR claimed_ts < ?) ORDER BY id LIMIT ?", (expired, limit)))
            for r in rows:
                c.execute("UPDATE outbox SET claimed_by=?, claimed_ts=?, attempts=attempts+1 WHERE id=?",
                          (worker, now_utc(), r["id"]))
        return [{"id": r["id"], "incident_id": r["incident_id"], "topic": r["topic"], "attempts": r["attempts"] + 1,
                 "taken_over_from": r["claimed_by"], "payload": json.loads(r["payload"])} for r in rows]

    @_writes
    def outbox_done(self, oid: int, error: str | None = None) -> None:
        if error:
            self._conn().execute("UPDATE outbox SET claimed_by=NULL, claimed_ts=NULL, last_error=? WHERE id=?",
                                 (error, oid))
        else:
            self._conn().execute("UPDATE outbox SET dispatched_ts=? WHERE id=?", (now_utc(), oid))

    def outbox_pending(self) -> int:
        return self._conn().execute("SELECT COUNT(*) FROM outbox WHERE dispatched_ts IS NULL").fetchone()[0]

    def outbox_stats(self) -> dict:
        """Queue depth and age for the dashboard and the 'worker stalled / queue too old' alert."""
        c = self._conn()
        pending, oldest, claimed = c.execute(
            "SELECT COUNT(*), MIN(created_ts), SUM(claimed_by IS NOT NULL) FROM outbox WHERE dispatched_ts IS NULL"
        ).fetchone()
        done, failed_attempts = c.execute(
            "SELECT SUM(dispatched_ts IS NOT NULL), SUM(last_error IS NOT NULL) FROM outbox").fetchone()
        return {"pending": pending, "claimed": claimed or 0, "oldest_created_ts": oldest,
                "dispatched": done or 0, "with_errors": failed_attempts or 0}

    def count_since(self, types: tuple[str, ...], actor: str, since_iso: str) -> int:
        q = f"SELECT COUNT(*) FROM events WHERE type IN ({','.join('?' * len(types))}) AND actor=? AND ts>=?"
        return int(self._conn().execute(q, (*types, actor, since_iso)).fetchone()[0])

    def events_of(self, types: tuple[str, ...]) -> list[dict]:
        """Every event of these types across all incidents, oldest first (R14: corrections are reused)."""
        q = f"SELECT * FROM events WHERE type IN ({','.join('?' * len(types))}) ORDER BY seq"
        return [{"seq": r["seq"], "stream_id": r["stream_id"], "type": r["type"], "payload": json.loads(r["payload"]),
                 "actor": r["actor"], "role": r["role"], "ts": r["ts"]} for r in self._conn().execute(q, types)]

    def count_events(self, types: tuple[str, ...]) -> dict[str, int]:
        q = f"SELECT type, COUNT(*) FROM events WHERE type IN ({','.join('?' * len(types))}) GROUP BY type"
        counts = dict(self._conn().execute(q, types).fetchall())
        return {t: counts.get(t, 0) for t in types}

    # simulated cluster state ----------------------------------------------------------------
    def sim_get(self, incident_id: str, object_ref: str, field: str) -> str | None:
        row = self._conn().execute("SELECT value FROM sim_objects WHERE incident_id=? AND object_ref=? AND field=?",
                                   (incident_id, object_ref, field)).fetchone()
        return None if row is None else row["value"]

    def sim_all(self, incident_id: str) -> list[dict]:
        return [dict(r) for r in self._conn().execute(
            "SELECT object_ref, field, value, version, updated_ts FROM sim_objects WHERE incident_id=? "
            "ORDER BY object_ref, field", (incident_id,))]

    @_writes
    def sim_set(self, incident_id: str, object_ref: str, field: str, value: str | None, seed: bool = False) -> None:
        if seed:
            self._conn().execute("INSERT OR IGNORE INTO sim_objects VALUES (?,?,?,?,0,?)",
                                 (incident_id, object_ref, field, value, now_utc()))
            return
        self._conn().execute(
            "INSERT INTO sim_objects VALUES (?,?,?,?,1,?) ON CONFLICT(incident_id, object_ref, field) "
            "DO UPDATE SET value=excluded.value, version=version+1, updated_ts=excluded.updated_ts",
            (incident_id, object_ref, field, value, now_utc()))

    # liveness ---------------------------------------------------------------------------------
    @_writes
    def beat(self, component: str) -> None:
        self._conn().execute("INSERT INTO heartbeat VALUES (?,?) ON CONFLICT(component) DO UPDATE SET ts=excluded.ts",
                             (component, now_utc()))

    def heartbeats(self) -> dict[str, str]:
        return {r["component"]: r["ts"] for r in self._conn().execute("SELECT * FROM heartbeat")}
