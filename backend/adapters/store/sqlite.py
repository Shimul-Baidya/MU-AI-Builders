"""AuditStore adapter on SQLite (WAL): observation sets, incidents and an append-only event log.

Events are never updated or deleted: triggers make the database itself refuse it, so history
(timestamps, prior resolutions, operator decisions) cannot be rewritten even by a bug.
Observations are stored as the exact bytes ingested, so any view can be recomputed from them
when the configuration changes (no re-ingest). Timestamps are stored in UTC.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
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
"""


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

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=10, isolation_level=None, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=10000")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        return conn

    def ping(self) -> bool:
        return self._conn().execute("SELECT 1").fetchone()[0] == 1

    # observations -------------------------------------------------------------------------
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
    def append(self, stream_id: str, type_: str, payload: dict, actor: str, role: str) -> int:
        cur = self._conn().execute(
            "INSERT INTO events (stream_id, type, payload, actor, role, ts) VALUES (?,?,?,?,?,?)",
            (stream_id, type_, json.dumps(payload, default=str), actor, role, now_utc()))
        return int(cur.lastrowid)

    def stream(self, stream_id: str) -> list[dict]:
        rows = self._conn().execute("SELECT * FROM events WHERE stream_id=? ORDER BY seq", (stream_id,))
        return [{"seq": r["seq"], "stream_id": r["stream_id"], "type": r["type"], "payload": json.loads(r["payload"]),
                 "actor": r["actor"], "role": r["role"], "ts": r["ts"]} for r in rows]
