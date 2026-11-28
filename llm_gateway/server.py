"""A small OpenAI-compatible HTTP surface over the router. Standard library only."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from typing import Any

from .analytics import Analytics
from .config import Provider
from .limits import Budget, SlidingWindow, TokenBucket
from .router import Router


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def upstream_chat(provider: Provider, body: dict) -> dict:
    """POST a chat request to one OpenAI-compatible provider."""
    if not provider.key:
        raise RuntimeError(f"no API key in environment variable {provider.key_env}")
    request = urllib.request.Request(
        f"{provider.base_url}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {provider.key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def make_handler(
    router: Router,
    analytics: Analytics,
    budgets: Budget,
    window: SlidingWindow,
    buckets: dict[str, Any] | None = None,
) -> type[BaseHTTPRequestHandler]:
    buckets = buckets if buckets is not None else {}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: object) -> None:
            pass  # the JSONL analytics log is the audit trail

        def _send(self, code: int, payload: dict) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _client_key(self) -> str:
            return self.headers.get("X-API-Key", "") or self.headers.get("Authorization", "")[7:]

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                return self._send(200, {"ok": True})
            if self.path == "/v1/models":
                names = sorted({m for p in router.providers for m in p.models})
                return self._send(200, {"object": "list", "data": [{"id": m} for m in names]})
            if self.path == "/v1/analytics/summary":
                return self._send(200, analytics.summary())
            self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/v1/chat/completions":
                return self._send(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return self._send(400, {"error": "invalid JSON body"})
            model = str(body.get("model", ""))
            key = self._client_key()
            prompt_text = json.dumps(body.get("messages", []))
            tokens = estimate_tokens(prompt_text)
            if not budgets.check(key, tokens):
                return self._send(429, {"error": "token budget exhausted"})
            bucket = buckets.setdefault(key, TokenBucket(rate=10, capacity=20))
            if not bucket.allow() or not window.allow():
                return self._send(429, {"error": "rate limit exceeded"})
            start = time.monotonic()
            used: list[str] = []

            def action(provider: Provider) -> dict:
                result = upstream_chat(provider, body)
                used.append(provider.name)
                return result

            try:
                answer = router.call(model, action)
            except Exception as exc:
                analytics.record(key=key, provider="none", model=model, prompt_tokens=tokens, latency=time.monotonic() - start, ok=False)
                return self._send(502, {"error": str(exc)})
            latency = time.monotonic() - start
            completion = answer.get("choices", [{}])[0].get("message", {}).get("content", "")
            out_tokens = estimate_tokens(completion)
            budgets.record(key, tokens + out_tokens)
            analytics.record(key=key, provider=used[0] if used else "unknown", model=model,
                             prompt_tokens=tokens, completion_tokens=out_tokens, latency=latency)
            self._send(200, answer)

    return Handler
