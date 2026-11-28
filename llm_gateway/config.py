"""Configuration for the gateway. Keys are read from the environment, never stored in the file."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_env: str
    models: tuple[str, ...]
    priority: int = 100

    @property
    def key(self) -> str:
        return os.environ.get(self.key_env, "")

    def supports(self, model: str) -> bool:
        return not self.models or model in self.models


def load_config(path: str | Path) -> tuple[list[Provider], dict[str, int]]:
    """Read providers and per-key daily token budgets from a JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    providers = [
        Provider(
            name=item["name"],
            base_url=item["base_url"].rstrip("/"),
            key_env=item["key_env"],
            models=tuple(item.get("models", ())),
            priority=int(item.get("priority", 100)),
        )
        for item in data.get("providers", [])
    ]
    if not providers:
        raise ValueError("config has no providers")
    budgets = {str(k): int(v) for k, v in data.get("budgets", {}).items()}
    return providers, budgets
