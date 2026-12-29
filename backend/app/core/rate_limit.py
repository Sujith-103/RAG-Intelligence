"""Rate-limiter abstraction and thread-safe single-instance implementation."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from typing import Protocol

from fastapi import Request, status

from app.core.errors import AppError
from app.core.observability import metrics_collector


class RateLimiter(Protocol):
    """Contract for pluggable rate limiters (in-memory single-node or Redis-backed)."""

    def check(self, key: str) -> int | None:
        """Record an attempt for key. Returns retry-after seconds if blocked."""
        ...

    def reset(self) -> None:
        """Clear stored rate-limit state (primarily for tests)."""
        ...


class SlidingWindowRateLimiter:
    """Bounded in-memory per-key sliding-window rate limiter.

    Suitable for single-process deployments, local development, and testing.
    Swap with a Redis-backed RateLimiter when running multiple API replicas.
    """

    def __init__(
        self,
        max_requests: int,
        window_seconds: int,
        *,
        max_keys: int = 10_000,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max(1, max_keys)
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def _prune_expired(self, cutoff: float) -> None:
        stale_keys = [
            key
            for key, bucket in self._buckets.items()
            if not bucket or bucket[-1] <= cutoff
        ]
        for key in stale_keys:
            del self._buckets[key]

    def check(self, key: str) -> int | None:
        """Record an attempt for key. Returns retry-after seconds if blocked."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if key not in self._buckets and len(self._buckets) >= self.max_keys:
                self._prune_expired(cutoff)
                if len(self._buckets) >= self.max_keys:
                    # Evict the bucket with the oldest last-seen timestamp to bound memory.
                    oldest_key = min(
                        self._buckets,
                        key=lambda k: self._buckets[k][-1] if self._buckets[k] else 0.0,
                    )
                    del self._buckets[oldest_key]

            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                return retry_after
            bucket.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def tracked_key_count(self) -> int:
        with self._lock:
            return len(self._buckets)


def get_client_identifier(request: Request) -> str:
    """Extract client IP safely without trusting unverified forwarded headers.

    Only honors X-Forwarded-For when `trust_proxy_headers=True` AND the direct
    peer IP is explicitly listed in `trusted_proxy_ips`. In that case, walks
    from the right to return the first non-proxy client hop.
    """
    peer_host = request.client.host if request.client and request.client.host else "unknown"
    settings = getattr(request.app.state, "settings", None)
    if (
        settings is not None
        and getattr(settings, "trust_proxy_headers", False)
        and peer_host in getattr(settings, "trusted_proxy_ip_set", frozenset())
    ):
        forwarded_for = request.headers.get("X-Forwarded-For", "")
        if forwarded_for:
            hops = [hop.strip() for hop in forwarded_for.split(",") if hop.strip()]
            trusted = settings.trusted_proxy_ip_set
            for hop in reversed(hops):
                if hop not in trusted:
                    return hop[:64]
            if hops:
                return hops[0][:64]
    return peer_host


def build_rate_limit_key(
    scope: str,
    request: Request,
    *,
    user_id: uuid.UUID | None = None,
) -> str:
    """Build a scoped rate-limit key preferring authenticated user ID over client IP."""
    if user_id is not None:
        return f"{scope}:user:{user_id}"
    return f"{scope}:ip:{get_client_identifier(request)}"


def enforce_rate_limit(limiter: RateLimiter, key: str) -> None:
    """Raise HTTP 429 AppError if the rate limit is exceeded."""
    retry_after = limiter.check(key)
    if retry_after is not None:
        metrics_collector.increment("rate_limit_exceeded")
        raise AppError(
            "Too many requests. Please try again later.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="rate_limit_exceeded",
            headers={"Retry-After": str(retry_after)},
        )
