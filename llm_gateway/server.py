"""HTTP surface: OpenAI-compatible chat, management API and embedded dashboard."""

from __future__ import annotations

import hmac
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .auth import ClientStore
from .config import Provider
from .dashboard import render
from .limits import SlidingWindow, TokenBucket
from .router import Router
from .storage import Storage


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def upstream_chat(provider: Provider, body: dict) -> dict:
    """POST a chat request to one OpenAI-compatible provider."""
    if not provider.key:
        raise RuntimeError(f"no API key in environment variable {provider.key_env}")
    request = urllib.request.Request(
        f"{provider.base_url}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {provider.key}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


class Gateway:
    """All application state, independent of HTTP so tests can call it directly."""

    def __init__(self, providers: list[Provider], storage: Storage, clients: ClientStore,
                 policy: str = "priority", admin_key: str = "", budget_default: int = 0):
        self.router = Router(providers, policy=policy)
        self.storage = storage
        self.clients = clients
        self.admin_key = admin_key
        self.budget_default = budget_default
        self._buckets: dict[str, TokenBucket] = {}
        self._window = SlidingWindow(limit=120)

    def client_for(self, key: str) -> dict | None:
        return self.clients.verify(key)

    def chat(self, body: dict, client: dict) -> tuple[int, dict]:
        model = str(body.get("model", ""))
        key_hash = client["key_hash"]
        tokens = estimate_tokens(json.dumps(body.get("messages", [])))
        budget = int(client["budget"] or self.budget_default)
        if budget and self.storage.used_today(key_hash) + tokens > budget:
            return 429, {"error": "daily token budget exhausted"}
        bucket = self._buckets.setdefault(key_hash, TokenBucket(rate=10, capacity=20))
        if not bucket.allow() or not self._window.allow():
            return 429, {"error": "rate limit exceeded"}

        used: list[str] = []

        def action(provider: Provider) -> dict:
            result = upstream_chat(provider, body)
            used.append(provider.name)
            return result

        start = time.monotonic()
        try:
            answer = self.router.call(model, action)
        except Exception as exc:
            self.storage.record_request(key_hash=key_hash, provider="none", model=model,
                                        prompt_tokens=tokens, completion_tokens=0,
                                        latency=time.monotonic() - start, ok=False)
            return 502, {"error": str(exc)}

        completion = answer.get("choices", [{}])[0].get("message", {}).get("content", "")
        out_tokens = estimate_tokens(completion)
        self.storage.record_request(key_hash=key_hash, provider=used[0] if used else "unknown",
                                    model=model, prompt_tokens=tokens, completion_tokens=out_tokens,
                                    latency=time.monotonic() - start, ok=True)
        return 200, answer

    def summary(self) -> dict:
        return self.storage.summary()

    def dashboard_html(self) -> str:
        return render(self.summary(), self.storage.requests(50))


def make_handler(gateway: Gateway) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = f"llm-gateway/{__version__}"

        def _json(self, code: int, payload: dict) -> None:
            self._send(code, json.dumps(payload).encode("utf-8"), "application/json")

        def _send(self, code: int, raw: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_request(self, code="-", size="-") -> None:
            entry = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "method": self.command,
                "path": self.path,
                "status": str(code),
            }
            print(json.dumps(entry), file=sys.stderr, flush=True)

        def log_message(self, fmt: str, *args: object) -> None:
            pass

        def _key(self) -> str:
            value = self.headers.get("X-API-Key", "")
            if not value:
                value = self.headers.get("Authorization", "")
                value = value[7:] if value.lower().startswith("bearer ") else ""
            return value

        def _client(self) -> dict | None:
            return gateway.client_for(self._key())

        def _admin(self) -> bool:
            supplied = self.headers.get("X-Admin-Key", "")
            return bool(gateway.admin_key) and hmac.compare_digest(supplied, gateway.admin_key)

        def _body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length", 0))
                return json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return {}

        def do_GET(self) -> None:  # noqa: N802
            path = urlsplit(self.path).path
            if path == "/health":
                return self._json(200, {"ok": True, "version": __version__})
            if path == "/ready":
                return self._json(200, {"ready": True, "providers": len(gateway.router.providers)})
            if path == "/v1/models":
                names = sorted({m for p in gateway.router.providers for m in p.models})
                return self._json(200, {"object": "list", "data": [{"id": m} for m in names]})
            if path == "/v1/analytics/summary":
                return self._json(200, gateway.summary())
            if path == "/v1/requests":
                limit = int(parse_qs(urlsplit(self.path).query).get("limit", ["50"])[0])
                return self._json(200, {"requests": gateway.storage.requests(limit)})
            if path == "/v1/clients":
                if not self._admin():
                    return self._json(401, {"error": "admin key required"})
                return self._json(200, {"clients": gateway.clients.list()})
            if path == "/dashboard":
                return self._send(200, gateway.dashboard_html().encode("utf-8"), "text/html")
            self._json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            path = urlsplit(self.path).path
            if path == "/v1/chat/completions":
                client = self._client()
                if client is None:
                    return self._json(401, {"error": "invalid or disabled client key"})
                code, payload = gateway.chat(self._body(), client)
                return self._json(code, payload)
            if path in ("/v1/clients", "/v1/clients/disable"):
                if not self._admin():
                    return self._json(401, {"error": "admin key required"})
                body = self._body()
                try:
                    if path.endswith("disable"):
                        return self._json(200, {"disabled": gateway.clients.disable(str(body.get("key_hash", "")))})
                    return self._json(201, gateway.clients.add(str(body["key"]), str(body.get("label", "")),
                                                               int(body.get("budget", 0))))
                except (KeyError, ValueError) as exc:
                    return self._json(400, {"error": str(exc)})
            self._json(404, {"error": "not found"})

    return Handler
