"""LLM adapter: any OpenAI-compatible chat endpoint (Gemini, or Ollama offline). Credentials from .env only.

Switching providers is configuration: LLM_ENDPOINT, LLM_MODEL, LLM_API_KEY in .env, and the
retry model in config/agent.yaml (`reasoning.llm.retry_model`, overridable by LLM_FALLBACK_MODEL).
The retry model is tried once when the primary times out, is rate-limited (429) or overloaded
(5xx). The key is sent only in the Authorization header and never logged or returned.
"""

from __future__ import annotations

import os
import time

import httpx


class LlmError(Exception):
    pass


class LlmClient:
    name = "llm"

    def __init__(self, endpoint: str, model: str, api_key: str, timeout: float = 30.0,
                 fallback_model: str | None = None, transport: httpx.BaseTransport | None = None,
                 reasoning_effort: str | None = None) -> None:
        self.endpoint = endpoint.rstrip("/") + "/chat/completions"
        self.model = model
        self.fallback_model = fallback_model
        self._key = api_key
        self.timeout = timeout
        self._transport = transport
        self.reasoning_effort = reasoning_effort

    @classmethod
    def from_env(cls, cfg: dict) -> LlmClient | None:
        """None when the provider is not configured (no key, or the .env.example placeholder)."""
        endpoint = os.environ.get(cfg.get("endpoint_env", "LLM_ENDPOINT"), "")
        model = os.environ.get(cfg.get("model_env", "LLM_MODEL"), "")
        key = os.environ.get(cfg.get("api_key_env", "LLM_API_KEY"), "")
        if not endpoint or not model or not key or "CHANGE_ME" in (model, key):
            return None
        retry = os.environ.get("LLM_FALLBACK_MODEL") or cfg.get("retry_model") or None
        return cls(endpoint, model, key, float(cfg.get("timeout_seconds", 8)),
                   retry if retry != model else None, reasoning_effort=cfg.get("reasoning_effort"))

    @property
    def attempts(self) -> int:
        return 2 if self.fallback_model else 1

    def _post(self, model: str, msgs: list[dict]) -> httpx.Response:
        body = {"model": model, "messages": msgs, "temperature": 0, "response_format": {"type": "json_object"}}
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        with httpx.Client(timeout=self.timeout, transport=self._transport) as http:
            return http.post(self.endpoint, headers={"Authorization": f"Bearer {self._key}"}, json=body)

    def complete(self, msgs: list[dict]) -> tuple[str, dict]:
        """(text, meta). Raises LlmError on timeout, transport error or a non-200 answer."""
        started = time.monotonic()
        tried: list[str] = []
        errors: list[str] = []
        for model in [self.model] + ([self.fallback_model] if self.fallback_model else []):
            tried.append(model)
            try:
                r = self._post(model, msgs)
            except httpx.TimeoutException:
                errors.append(f"{model}: timeout after {self.timeout:g}s")
                continue  # a timeout is worth one try on the retry model
            except httpx.HTTPError as exc:
                raise LlmError(f"transport error: {type(exc).__name__}") from exc
            if r.status_code == 200:
                body = r.json()
                text = body["choices"][0]["message"]["content"] or ""
                usage = body.get("usage") or {}
                return text, {"model": model, "latency_ms": int((time.monotonic() - started) * 1000),
                              "tokens": usage.get("total_tokens"), "tried": tried}
            errors.append(f"{model}: HTTP {r.status_code}")
            if r.status_code not in (429, 500, 502, 503, 504):
                break  # a request error will not improve on another model
        raise LlmError("provider failed (" + "; ".join(errors) + ")")
