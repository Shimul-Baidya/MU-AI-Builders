"""MetricsQuery over the Prometheus HTTP API (PromQL instant query)."""

from __future__ import annotations

import httpx


class PrometheusMetrics:
    name = "prometheus"

    def __init__(self, url: str, client: httpx.Client) -> None:
        self.url, self.client = url.rstrip("/"), client

    def query(self, expression: str) -> dict:
        out = {"adapter": self.name, "ok": False, "query": expression, "series": [], "error": None}
        try:
            res = self.client.get(f"{self.url}/api/v1/query", params={"query": expression})
            res.raise_for_status()
            data = res.json()["data"]["result"]
            out["series"] = [{"labels": r.get("metric", {}), "value": float(r["value"][1])} for r in data]
            out["ok"] = True
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as exc:
            out["error"] = f"{type(exc).__name__}: {exc}"[:200]
        return out
