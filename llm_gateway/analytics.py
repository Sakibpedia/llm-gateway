"""Append-only JSONL request log and aggregate analytics. No network, no dependencies."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path


class Analytics:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def record(
        self,
        *,
        key: str,
        provider: str,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        latency: float = 0.0,
        ok: bool = True,
    ) -> dict:
        entry = {
            "key": _mask(key),
            "provider": provider,
            "model": model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "latency": round(latency, 4),
            "ok": ok,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def summary(self) -> dict:
        rows = self.entries()
        by_provider: dict[str, int] = defaultdict(int)
        by_model: dict[str, int] = defaultdict(int)
        by_key: dict[str, int] = defaultdict(int)
        latencies: list[float] = []
        total_tokens = 0
        errors = 0
        for row in rows:
            by_provider[row["provider"]] += 1
            by_model[row["model"]] += 1
            by_key[row["key"]] += 1
            total_tokens += row["prompt_tokens"] + row["completion_tokens"]
            latencies.append(row["latency"])
            errors += 0 if row["ok"] else 1
        return {
            "requests": len(rows),
            "errors": errors,
            "tokens": total_tokens,
            "by_provider": dict(sorted(by_provider.items())),
            "by_model": dict(sorted(by_model.items())),
            "by_key": dict(sorted(by_key.items())),
            "latency": _percentiles(latencies),
        }


def _mask(value: str) -> str:
    """Keep just enough of a key to correlate reports; never log the secret."""
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}…{value[-4:]}"


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)
    def at(p: float) -> float:
        return round(ordered[min(len(ordered) - 1, int(len(ordered) * p))], 4)
    return {"p50": at(0.5), "p90": at(0.9), "p95": at(0.95), "p99": at(0.99)}
