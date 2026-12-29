"""Lightweight thread-safe operational metrics collector and request correlation context."""

from __future__ import annotations

import contextvars
import math
import threading
from collections import deque
from dataclasses import dataclass

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_MAX_SAMPLES = 500


def compute_percentile(values: list[float], percentile: float) -> float | None:
    """Linear-interpolated percentile over a numeric list in [0, 100]."""
    if not values:
        return None
    if not (0.0 <= percentile <= 100.0):
        raise ValueError("percentile must be between 0.0 and 100.0.")
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    rank = (percentile / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return round(ordered[low], 4)
    fraction = rank - low
    return round(ordered[low] + (ordered[high] - ordered[low]) * fraction, 4)


@dataclass(frozen=True)
class LatencySummary:
    count: int
    avg_ms: float | None
    p50_ms: float | None
    p95_ms: float | None
    min_ms: float | None
    max_ms: float | None

    def to_dict(self) -> dict[str, int | float | None]:
        return {
            "count": self.count,
            "avg_ms": self.avg_ms,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "min_ms": self.min_ms,
            "max_ms": self.max_ms,
        }


def summarize_latencies(samples: list[float]) -> LatencySummary:
    if not samples:
        return LatencySummary(0, None, None, None, None, None)
    return LatencySummary(
        count=len(samples),
        avg_ms=round(sum(samples) / len(samples), 4),
        p50_ms=compute_percentile(samples, 50.0),
        p95_ms=compute_percentile(samples, 95.0),
        min_ms=round(min(samples), 4),
        max_ms=round(max(samples), 4),
    )


class MetricsCollector:
    """In-process bounded observability collector (never stores sensitive payloads)."""

    def __init__(self, *, max_samples: int = _MAX_SAMPLES) -> None:
        self._max_samples = max_samples
        self._lock = threading.Lock()
        self._counters: dict[str, int] = {}
        self._timings: dict[str, deque[float]] = {}

    def increment(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + value

    def record_latency(self, name: str, duration_ms: float) -> None:
        if duration_ms < 0 or not math.isfinite(duration_ms):
            return
        with self._lock:
            bucket = self._timings.get(name)
            if bucket is None:
                bucket = deque(maxlen=self._max_samples)
                self._timings[name] = bucket
            bucket.append(float(duration_ms))

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            counters = dict(sorted(self._counters.items()))
            latencies = {
                name: summarize_latencies(list(bucket)).to_dict()
                for name, bucket in sorted(self._timings.items())
            }
        return {"counters": counters, "latencies": latencies}

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._timings.clear()


metrics_collector = MetricsCollector()
