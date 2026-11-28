import tempfile
import unittest
from pathlib import Path

from llm_gateway.storage import Storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp.name) / "gateway.db")

    def tearDown(self):
        self.storage.close()
        self.tmp.cleanup()

    def test_client_lifecycle(self):
        self.storage.add_client("hash1", "alice", 100)
        self.assertEqual(len(self.storage.list_clients()), 1)
        self.assertTrue(self.storage.disable_client("hash1"))
        self.assertEqual(self.storage.list_clients()[0]["enabled"], 0)
        self.assertFalse(self.storage.disable_client("hash1"))

    def test_record_and_summary(self):
        self.storage.add_client("hash1", "alice", 100)
        self.storage.record_request(key_hash="hash1", provider="p", model="m",
                                    prompt_tokens=10, completion_tokens=5, latency=0.2, ok=True)
        self.storage.record_request(key_hash="hash1", provider="p", model="m",
                                    prompt_tokens=4, completion_tokens=0, latency=0.4, ok=False)
        summary = self.storage.summary()
        self.assertEqual(summary["requests"], 2)
        self.assertEqual(summary["errors"], 1)
        self.assertEqual(summary["tokens"], 19)
        self.assertEqual(summary["by_provider"], {"p": 2})
        self.assertEqual(self.storage.used_today("hash1"), 19)
        self.assertEqual(len(self.storage.requests(limit=1)), 1)

    def test_empty_summary(self):
        self.assertEqual(self.storage.summary()["requests"], 0)
        self.assertEqual(self.storage.summary()["latency"]["p50"], 0.0)


if __name__ == "__main__":
    unittest.main()
