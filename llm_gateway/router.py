"""Provider selection, failover and per-provider health tracking."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Iterable, TypeVar

from .config import Provider

T = TypeVar("T")


@dataclass
class _Health:
    failures: int = 0
    latency: float = 0.0
    cooldown_until: float = 0.0

    def record(self, ok: bool, latency: float, now: float) -> None:
        self.latency = self.latency * 0.7 + latency * 0.3 if self.latency else latency
        if ok:
            self.failures = 0
        else:
            self.failures += 1
            self.cooldown_until = now + min(60.0, 2.0**min(self.failures, 6))


@dataclass
class Router:
    providers: list[Provider]
    policy: str = "priority"  # priority | latency
    _health: dict[str, _Health] = field(default_factory=dict, repr=False)
    _clock: Callable[[], float] = field(default=time.monotonic, repr=False)

    def _health_of(self, name: str) -> _Health:
        return self._health.setdefault(name, _Health())

    def select(self, model: str, exclude: Iterable[str] = ()) -> Provider | None:
        excluded = set(exclude)
        now = self._clock()
        choices = [
            p
            for p in self.providers
            if p.supports(model) and p.name not in excluded and self._health_of(p.name).cooldown_until <= now
        ]
        if not choices:
            return None
        if self.policy == "latency":
            return min(choices, key=lambda p: (self._health_of(p.name).latency or 1e9, p.priority))
        return min(choices, key=lambda p: (p.priority, self._health_of(p.name).failures, p.name))

    def record(self, provider: Provider, ok: bool, latency: float) -> None:
        self._health_of(provider.name).record(ok, latency, self._clock())

    def call(self, model: str, action: Callable[[Provider], T], attempts: int | None = None) -> T:
        """Try providers in policy order until one succeeds. ``action`` must raise on failure."""
        tried: list[str] = []
        for _ in range(attempts or len(self.providers)):
            provider = self.select(model, tried)
            if provider is None:
                break
            tried.append(provider.name)
            start = self._clock()
            try:
                result = action(provider)
            except Exception:
                self.record(provider, False, self._clock() - start)
                continue
            self.record(provider, True, self._clock() - start)
            return result
        raise RuntimeError(f"no provider could serve {model!r}; tried: {', '.join(tried) or 'none'}")
