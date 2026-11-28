import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from llm_gateway import Analytics, Budget, Provider, Router, TokenBucket, load_config
from llm_gateway.analytics import _mask
from llm_gateway.limits import SlidingWindow
from llm_gateway.server import estimate_tokens, upstream_chat


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.providers = [
            Provider("primary", "https://a.test/v1", "A_KEY", ("m1",), priority=10),
            Provider("backup", "https://b.test/v1", "B_KEY", ("m1", "m2"), priority=20),
        ]

    def test_priority_and_model_filter(self):
        router = Router(self.providers)
        self.assertEqual(router.select("m1").name, "primary")
        self.assertEqual(router.select("m2").name, "backup")
        self.assertIsNone(router.select("m3"))

    def test_failover_on_error(self):
        router = Router(self.providers)
        seen = []

        def action(provider):
            seen.append(provider.name)
            if provider.name == "primary":
                raise RuntimeError("down")
            return "ok"

        self.assertEqual(router.call("m1", action), "ok")
        self.assertEqual(seen, ["primary", "backup"])
        self.assertEqual(router.select("m1").name, "backup")  # primary is in cooldown

    def test_all_failing_raises(self):
        router = Router(self.providers)
        with self.assertRaises(RuntimeError):
            router.call("m1", lambda provider: (_ for _ in ()).throw(RuntimeError("down")))

    def test_latency_policy(self):
        router = Router(self.providers, policy="latency")
        router.record(self.providers[0], True, 5.0)
        router.record(self.providers[1], True, 0.2)
        self.assertEqual(router.select("m1").name, "backup")


class LimitTests(unittest.TestCase):
    def test_token_bucket_refills(self):
        clock = Clock()
        bucket = TokenBucket(rate=2, capacity=2, clock=clock)
        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertFalse(bucket.allow())
        clock.now = 1.0
        self.assertTrue(bucket.allow())

    def test_sliding_window(self):
        clock = Clock()
        window = SlidingWindow(limit=2, window=10, clock=clock)
        self.assertTrue(window.allow())
        self.assertTrue(window.allow())
        self.assertFalse(window.allow())
        clock.now = 10.1
        self.assertTrue(window.allow())

    def test_budget(self):
        budget = Budget({"k": 10})
        self.assertTrue(budget.check("k", 6))
        budget.record("k", 6)
        self.assertFalse(budget.check("k", 6))
        self.assertEqual(budget.remaining("k"), 4)
        self.assertIsNone(budget.remaining("other"))


class AnalyticsTests(unittest.TestCase):
    def test_records_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "gateway.jsonl"
            analytics = Analytics(log)
            analytics.record(key="sk-abcdefgh1234", provider="a", model="m1", prompt_tokens=10, completion_tokens=5, latency=0.2)
            analytics.record(key="sk-abcdefgh1234", provider="b", model="m1", latency=0.4, ok=False)
            summary = analytics.summary()
            self.assertEqual(summary["requests"], 2)
            self.assertEqual(summary["errors"], 1)
            self.assertEqual(summary["tokens"], 15)
            self.assertEqual(summary["by_provider"], {"a": 1, "b": 1})
            self.assertGreater(summary["latency"]["p50"], 0)
            self.assertNotIn("sk-abcdefgh1234", log.read_text(encoding="utf-8"))

    def test_mask_short_value(self):
        self.assertEqual(_mask("abc"), "***")


class ConfigAndClientTests(unittest.TestCase):
    def test_load_config_reads_keys_from_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gateway.json"
            path.write_text(json.dumps({
                "providers": [{"name": "p", "base_url": "https://x.test/v1/", "key_env": "TEST_LLM_KEY", "models": ["m"]}],
                "budgets": {"k": 100},
            }), encoding="utf-8")
            providers, budgets = load_config(path)
            self.assertEqual(providers[0].base_url, "https://x.test/v1")
            self.assertEqual(budgets, {"k": 100})
            with mock.patch.dict("os.environ", {"TEST_LLM_KEY": "secret"}):
                self.assertEqual(providers[0].key, "secret")

    def test_upstream_chat_uses_bearer_key(self):
        provider = Provider("p", "https://x.test/v1", "TEST_LLM_KEY", ("m",))
        response = mock.MagicMock()
        response.read.return_value = b'{"choices":[{"message":{"content":"hi"}}]}'
        response.__enter__ = mock.Mock(return_value=response)
        response.__exit__ = mock.Mock(return_value=False)
        with mock.patch.dict("os.environ", {"TEST_LLM_KEY": "secret"}), \
                mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            result = upstream_chat(provider, {"model": "m"})
        self.assertEqual(result["choices"][0]["message"]["content"], "hi")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")

    def test_estimate_tokens(self):
        self.assertEqual(estimate_tokens("a" * 40), 10)


if __name__ == "__main__":
    unittest.main()
