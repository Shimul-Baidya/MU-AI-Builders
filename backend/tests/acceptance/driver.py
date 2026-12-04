"""How the acceptance suite reaches the platform under test.

ACCEPTANCE_TARGET picks it:
  api       (default) our backend, backend/app/main.py, through FastAPI's TestClient. Only the
            frozen HTTP contract is used (MASTER_PLAN 4.5 and 6.1); nothing from backend/core is
            imported, so the tests survive any refactor behind the API.
  selftest  a stand-in built from oracle.py that fills in only the indicator part of the view.
            It runs the suite's own code before the backend exists. A selftest run is NOT
            evidence about the product and must never be reported as such.
"""

from __future__ import annotations

import copy
import importlib
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from . import oracle
from .paths import BACKEND_DIR, REPO_ROOT, fixtures_dir, load_cases, not_ready

UNBUILT = (404, 405, 501)  # an endpoint that does not exist yet
TEMP_PREFIX = "acceptance-"
STALE_AFTER_S = 10 * 60  # a run takes a minute or two; anything older is a leftover


def sweep_leftovers(prefix: str = TEMP_PREFIX) -> None:
    """Delete temp folders that earlier runs could not remove.

    On Windows the app keeps its SQLite file open until the process ends, so a run cannot delete
    its own database (about 30 MB each). The next run removes them. Recent folders are left alone
    in case another run is still using them.
    """
    cutoff = time.time() - STALE_AFTER_S
    for folder in Path(tempfile.gettempdir()).glob(prefix + "*"):
        try:
            if folder.is_dir() and folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


class NotReady(Exception):
    """The platform cannot answer this yet. Tests skip (or fail under STRICT_ACCEPTANCE=1)."""


def target() -> str:
    return (os.environ.get("ACCEPTANCE_TARGET") or "api").strip().lower()


def make_platform() -> ApiPlatform | SelfTestStandIn:
    t = target()
    if t == "api":
        return ApiPlatform()
    if t == "selftest":
        return SelfTestStandIn()
    raise ValueError(f"ACCEPTANCE_TARGET must be 'api' or 'selftest', not {t!r}")


# ---- reading the view ---------------------------------------------------------------------

def need(view: dict | None, *path: str | int):
    """view[path...], or skip with the missing path named: that part is not built yet."""
    node = view
    for i, key in enumerate(path):
        try:
            node = node[key]  # type: ignore[index]
        except (KeyError, IndexError, TypeError):
            node = None
        if node is None:
            not_ready("the incident view has no " + ".".join(map(str, path[: i + 1])) + " yet")
    return node


def by_id(items) -> dict[str, dict]:
    """A list of {id: ...} records (the contract) or an id-keyed dict, as a dict."""
    if isinstance(items, dict):
        return {str(k): v for k, v in items.items()}
    return {str(x.get("id")): x for x in items or []}


def _set_objective(node, objective: float) -> int:
    """Set every `objective` key in a config tree. Returns how many were set."""
    count = 0
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "objective" and isinstance(value, (int, float)) and 0 < value < 1:
                node[key] = objective
                count += 1
            else:
                count += _set_objective(value, objective)
    elif isinstance(node, list):
        for value in node:
            count += _set_objective(value, objective)
    return count


def find_key(node, key: str):
    """First value stored under `key` anywhere in a config tree, or None."""
    if isinstance(node, dict):
        if key in node:
            return node[key]
        node = list(node.values())
    if isinstance(node, list):
        for value in node:
            found = find_key(value, key)
            if found is not None:
                return found
    return None


# ---- the real backend ---------------------------------------------------------------------

