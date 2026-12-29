"""Tests for Milestone 6.3 observability, redaction, percentiles, and synthetic benchmarks."""

from __future__ import annotations

import logging

import pytest
from app.core.logging import CorrelationAndRedactionFilter, redact_sensitive_text
from app.core.observability import (
    MetricsCollector,
    compute_percentile,
    request_id_var,
    summarize_latencies,
)
from app.evaluation.benchmark import run_benchmark
from fastapi.testclient import TestClient


def test_percentile_and_latency_summary_math() -> None:
    assert compute_percentile([], 50.0) is None
    assert compute_percentile([42.0], 95.0) == 42.0
    assert compute_percentile([10.0, 20.0, 30.0, 40.0], 50.0) == pytest.approx(25.0)
    assert compute_percentile([1.0, 2.0, 3.0, 4.0, 5.0], 95.0) == pytest.approx(4.8)

    with pytest.raises(ValueError):
        compute_percentile([1.0], 101.0)

    summary = summarize_latencies([10.0, 20.0, 30.0])
    assert summary.count == 3
    assert summary.avg_ms == 20.0
    assert summary.p50_ms == 20.0
    assert summary.min_ms == 10.0
    assert summary.max_ms == 30.0


def test_log_redaction_and_correlation_id_filter() -> None:
    raw = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc password=supersecret api_key=sk-12345"
    redacted = redact_sensitive_text(raw)
    assert "supersecret" not in redacted
    assert "sk-12345" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "[REDACTED]" in redacted

    tok = request_id_var.set("req-test-42")
    try:
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="token=secretvalue",
            args=(),
            exc_info=None,
        )
        flt = CorrelationAndRedactionFilter()
        assert flt.filter(record) is True
        assert record.request_id == "req-test-42"  # type: ignore[attr-defined]
        assert "secretvalue" not in str(record.msg)
    finally:
        request_id_var.reset(tok)


def test_request_id_middleware_and_metrics_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc-123"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "trace-abc-123"

    # Unsafe inbound request ID is replaced
    resp2 = client.get("/api/v1/health", headers={"X-Request-ID": "bad\nheader"})
    assert resp2.headers["X-Request-ID"] != "bad\nheader"

    metrics = client.get("/api/v1/health/metrics")
    assert metrics.status_code == 200
    body = metrics.json()
    assert "counters" in body
    assert "latencies" in body
    assert body["counters"]["http_requests_total"] >= 2


def test_metrics_collector_and_benchmark_runner() -> None:
    collector = MetricsCollector(max_samples=5)
    collector.increment("test_hits")
    collector.record_latency("retrieval_ms", 10.0)
    collector.record_latency("retrieval_ms", -5.0)  # ignored
    snap = collector.snapshot()
    assert snap["counters"]["test_hits"] == 1
    assert snap["latencies"]["retrieval_ms"]["count"] == 1

    bench = run_benchmark("sum_loop", lambda: sum(range(100)), iterations=10, warmup=1)
    assert bench.iterations == 10
    assert bench.avg_ms >= 0.0
    assert bench.p95_ms >= bench.p50_ms
    assert bench.throughput_qps > 0.0
