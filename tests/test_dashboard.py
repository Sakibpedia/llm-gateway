import tempfile
import unittest
from pathlib import Path

from llm_gateway.dashboard import render, write


SUMMARY = {
    "requests": 2, "errors": 1, "tokens": 15,
    "by_provider": {"p": 2}, "by_model": {"m": 2}, "by_key": {"abc": 2},
    "latency": {"p50": 0.2, "p95": 0.4},
}


class DashboardTests(unittest.TestCase):
    def test_render_escapes(self):
        html = render({**SUMMARY, "by_provider": {"<script>alert(1)</script>": 1}},
                      [{"ts": "x", "key_hash": "<img>", "provider": "p", "model": "m",
                        "prompt_tokens": 1, "completion_tokens": 1, "latency": 0.1, "ok": 1}])
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;img&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("Requests", html)

    def test_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(SUMMARY, Path(tmp) / "dash.html")
            self.assertIn("LLM Gateway analytics", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
