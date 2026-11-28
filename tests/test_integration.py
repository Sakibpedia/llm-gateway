import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from llm_gateway import server as server_module
from llm_gateway.auth import ClientStore
from llm_gateway.config import Provider
from llm_gateway.server import Gateway, make_handler
from llm_gateway.storage import Storage


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        storage = Storage(Path(self.tmp.name) / "gateway.db")
        clients = ClientStore(storage)
        clients.add("client-key-1234", "alice", 0)
        clients.add("poor-client-1234", "poor", 1)
        provider = Provider("fake", "https://fake.test/v1", "TEST_KEY", ("m1",))
        self.gateway = Gateway([provider], storage, clients)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.gateway))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        patcher = mock.patch.object(
            server_module, "upstream_chat",
            return_value={"choices": [{"message": {"content": "hello"}}], "model": "m1"},
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.gateway.storage.close()
        self.tmp.cleanup()

    def _request(self, path: str, body: dict | None = None, headers: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers=headers or {},
                                         method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def test_chat_then_analytics_and_dashboard(self):
        status, text = self._request("/v1/chat/completions",
                                     {"model": "m1", "messages": [{"role": "user", "content": "Hi"}]},
                                     {"X-API-Key": "client-key-1234"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(text)["choices"][0]["message"]["content"], "hello")
        status, text = self._request("/v1/analytics/summary")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(text)["requests"], 1)
        status, text = self._request("/dashboard")
        self.assertEqual(status, 200)
        self.assertIn("LLM Gateway analytics", text)
        status, text = self._request("/v1/requests?limit=5")
        self.assertEqual(len(json.loads(text)["requests"]), 1)

    def test_auth_and_budget(self):
        status, _ = self._request("/v1/chat/completions",
                                  {"model": "m1", "messages": [{"role": "user", "content": "Hi"}]},
                                  {"X-API-Key": "wrong-key-1234"})
        self.assertEqual(status, 401)
        status, text = self._request("/v1/chat/completions",
                                     {"model": "m1", "messages": [{"role": "user", "content": "Hi"}]},
                                     {"X-API-Key": "poor-client-1234"})
        self.assertEqual(status, 429)
        self.assertIn("budget", json.loads(text)["error"])

    def test_health_ready_models(self):
        self.assertEqual(self._request("/health")[0], 200)
        self.assertEqual(json.loads(self._request("/ready")[1])["providers"], 1)
        self.assertEqual(json.loads(self._request("/v1/models")[1])["data"][0]["id"], "m1")
        self.assertEqual(self._request("/v1/clients")[0], 401)
        self.assertEqual(self._request("/nope")[0], 404)


if __name__ == "__main__":
    unittest.main()
