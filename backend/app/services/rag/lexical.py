"""Lexical BM25 retrieval, per session, held in memory.

Wraps ``rank_bm25`` (BM25Okapi). ``rank_bm25`` has no incremental add, so each
session keeps its tokenised corpus and chunk list and the index is rebuilt when
new chunks are added. A tiny hand-rolled BM25 fallback keeps the pipeline
working if ``rank_bm25`` is unavailable, so hybrid search never loses its lexical
leg offline.
"""

from __future__ import annotations

import logging
import math
import re
from typing import Optional

from ...models.chunk import Chunk

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _matches(payload: dict, filters: Optional[dict]) -> bool:
    if not filters:
        return True
    for key, want in filters.items():
        if want is None:
            continue
        have = payload.get(key)
        if isinstance(want, (list, tuple, set)):
            if have not in want:
                return False
        elif have != want:
            return False
    return True


class _SessionIndex:
    """BM25 over one session's chunks; rebuilt on mutation."""

    def __init__(self) -> None:
        self.chunks: list[Chunk] = []
        self.corpus: list[list[str]] = []
        self._bm25 = None
        self._use_rank_bm25 = True
        # Fallback statistics (only populated when rank_bm25 is missing).
        self._df: dict[str, int] = {}
        self._avgdl = 0.0

    def add(self, chunks: list[Chunk]) -> None:
        for c in chunks:
            self.chunks.append(c)
            self.corpus.append(tokenize(c.text))
        self._rebuild()

    def _rebuild(self) -> None:
        if not self.corpus:
            self._bm25 = None
            return
        try:
            from rank_bm25 import BM25Okapi  # local import: optional dep

            self._bm25 = BM25Okapi(self.corpus)
            self._use_rank_bm25 = True
        except Exception as exc:  # noqa: BLE001 - degrade to builtin BM25
            if self._use_rank_bm25:
                logger.warning(
                    "rank_bm25 unavailable (%s); using builtin BM25 fallback.", exc
                )
            self._use_rank_bm25 = False
            self._build_fallback()

    def _build_fallback(self) -> None:
        self._df = {}
        total = 0
        for doc in self.corpus:
            total += len(doc)
            for term in set(doc):
                self._df[term] = self._df.get(term, 0) + 1
        self._avgdl = total / len(self.corpus) if self.corpus else 0.0

    def scores(self, query_tokens: list[str]) -> list[float]:
        if not self.corpus:
            return []
        if self._use_rank_bm25 and self._bm25 is not None:
            return list(self._bm25.get_scores(query_tokens))
        return self._fallback_scores(query_tokens)

    def _fallback_scores(
        self, query_tokens: list[str], k1: float = 1.5, b: float = 0.75
    ) -> list[float]:
        n = len(self.corpus)
        scores = [0.0] * n
        for i, doc in enumerate(self.corpus):
            if not doc:
                continue
            dl = len(doc)
            freqs: dict[str, int] = {}
            for t in doc:
                freqs[t] = freqs.get(t, 0) + 1
            score = 0.0
            for term in query_tokens:
                if term not in freqs:
                    continue
                df = self._df.get(term, 0)
                idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
                tf = freqs[term]
                denom = tf + k1 * (1 - b + b * (dl / (self._avgdl or 1.0)))
                score += idf * (tf * (k1 + 1)) / (denom or 1.0)
            scores[i] = score
        return scores


class LexicalIndex:
    """Holds one BM25 index per session id."""

    def __init__(self) -> None:
        self._sessions: dict[str, _SessionIndex] = {}

    def add(self, session_id: str, chunks: list[Chunk]) -> int:
        idx = self._sessions.setdefault(session_id, _SessionIndex())
        idx.add(chunks)
        return len(chunks)

    def search(
        self,
        session_id: str,
        query: str,
        top_k: int = 8,
        filters: Optional[dict] = None,
    ) -> list[tuple[Chunk, float]]:
        idx = self._sessions.get(session_id)
        if idx is None or not idx.chunks:
            return []
        scores = idx.scores(tokenize(query))
        ranked: list[tuple[Chunk, float]] = []
        for chunk, score in zip(idx.chunks, scores):
            if score <= 0.0:
                continue
            if not _matches(chunk.metadata, filters):
                continue
            ranked.append((chunk, float(score)))
        ranked.sort(key=lambda t: t[1], reverse=True)
        return ranked[:top_k]

    def count(self, session_id: str) -> int:
        idx = self._sessions.get(session_id)
        return len(idx.chunks) if idx else 0