class ApiPlatform:
    name = "api (backend/app/main.py via TestClient)"

    def __init__(self) -> None:
        if not (BACKEND_DIR / "app" / "main.py").exists():
            raise NotReady("backend/app/main.py does not exist yet (T0-1 / T1-S2)")
        try:
            from fastapi.testclient import TestClient
        except ImportError as exc:
            raise NotReady(f"cannot import fastapi.testclient ({exc}); "
                           "install the backend's dev dependencies") from exc
        # Keep the acceptance run away from the demo database and the committed config.
        # The app keeps its SQLite file open until the process ends; Windows cannot delete it then,
        # so each run also clears what earlier runs left behind.
        sweep_leftovers()
        self._tmp = tempfile.TemporaryDirectory(prefix=TEMP_PREFIX, ignore_cleanup_errors=True)
        db = Path(self._tmp.name) / "acceptance.db"
        os.environ.setdefault("DATABASE_URL", f"sqlite:///{db.as_posix()}")
        os.environ.setdefault("DB_PATH", str(db))
        self._config_files = {p: p.read_bytes() for p in (REPO_ROOT / "config").glob("*.y*ml")}
        if str(BACKEND_DIR) not in sys.path:
            sys.path.insert(0, str(BACKEND_DIR))
        try:
            app = importlib.import_module("app.main").app
        except Exception as exc:  # any import-time failure means "not runnable yet"
            raise NotReady(f"backend/app/main.py does not load: {exc!r}") from exc
        self.client = TestClient(app)
        self.client.__enter__()  # runs the app's startup/lifespan
        self.prefix = self._find_prefix()
        self._slo_before_tests: dict | None = None

    def _find_prefix(self) -> str:
        for prefix in ("/api", ""):
            if self.client.get(f"{prefix}/healthz").status_code == 200:
                return prefix
        raise NotReady("neither GET /api/healthz nor GET /healthz answers 200")

    def _call(self, method: str, path: str, **kwargs):
        r = self.client.request(method, f"{self.prefix}{path}", **kwargs)
        if r.status_code in UNBUILT:
            raise NotReady(f"{method} {path} answered {r.status_code}")
        assert r.status_code < 400, f"{method} {path} -> {r.status_code}: {r.text[:800]}"
        return r.json()

    def replay(self, doc: dict, path: Path, reading: str | None) -> dict | None:
        """Part I sends its reading; Part II (72 h counters, no reading applies) sends none."""
        body = {"scenario": doc["scenario"], "fixtures_dir": str(fixtures_dir())}
        if reading:
            body["reading"] = reading
        ids = self._call("POST", "/replays", json=body).get("incident_ids") or []
        return self.incident(ids[0]) if ids else None

    def incident(self, incident_id: str) -> dict:
        return self._call("GET", f"/incidents/{incident_id}")

    def get(self, path: str) -> dict:
        return self._call("GET", path)

    def post(self, path: str, body: dict) -> dict:
        return self._call("POST", path, json=body)

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        """(status, JSON body) without asserting success, for checks that expect a refusal.

        A route that does not exist yet (FastAPI's plain 404/405, or 501) is NotReady. A 404 that
        carries our error body (for example UNKNOWN_REFERENCE) is a real answer.
        """
        r = self.client.request(method, f"{self.prefix}{path}", json=body)
        try:
            data = r.json()
        except ValueError:
            data = {"raw": r.text[:500]}
        ours = isinstance(data, dict) and "error" in data and data.get("error") != "NOT_IMPLEMENTED"
        if r.status_code in UNBUILT and not ours:
            raise NotReady(f"{method} {path} answered {r.status_code}")
        return r.status_code, data

    def slo_config(self) -> dict:
        return self._call("GET", "/config/slo")

    def set_objective(self, objective: float) -> None:
        cfg = self.slo_config()
        if self._slo_before_tests is None:
            self._slo_before_tests = copy.deepcopy(cfg)
        if not _set_objective(cfg, objective):
            raise NotReady("GET /config/slo has no `objective` to change")
        self._call("PUT", "/config/slo", json=cfg)

    def close(self) -> None:
        try:
            if self._slo_before_tests is not None:
                self.client.put(f"{self.prefix}/config/slo", json=self._slo_before_tests)
            self.client.__exit__(None, None, None)
        finally:
            for p, data in self._config_files.items():
                if not p.exists() or p.read_bytes() != data:
                    p.write_bytes(data)
            self._tmp.cleanup()


# ---- the suite's self-test stand-in ------------------------------------------------------

STATEMENT_LADDER = [  # Section 5 R1 defaults: (tier, long, short, factor)
    (1, "1h", "5m", 14.4), (2, "6h", "30m", 6.0), (3, "1d", "2h", 3.0), (4, "3d", "6h", 1.0),
]
BUDGET_WINDOW_DAYS = 30


class SelfTestStandIn:
    """Indicator-only views computed by the oracle. Exercises the tests, proves nothing else."""

    name = "selftest (oracle stand-in: NOT the product)"

    def __init__(self) -> None:
        self.objective = float(load_cases(1).get("objective", 0.999))
        self._docs: dict[str, tuple[dict, str]] = {}

    def replay(self, doc: dict, path: Path, reading: str | None) -> dict:
        if "request_observations" not in doc:
            raise NotReady("the selftest stand-in covers Part I indicators only")
        incident_id = f"SELFTEST-{len(self._docs) + 1:04d}"
        self._docs[incident_id] = (doc, reading)
        return self.incident(incident_id)

    def incident(self, incident_id: str) -> dict:
        doc, reading = self._docs[incident_id]
        m, obj = oracle.measure(doc), self.objective
        allowed = (1 - obj) * doc["window"]["requests_per_second"] * BUDGET_WINDOW_DAYS * 86400
        ladder = []
        for tier, long, short, factor in STATEMENT_LADDER:
            exp = oracle.expected_tier(doc, m, obj, reading, long, short, factor)
            ladder.append({"tier": tier, "long": long, "short": short, "factor": factor, **exp})
        consumed_pct = 100 * m.errors / allowed
        return {
            "id": incident_id, "reading": reading,
            "indicator": {
                "objective": obj,
                "raw": {"total": m.requests, "errors": m.raw_errors,
                        "rate": m.raw_errors / m.requests},
                "exclusions": [{"id": k, "removed": n, "sli_without": m.sli_without(k),
                                "explain": f"removed {n:,} requests"}
                               for k, n in m.excluded.items()],
                "user_visible": {"total": m.total, "errors": m.errors, "rate": m.rate,
                                 "sli": 1 - m.rate},
                "metric_path_agrees": oracle.metric_path(doc) == (m.errors, m.total),
                "budget": {"allowed_failures": allowed, "consumed_failures": m.errors,
                           "consumed_pct": consumed_pct, "remaining_pct": 100 - consumed_pct},
                "ladder": ladder,
                "single_window": {"window": oracle.window_label(doc), "burn": m.burn(obj)},
            },
        }

    def get(self, path: str) -> dict:
        raise NotReady(f"the selftest stand-in has no {path}")

    def post(self, path: str, body: dict) -> dict:
        raise NotReady(f"the selftest stand-in has no {path}")

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        raise NotReady(f"the selftest stand-in has no {path}")

    def slo_config(self) -> dict:
        return {"objective": self.objective, "window_days": BUDGET_WINDOW_DAYS}

    def set_objective(self, objective: float) -> None:
        self.objective = objective

    def close(self) -> None:
        pass

