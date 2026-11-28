"""Rate limits and daily token budgets. All clocks are injectable so tests stay instant."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Callable


class TokenBucket:
    def __init__(self, rate: float, capacity: float | None = None, clock: Callable[[], float] = time.monotonic):
        if rate <= 0:
            raise ValueError("rate must be > 0")
        self.rate = rate
        self.capacity = capacity if capacity is not None else rate
        self._tokens = self.capacity
        self._last = clock()
        self._clock = clock

    def allow(self, cost: float = 1.0) -> bool:
        now = self._clock()
        elapsed = max(0.0, now - self._last)
        self._last = now
        self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
        if self._tokens >= cost:
            self._tokens -= cost
            return True
        return False


class SlidingWindow:
    def __init__(self, limit: int, window: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.limit = limit
        self.window = window
        self._clock = clock
        self._hits: deque[float] = deque()

    def allow(self) -> bool:
        now = self._clock()
        while self._hits and self._hits[0] <= now - self.window:
            self._hits.popleft()
        if len(self._hits) >= self.limit:
            return False
        self._hits.append(now)
        return True


class Budget:
    def __init__(self, limits: dict[str, int]):
        self.limits = {str(k): int(v) for k, v in limits.items()}
        self._used: dict[str, int] = defaultdict(int)

    def check(self, key: str, tokens: int) -> bool:
        limit = self.limits.get(key)
        return limit is None or self._used[key] + tokens <= limit

    def record(self, key: str, tokens: int) -> None:
        self._used[key] += tokens

    def remaining(self, key: str) -> int | None:
        limit = self.limits.get(key)
        return None if limit is None else max(0, limit - self._used[key])
