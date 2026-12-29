"""Repeatable synthetic benchmarking helpers (zero external downloads or API calls)."""

from __future__ import annotations

import time
import tracemalloc
from collections.abc import Callable
from dataclasses import dataclass

from app.core.observability import compute_percentile


@dataclass(frozen=True)
class BenchmarkResult:
    """Measured latency, throughput, and peak memory for a named configuration."""

    name: str
    iterations: int
    avg_ms: float
    p50_ms: float
    p95_ms: float
    min_ms: float
    max_ms: float
    throughput_qps: float
    peak_memory_kb: float

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "iterations": self.iterations,
            "avg_ms": self.avg_ms,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "min_ms": self.min_ms,
            "max_ms": self.max_ms,
            "throughput_qps": self.throughput_qps,
            "peak_memory_kb": self.peak_memory_kb,
        }


def run_benchmark(
    name: str,
    fn: Callable[[], object],
    *,
    iterations: int = 30,
    warmup: int = 3,
) -> BenchmarkResult:
    """Execute a synchronous callable repeatedly and report real measured statistics."""
    if iterations < 1:
        raise ValueError("iterations must be >= 1.")
    for _ in range(max(0, warmup)):
        fn()

    samples: list[float] = []
    tracemalloc.start()
    total_start = time.perf_counter()
    try:
        for _ in range(iterations):
            t0 = time.perf_counter()
            fn()
            samples.append((time.perf_counter() - t0) * 1000.0)
        total_s = max(time.perf_counter() - total_start, 1e-9)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    avg = sum(samples) / len(samples)
    p50 = compute_percentile(samples, 50.0) or avg
    p95 = compute_percentile(samples, 95.0) or avg
    return BenchmarkResult(
        name=name,
        iterations=iterations,
        avg_ms=round(avg, 4),
        p50_ms=round(p50, 4),
        p95_ms=round(p95, 4),
        min_ms=round(min(samples), 4),
        max_ms=round(max(samples), 4),
        throughput_qps=round(iterations / total_s, 2),
        peak_memory_kb=round(peak / 1024.0, 2),
    )
