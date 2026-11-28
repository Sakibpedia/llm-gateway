"""SQLite persistence for clients, daily budgets and request history."""

from __future__ import annotations

import sqlite3
import threading
from collections import defaultdict
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    key_hash TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    budget INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now')),
    key_hash TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    latency REAL NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS daily_usage (
    day TEXT NOT NULL,
    key_hash TEXT NOT NULL,
    tokens INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, key_hash)
);
CREATE INDEX IF NOT EXISTS requests_ts ON requests(ts);
"""


class Storage:
    def __init__(self, path: str | Path = "gateway.db"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(_SCHEMA)
            self._db.commit()

    def close(self) -> None:
        self._db.close()

    def add_client(self, key_hash: str, label: str, budget: int = 0) -> dict:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO clients(key_hash,label,budget,enabled) VALUES (?,?,?,1)",
                (key_hash, label, int(budget)),
            )
            self._db.commit()
        return {"key_hash": key_hash, "label": label, "budget": int(budget), "enabled": True}

    def list_clients(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT key_hash,label,budget,enabled,created_at FROM clients ORDER BY created_at").fetchall()
        return [dict(row) for row in rows]

    def disable_client(self, key_hash: str) -> bool:
        with self._lock:
            cursor = self._db.execute("UPDATE clients SET enabled=0 WHERE key_hash=? AND enabled=1", (key_hash,))
            self._db.commit()
        return cursor.rowcount > 0

    def record_request(self, *, key_hash: str, provider: str, model: str, prompt_tokens: int,
                       completion_tokens: int, latency: float, ok: bool) -> None:
        day = self._db.execute("SELECT date('now')").fetchone()[0]
        with self._lock:
            self._db.execute(
                "INSERT INTO requests(key_hash,provider,model,prompt_tokens,completion_tokens,latency,ok) VALUES (?,?,?,?,?,?,?)",
                (key_hash, provider, model, prompt_tokens, completion_tokens, latency, int(ok)),
            )
            self._db.execute(
                "INSERT INTO daily_usage(day,key_hash,tokens) VALUES (?,?,?) "
                "ON CONFLICT(day,key_hash) DO UPDATE SET tokens=tokens+excluded.tokens",
                (day, key_hash, prompt_tokens + completion_tokens),
            )
            self._db.commit()

    def used_today(self, key_hash: str) -> int:
        day = self._db.execute("SELECT date('now')").fetchone()[0]
        with self._lock:
            row = self._db.execute("SELECT tokens FROM daily_usage WHERE day=? AND key_hash=?", (day, key_hash)).fetchone()
        return int(row["tokens"]) if row else 0

    def requests(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT ts,key_hash,provider,model,prompt_tokens,completion_tokens,latency,ok "
                "FROM requests ORDER BY id DESC LIMIT ?", (min(int(limit), 500),)
            ).fetchall()
        return [dict(row) for row in rows]

    def summary(self) -> dict:
        with self._lock:
            rows = self._db.execute(
                "SELECT provider,model,key_hash,prompt_tokens,completion_tokens,latency,ok FROM requests"
            ).fetchall()
        by_provider: dict[str, int] = defaultdict(int)
        by_model: dict[str, int] = defaultdict(int)
        by_key: dict[str, int] = defaultdict(int)
        latencies: list[float] = []
        tokens = errors = 0
        for row in rows:
            by_provider[row["provider"]] += 1
            by_model[row["model"]] += 1
            by_key[row["key_hash"][:8]] += 1
            tokens += row["prompt_tokens"] + row["completion_tokens"]
            errors += 0 if row["ok"] else 1
            latencies.append(row["latency"])
        return {
            "requests": len(rows),
            "errors": errors,
            "tokens": tokens,
            "by_provider": dict(sorted(by_provider.items())),
            "by_model": dict(sorted(by_model.items())),
            "by_key": dict(sorted(by_key.items())),
            "latency": _percentiles(latencies),
        }


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {"p50": 0.0, "p90": 0.0, "p95": 0.0, "p99": 0.0}
    ordered = sorted(values)

    def at(p: float) -> float:
        return round(ordered[min(len(ordered) - 1, int(len(ordered) * p))], 4)

    return {"p50": at(0.5), "p90": at(0.9), "p95": at(0.95), "p99": at(0.99)}
