"""Client keys: stored hashed, verified in constant time, never logged in clear."""

from __future__ import annotations

import hashlib
import hmac
import os

from .storage import Storage

_PEPPER = os.environ.get("GATEWAY_KEY_PEPPER", "llm-gateway-v1")


def hash_key(key: str) -> str:
    """Deterministic lookup hash. Client keys are high-entropy, like API tokens."""
    return hmac.new(_PEPPER.encode("utf-8"), key.encode("utf-8"), hashlib.sha256).hexdigest()


class ClientStore:
    def __init__(self, storage: Storage):
        self.storage = storage

    def add(self, key: str, label: str = "", budget: int = 0) -> dict:
        if not key or len(key) < 12:
            raise ValueError("client key must be at least 12 characters")
        return self.storage.add_client(hash_key(key), label or "client", budget)

    def bootstrap(self, key: str, budget: int = 0) -> dict | None:
        """Idempotently add a key from the environment on first start."""
        if not key:
            return None
        try:
            return self.add(key, "bootstrap", budget)
        except ValueError:
            return None

    def verify(self, key: str) -> dict | None:
        if not key:
            return None
        digest = hash_key(key)
        for client in self.storage.list_clients():
            if hmac.compare_digest(client["key_hash"], digest):
                return client if client["enabled"] else None
        return None

    def list(self) -> list[dict]:
        return [
            {**row, "key_hash": row["key_hash"][:12] + "…"}
            for row in self.storage.list_clients()
        ]

    def disable(self, key_hash_prefix: str) -> bool:
        for row in self.storage.list_clients():
            if row["key_hash"].startswith(key_hash_prefix):
                return self.storage.disable_client(row["key_hash"])
        return False
