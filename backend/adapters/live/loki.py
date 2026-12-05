"""LogQuery over the Loki HTTP API (LogQL range query). Log text is untrusted data."""

from __future__ import annotations

from datetime import datetime

import httpx


class LokiLogs:
    name = "loki"

    def __init__(self, url: str, client: httpx.Client) -> None:
        self.url, self.client = url.rstrip("/"), client

    def query(self, expression: str, start: datetime, end: datetime, limit: int = 100) -> dict:
        out = {"adapter": self.name, "ok": False, "query": expression, "lines": [], "error": None}
        params = {"query": expression, "start": int(start.timestamp() * 1e9), "end": int(end.timestamp() * 1e9),
                  "limit": limit}
        try:
            res = self.client.get(f"{self.url}/loki/api/v1/query_range", params=params)
            res.raise_for_status()
            out["lines"] = [{"ts_ns": ts, "labels": s.get("stream", {}), "line": line, "untrusted": True}
                            for s in res.json()["data"]["result"] for ts, line in s.get("values", [])]
            out["ok"] = True
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            out["error"] = f"{type(exc).__name__}: {exc}"[:200]
        return out
