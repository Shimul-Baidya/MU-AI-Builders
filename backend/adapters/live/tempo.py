"""TraceQuery over the Tempo search API."""

from __future__ import annotations

from datetime import datetime

import httpx


class TempoTraces:
    name = "tempo"

    def __init__(self, url: str, client: httpx.Client) -> None:
        self.url, self.client = url.rstrip("/"), client

    def search(self, start: datetime, end: datetime, limit: int = 20) -> dict:
        out = {"adapter": self.name, "ok": False, "traces": [], "error": None}
        params = {"start": int(start.timestamp()), "end": int(end.timestamp()), "limit": limit}
        try:
            res = self.client.get(f"{self.url}/api/search", params=params)
            res.raise_for_status()
            out["traces"] = [{"trace_id": t.get("traceID"), "service": t.get("rootServiceName"),
                              "name": t.get("rootTraceName"), "duration_ms": t.get("durationMs")}
                             for t in res.json().get("traces") or []]
            out["ok"] = True
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            out["error"] = f"{type(exc).__name__}: {exc}"[:200]
        return out
