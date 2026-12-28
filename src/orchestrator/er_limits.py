"""B5 limits package — per-registration admission control.

Ruling 3b says the caps are ADAPTABLE, so every number here comes from the
registration's ``limits`` record (B3), never from this module's defaults:
the DEFAULT is OFF (``None``) for rate/concurrency — matching the contract's
"we expect no rate limiting" baseline, so an unregistered deployment behaves
byte-identically — while the item-size clamp defaults to the ratified 64 KB
and the request timeout to 10 s.

Typed answers the contract promises it will honor: 429 + ``Retry-After``
when rate/concurrency is saturated. The 504 timeout and the memory-guard
refusal live where they can actually fire (route handler / index rebuild),
and read their values from the same record.

This module is transport-free and clock-injectable: the acceptance tests
move time, they don't sleep.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any


class RateLimited(Exception):
    """429 admission: the caller answers with Retry-After seconds."""

    def __init__(self, retry_after_s: float):
        self.retry_after_s = max(1.0, retry_after_s)
        super().__init__(f"rate limit reached; retry after {self.retry_after_s}s")


@dataclass
class RateGate:
    """Token bucket: ``rps`` refills per second, burst capacity = rps
    (one second's worth — simple and predictable for the retry loop the
    client already implements). ``clock`` injectable for tests."""

    rps: float
    clock: Any = time.monotonic
    _tokens: float = field(init=False)
    _last: float = field(init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    def __post_init__(self) -> None:
        self._tokens = float(self.rps)
        self._last = float(self.clock())

    def try_acquire(self) -> None:
        with self._lock:
            now = float(self.clock())
            self._tokens = min(float(self.rps), self._tokens + (now - self._last) * self.rps)
            self._last = now
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return
            deficit = 1.0 - self._tokens
            raise RateLimited(deficit / self.rps)


class ConcurrencyGate:
    """Counting semaphore with NO wait: saturated ⇒ 429 immediately (the
    client's Retry-After loop IS the queue — making it wait in-process would
    hold the uvicorn worker thread and turn backpressure into a hang)."""

    def __init__(self, max_inflight: int):
        self._sem = threading.Semaphore(max(1, int(max_inflight)))

    def try_acquire(self) -> None:
        if not self._sem.acquire(blocking=False):
            raise RateLimited(1.0)

    def release(self) -> None:
        self._sem.release()


class Admission:
    """The per-registration bundle: created once per registration from its
    ``limits`` record; ``None`` members mean 'no limit' (shipped behavior).
    ``unlimited`` is the shared instance unregistered traffic uses."""

    def __init__(self, limits: dict[str, Any]):
        rps = limits.get("rate_rps")
        conc = limits.get("concurrency")
        self.rate: RateGate | None = RateGate(float(rps)) if rps else None
        self.concurrency: ConcurrencyGate | None = ConcurrencyGate(int(conc)) if conc else None
        self.max_item_bytes: int = int(limits.get("max_item_bytes") or 0) or 65536
        self.timeout_s: float = float(limits.get("timeout_s") or 0) or 10.0
        # B5 memory guard: measured refusal threshold for the per-batch
        # full-table index rebuild; None until the curve lands (then the
        # measured value ships HERE, via the registration limits — never a
        # fitted constant in the rebuild code).
        self.max_index_rows: int | None = (
            int(limits["max_index_rows"]) if limits.get("max_index_rows") else None
        )

    def enter(self) -> str | None:
        """Acquire admission; returns the token to hand to ``exit``
        ('c' when the concurrency slot was taken, None when nothing to
        release). Raises RateLimited (→ typed 429 + Retry-After)."""
        if self.rate is not None:
            self.rate.try_acquire()
        if self.concurrency is not None:
            self.concurrency.try_acquire()
            return "c"
        return None

    def exit(self, token: str | None) -> None:
        if token == "c" and self.concurrency is not None:
            self.concurrency.release()


UNLIMITED = Admission({})  # the knob-off shape: nothing rate-limits
