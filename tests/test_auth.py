import tempfile
import unittest
from pathlib import Path

from llm_gateway.auth import ClientStore, hash_key
from llm_gateway.storage import Storage


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clients = ClientStore(Storage(Path(self.tmp.name) / "auth.db"))

    def tearDown(self):
        self.clients.storage.close()
        self.tmp.cleanup()

    def test_hash_is_deterministic(self):
        self.assertEqual(hash_key("secret-key-1234"), hash_key("secret-key-1234"))
        self.assertNotEqual(hash_key("a"), hash_key("b"))
        self.assertNotIn("secret-key-1234", hash_key("secret-key-1234"))

    def test_add_verify_disable(self):
        self.clients.add("client-key-1234", "alice", 500)
        self.assertEqual(self.clients.verify("client-key-1234")["label"], "alice")
        self.assertIsNone(self.clients.verify("wrong-key-1234"))
        listed = self.clients.list()
        self.assertNotIn("client-key-1234", str(listed))
        prefix = listed[0]["key_hash"].rstrip("…")
        self.assertTrue(self.clients.disable(prefix))
        self.assertIsNone(self.clients.verify("client-key-1234"))

    def test_bootstrap_and_short_keys(self):
        self.assertIsNone(self.clients.bootstrap(""))
        with self.assertRaises(ValueError):
            self.clients.add("short")


if __name__ == "__main__":
    unittest.main()
