"""Hybrid RAG service: dense + BM25 retrieval fused with Reciprocal Rank Fusion.

This is the concrete :class:`RAGService`. It wires together the chunker, the
embedder, the vector store and the lexical index, and produces
:class:`RetrievalResult` objects each carrying a populated :class:`Citation`.

Retrieval design:
- ``search`` — dense semantic search only.
- ``hybrid_search`` — runs the dense and BM25 legs independently (each with the
  same metadata filters), then fuses their rankings with RRF (constant k=60).
  RRF is robust to the two legs' incomparable score scales (cosine vs BM25) and
  needs no per-corpus tuning, which suits a fresh data room per session.
- Every result's citation snippet is capped at 300 characters.
"""

from __future__ import annotations

import logging
import os
from typing import Optional, Sequence

from ...models.chunk import Chunk, RetrievalResult
from ...models.document import ParsedDocument
from ..interfaces import RAGService
from .chunking import DocumentChunker
from .embeddings import Embedder, create_embedder
from .evaluation import evaluate_retrieval
from .lexical import LexicalIndex
from .vectorstore import VectorStore, create_vector_store

logger = logging.getLogger(__name__)

RRF_K = 60
SNIPPET_MAX = 300


def _snippet(text: str, limit: int = SNIPPET_MAX) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _result_from(chunk: Chunk, score: float, dense=None, lexical=None) -> RetrievalResult:
    citation = chunk.to_citation(snippet=_snippet(chunk.text))
    return RetrievalResult(
        chunk=chunk,
        score=score,
        dense_score=dense,
        lexical_score=lexical,
        citation=citation,
    )


class HybridRAGService(RAGService):
    """Chunking + embeddings + hybrid (dense + BM25) retrieval with citations."""

    def __init__(
        self,
        embedder: Optional[Embedder] = None,
        vector_store: Optional[VectorStore] = None,
        lexical_index: Optional[LexicalIndex] = None,
        chunker: Optional[DocumentChunker] = None,
    ) -> None:
        self._embedder = embedder or create_embedder()
        # Vector store needs the embedding dim; resolve it lazily-safe here.
        self._vector = vector_store or create_vector_store(self._embedder.dim)
        self._lexical = lexical_index or LexicalIndex()
        self._chunker = chunker or DocumentChunker()

    # -- indexing -----------------------------------------------------------

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        return self._chunker.chunk(document)

    async def index(self, chunks: Sequence[Chunk], session_id: str) -> int:
        chunk_list = list(chunks)
        if not chunk_list:
            return 0
        vectors = self._embedder.embed([c.text for c in chunk_list])
        self._vector.upsert(session_id, chunk_list, vectors)
        self._lexical.add(session_id, chunk_list)
        logger.info(
            "Indexed %d chunks for session %s (fallback_embed=%s).",
            len(chunk_list),
            session_id,
            self._embedder.is_fallback,
        )
        return len(chunk_list)

    # -- retrieval ----------------------------------------------------------

    async def search(
        self,
        query: str,
        session_id: str,
        top_k: int = 8,
        filters: Optional[dict] = None,
    ) -> list[RetrievalResult]:
        qvec = self._embedder.embed_query(query)
        hits = self._vector.search(session_id, qvec, top_k=top_k, filters=filters)
        return [_result_from(c, s, dense=s) for c, s in hits]

    async def hybrid_search(
        self,
        query: str,
        session_id: str,
        top_k: int = 8,
        filters: Optional[dict] = None,
    ) -> list[RetrievalResult]:
        # Over-fetch each leg so fusion has candidates beyond the top_k cut.
        fetch = max(top_k * 3, top_k)
        qvec = self._embedder.embed_query(query)
        dense_hits = self._vector.search(session_id, qvec, top_k=fetch, filters=filters)
        lexical_hits = self._lexical.search(
            session_id, query, top_k=fetch, filters=filters
        )
        return self._fuse(dense_hits, lexical_hits, top_k)

    def _fuse(
        self,
        dense_hits: list[tuple[Chunk, float]],
        lexical_hits: list[tuple[Chunk, float]],
        top_k: int,
    ) -> list[RetrievalResult]:
        """Reciprocal Rank Fusion of the two ranked legs (constant k=60)."""
        fused: dict[str, float] = {}
        chunks: dict[str, Chunk] = {}
        dense_scores: dict[str, float] = {}
        lexical_scores: dict[str, float] = {}

        for rank, (chunk, score) in enumerate(dense_hits):
            fused[chunk.id] = fused.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank + 1)
            chunks[chunk.id] = chunk
            dense_scores[chunk.id] = score
        for rank, (chunk, score) in enumerate(lexical_hits):
            fused[chunk.id] = fused.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank + 1)
            chunks.setdefault(chunk.id, chunk)
            lexical_scores[chunk.id] = score

        ordered = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)
        results: list[RetrievalResult] = []
        for chunk_id, fscore in ordered[:top_k]:
            results.append(
                _result_from(
                    chunks[chunk_id],
                    fscore,
                    dense=dense_scores.get(chunk_id),
                    lexical=lexical_scores.get(chunk_id),
                )
            )
        return results

    # -- evaluation ---------------------------------------------------------

    async def evaluate(
        self, queries: Sequence[str], session_id: str
    ) -> dict[str, float]:
        top_k = int(os.getenv("RAG_EVAL_TOP_K", "8"))
        return await evaluate_retrieval(
            self, session_id, list(queries), top_k=top_k
        )

    # -- introspection (used by eval / callers) -----------------------------

    def indexed_chunks(self, session_id: str) -> list[Chunk]:
        idx = self._lexical._sessions.get(session_id)  # noqa: SLF001
        return list(idx.chunks) if idx else []


def create_rag_service() -> RAGService:
    """Binding entry point: build the default hybrid RAG service from env."""
    return HybridRAGService()
