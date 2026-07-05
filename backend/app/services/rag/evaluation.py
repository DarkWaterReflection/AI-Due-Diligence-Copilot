"""Retrieval-quality evaluation for the ADR.

Provides a fully synthetic, label-free harness: for a sample of indexed chunks
we build a pseudo-query from each chunk's salient terms and check whether the
source chunk is retrieved (self-retrieval). This yields hit_rate@k and MRR with
no human annotations — ideal for a fresh per-session data room — plus latency
statistics measured over the actual retrieval calls. Any explicit ``queries``
passed in are also timed so real-world latency is reflected.

Metrics returned (all floats):
- ``hit_rate@k``       fraction of synthetic queries whose gold chunk is in top-k
- ``mrr``              mean reciprocal rank of the gold chunk
- ``num_synthetic``    number of synthetic queries evaluated
- ``num_queries``      number of explicit queries timed
- ``k``                the top-k used
- ``avg_latency_ms``   mean retrieval latency
- ``p95_latency_ms``   95th-percentile retrieval latency
- ``fallback_embeddings`` 1.0 if the hashing fallback embedder is active else 0.0
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Sequence

logger = logging.getLogger(__name__)

_MAX_SYNTHETIC = 25
_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is",
    "are", "was", "were", "be", "as", "at", "by", "this", "that", "it", "from",
    "we", "our", "their", "its", "has", "have", "will", "which", "than",
}
_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-]+")


def _pseudo_query(text: str, max_terms: int = 12) -> str:
    """Build a query from a chunk: salient, non-stopword terms in order."""
    terms: list[str] = []
    seen: set[str] = set()
    for w in _WORD_RE.findall(text):
        lw = w.lower()
        if lw in _STOPWORDS or lw in seen or len(lw) < 3:
            continue
        seen.add(lw)
        terms.append(w)
        if len(terms) >= max_terms:
            break
    return " ".join(terms) if terms else text[:120]


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round((pct / 100.0) * (len(ordered) - 1))))
    return ordered[idx]


async def evaluate_retrieval(
    service: Any,
    session_id: str,
    queries: Sequence[str],
    top_k: int = 8,
) -> dict[str, float]:
    """Run synthetic self-retrieval eval plus latency timing.

    ``service`` must expose ``indexed_chunks(session_id)`` and an async
    ``hybrid_search(query, session_id, top_k)``.
    """
    chunks = service.indexed_chunks(session_id)
    latencies: list[float] = []

    # Sample chunks evenly across the corpus for synthetic queries.
    sample = chunks
    if len(chunks) > _MAX_SYNTHETIC:
        step = len(chunks) / _MAX_SYNTHETIC
        sample = [chunks[int(i * step)] for i in range(_MAX_SYNTHETIC)]

    hits = 0
    reciprocal_sum = 0.0
    evaluated = 0
    for chunk in sample:
        query = _pseudo_query(chunk.text)
        if not query.strip():
            continue
        start = time.perf_counter()
        results = await service.hybrid_search(query, session_id, top_k=top_k)
        latencies.append((time.perf_counter() - start) * 1000.0)
        evaluated += 1
        rank = _rank_of(results, chunk.id)
        if rank is not None and rank < top_k:
            hits += 1
            reciprocal_sum += 1.0 / (rank + 1)

    # Time explicit queries too (no gold labels -> latency only).
    for q in queries:
        if not q or not q.strip():
            continue
        start = time.perf_counter()
        await service.hybrid_search(q, session_id, top_k=top_k)
        latencies.append((time.perf_counter() - start) * 1000.0)

    hit_rate = hits / evaluated if evaluated else 0.0
    mrr = reciprocal_sum / evaluated if evaluated else 0.0
    fallback = 0.0
    embedder = getattr(service, "_embedder", None)
    if embedder is not None and getattr(embedder, "is_fallback", False):
        fallback = 1.0

    return {
        "hit_rate@k": round(hit_rate, 4),
        "mrr": round(mrr, 4),
        "num_synthetic": float(evaluated),
        "num_queries": float(len([q for q in queries if q and q.strip()])),
        "k": float(top_k),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 3) if latencies else 0.0,
        "p95_latency_ms": round(_percentile(latencies, 95), 3),
        "fallback_embeddings": fallback,
    }


def _rank_of(results: list, chunk_id: str):
    for i, r in enumerate(results):
        if r.chunk.id == chunk_id:
            return i
    return None
