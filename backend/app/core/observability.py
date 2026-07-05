"""Observability: metrics registry, middleware and helpers.

A single process-wide ``MetricsRegistry`` accumulates the metrics named in the
spec (processing time, retrieval latency, LLM latency, token usage, estimated
cost, risk distribution, evidence coverage, confidence scores). Routes update
it directly; the middleware records per-request wall time. ``GET /metrics``
projects the registry into a ``MetricsResponse``.

The registry is intentionally in-memory and thread-safe for a single instance.
Multi-instance aggregation is an ADR item (export to a real metrics backend).
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from typing import Iterator, Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from ..models.api import MetricsResponse, UsageStats


class _Running:
    """A running mean/sum accumulator."""

    __slots__ = ("count", "total")

    def __init__(self) -> None:
        self.count = 0
        self.total = 0.0

    def add(self, value: float) -> None:
        self.count += 1
        self.total += value

    @property
    def avg(self) -> float:
        return self.total / self.count if self.count else 0.0


class MetricsRegistry:
    """Thread-safe accumulator for application observability metrics."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._request_time = _Running()
        self._processing_time = _Running()
        self._retrieval_latency = _Running()
        self._llm_latency = _Running()
        self._confidence = _Running()
        self._evidence_coverage = _Running()
        self._documents_processed = 0
        self._total_input_tokens = 0
        self._total_output_tokens = 0
        self._estimated_cost_usd = 0.0
        self._risk_distribution: dict[str, int] = defaultdict(int)

    # --- Recording -----------------------------------------------------------

    def record_request(self, duration_ms: float) -> None:
        with self._lock:
            self._request_time.add(duration_ms)

    def record_processing(self, duration_ms: float, documents: int = 0) -> None:
        with self._lock:
            self._processing_time.add(duration_ms)
            self._documents_processed += documents

    def record_retrieval(self, latency_ms: float) -> None:
        with self._lock:
            self._retrieval_latency.add(latency_ms)

    def record_llm(self, usage: UsageStats) -> None:
        with self._lock:
            if usage.latency_ms:
                self._llm_latency.add(usage.latency_ms)
            self._total_input_tokens += usage.input_tokens
            self._total_output_tokens += usage.output_tokens
            self._estimated_cost_usd += usage.estimated_cost_usd

    def record_risk_distribution(self, distribution: dict[str, int]) -> None:
        with self._lock:
            for severity, count in distribution.items():
                self._risk_distribution[severity] += count

    def record_confidence(self, score: float) -> None:
        with self._lock:
            self._confidence.add(score)

    def record_evidence_coverage(self, coverage: float) -> None:
        with self._lock:
            self._evidence_coverage.add(coverage)

    # --- Projection ----------------------------------------------------------

    def snapshot(self) -> MetricsResponse:
        with self._lock:
            return MetricsResponse(
                documents_processed=self._documents_processed,
                avg_processing_ms=round(self._processing_time.avg, 2),
                avg_retrieval_latency_ms=round(self._retrieval_latency.avg, 2),
                avg_llm_latency_ms=round(self._llm_latency.avg, 2),
                total_input_tokens=self._total_input_tokens,
                total_output_tokens=self._total_output_tokens,
                estimated_cost_usd=round(self._estimated_cost_usd, 6),
                risk_distribution=dict(self._risk_distribution),
                evidence_coverage=(
                    round(self._evidence_coverage.avg, 4)
                    if self._evidence_coverage.count
                    else None
                ),
                avg_confidence_score=(
                    round(self._confidence.avg, 2) if self._confidence.count else None
                ),
                uptime_seconds=round(time.time() - self._started_at, 1),
            )


_registry: Optional[MetricsRegistry] = None
_registry_lock = threading.Lock()


def get_metrics() -> MetricsRegistry:
    """Return the process-wide metrics registry singleton."""
    global _registry
    if _registry is None:
        with _registry_lock:
            if _registry is None:
                _registry = MetricsRegistry()
    return _registry


@contextmanager
def track_latency(kind: str) -> Iterator[None]:
    """Time a code block and record it under ``kind`` ('retrieval' | 'processing').

    LLM latency is recorded via ``record_llm`` from ``UsageStats`` instead.
    """
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        registry = get_metrics()
        if kind == "retrieval":
            registry.record_retrieval(elapsed_ms)
        elif kind == "processing":
            registry.record_processing(elapsed_ms)


class MetricsMiddleware(BaseHTTPMiddleware):
    """Records per-request wall-clock time into the metrics registry."""

    async def dispatch(self, request: Request, call_next) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        get_metrics().record_request(elapsed_ms)
        response.headers["X-Process-Time-ms"] = f"{elapsed_ms:.2f}"
        return response
