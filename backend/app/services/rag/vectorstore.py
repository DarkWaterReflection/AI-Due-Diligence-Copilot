"""Vector store abstraction with two interchangeable backends.

- :class:`InMemoryStore` — pure-Python cosine similarity, per-session chunk
  lists. Zero external services; used for tests and when ``QDRANT_URL`` is unset.
- :class:`QdrantStore` — a single Qdrant collection with ``session_id`` in the
  payload so many sessions share one collection and are isolated by filter.

Both accept a ``filters`` dict (``doc_type``, ``document_id``, ...) matched
against chunk payload metadata, and return ``(Chunk, score)`` tuples where score
is cosine similarity in ``[-1, 1]`` (typically ``[0, 1]`` for normalised text
embeddings).
"""

from __future__ import annotations

import logging
import math
import os
from abc import ABC, abstractmethod
from typing import Optional

from ...models.chunk import Chunk

logger = logging.getLogger(__name__)

_COLLECTION = os.getenv("QDRANT_COLLECTION", "dd_chunks")


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


def _matches(payload: dict, filters: Optional[dict]) -> bool:
    """Return True if payload satisfies every key in ``filters``."""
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


class VectorStore(ABC):
    """Backend-agnostic dense vector store keyed by session."""

    @abstractmethod
    def upsert(
        self, session_id: str, chunks: list[Chunk], vectors: list[list[float]]
    ) -> int:
        """Insert/replace chunk vectors for a session. Returns count upserted."""

    @abstractmethod
    def search(
        self,
        session_id: str,
        query_vector: list[float],
        top_k: int = 8,
        filters: Optional[dict] = None,
    ) -> list[tuple[Chunk, float]]:
        """Return up to ``top_k`` ``(chunk, cosine_score)`` for the session."""

    @abstractmethod
    def count(self, session_id: str) -> int:
        """Number of vectors stored for a session."""


class InMemoryStore(VectorStore):
    """Pure-Python per-session cosine store (no numpy, no external deps)."""

    def __init__(self) -> None:
        # session_id -> {chunk_id: (Chunk, vector)}
        self._data: dict[str, dict[str, tuple[Chunk, list[float]]]] = {}

    def upsert(
        self, session_id: str, chunks: list[Chunk], vectors: list[list[float]]
    ) -> int:
        bucket = self._data.setdefault(session_id, {})
        for chunk, vec in zip(chunks, vectors):
            bucket[chunk.id] = (chunk, vec)
        return len(chunks)

    def search(
        self,
        session_id: str,
        query_vector: list[float],
        top_k: int = 8,
        filters: Optional[dict] = None,
    ) -> list[tuple[Chunk, float]]:
        bucket = self._data.get(session_id)
        if not bucket:
            return []
        scored: list[tuple[Chunk, float]] = []
        for chunk, vec in bucket.values():
            if not _matches(chunk.metadata, filters):
                continue
            scored.append((chunk, _cosine(query_vector, vec)))
        scored.sort(key=lambda t: t[1], reverse=True)
        return scored[:top_k]

    def count(self, session_id: str) -> int:
        return len(self._data.get(session_id, {}))


class QdrantStore(VectorStore):
    """Qdrant-backed store: one collection, ``session_id`` payload filter.

    The collection is created lazily on first upsert once the embedding
    dimension is known. Chunk payloads carry the full chunk plus flattened
    filter fields so metadata filtering works server-side.
    """

    def __init__(self, url: str, dim: int, api_key: Optional[str] = None) -> None:
        from qdrant_client import QdrantClient  # local import: optional dep

        self._client = QdrantClient(url=url, api_key=api_key)
        self._dim = dim
        self._collection = _COLLECTION
        self._ready = False

    def _ensure_collection(self) -> None:
        if self._ready:
            return
        from qdrant_client import models as qm

        exists = self._client.collection_exists(self._collection)
        if not exists:
            self._client.create_collection(
                collection_name=self._collection,
                vectors_config=qm.VectorParams(
                    size=self._dim, distance=qm.Distance.COSINE
                ),
            )
            # Index the fields we filter on for efficient server-side filtering.
            for field in ("session_id", "doc_type", "document_id"):
                try:
                    self._client.create_payload_index(
                        collection_name=self._collection,
                        field_name=field,
                        field_schema=qm.PayloadSchemaType.KEYWORD,
                    )
                except Exception:  # noqa: BLE001 - index may already exist
                    pass
        self._ready = True

    def upsert(
        self, session_id: str, chunks: list[Chunk], vectors: list[list[float]]
    ) -> int:
        if not chunks:
            return 0
        from qdrant_client import models as qm

        self._ensure_collection()
        points = []
        for chunk, vec in zip(chunks, vectors):
            payload = dict(chunk.metadata)
            payload["session_id"] = session_id
            payload["chunk"] = chunk.model_dump(mode="json")
            points.append(
                qm.PointStruct(id=_point_id(chunk.id), vector=vec, payload=payload)
            )
        self._client.upsert(collection_name=self._collection, points=points)
        return len(points)

    def search(
        self,
        session_id: str,
        query_vector: list[float],
        top_k: int = 8,
        filters: Optional[dict] = None,
    ) -> list[tuple[Chunk, float]]:
        from qdrant_client import models as qm

        self._ensure_collection()
        must = [
            qm.FieldCondition(
                key="session_id", match=qm.MatchValue(value=session_id)
            )
        ]
        for key, want in (filters or {}).items():
            if want is None:
                continue
            if isinstance(want, (list, tuple, set)):
                must.append(
                    qm.FieldCondition(key=key, match=qm.MatchAny(any=list(want)))
                )
            else:
                must.append(
                    qm.FieldCondition(key=key, match=qm.MatchValue(value=want))
                )
        hits = self._client.query_points(
            collection_name=self._collection,
            query=query_vector,
            limit=top_k,
            query_filter=qm.Filter(must=must),
            with_payload=True,
        ).points
        results: list[tuple[Chunk, float]] = []
        for h in hits:
            raw = (h.payload or {}).get("chunk")
            if raw is None:
                continue
            results.append((Chunk.model_validate(raw), float(h.score)))
        return results

    def count(self, session_id: str) -> int:
        from qdrant_client import models as qm

        self._ensure_collection()
        res = self._client.count(
            collection_name=self._collection,
            count_filter=qm.Filter(
                must=[
                    qm.FieldCondition(
                        key="session_id", match=qm.MatchValue(value=session_id)
                    )
                ]
            ),
            exact=True,
        )
        return int(res.count)


def _point_id(chunk_id: str) -> str:
    """Qdrant point IDs must be UUID or unsigned int; chunk ids are uuid4 hex."""
    import uuid

    try:
        return str(uuid.UUID(chunk_id))
    except (ValueError, AttributeError):
        return str(uuid.uuid5(uuid.NAMESPACE_OID, str(chunk_id)))


def create_vector_store(dim: int) -> VectorStore:
    """Select a backend from ``QDRANT_URL`` (unset/empty -> in-memory)."""
    url = os.getenv("QDRANT_URL", "").strip()
    if not url:
        logger.info("QDRANT_URL unset; using in-memory vector store.")
        return InMemoryStore()
    try:
        api_key = os.getenv("QDRANT_API_KEY", "").strip() or None
        store = QdrantStore(url=url, dim=dim, api_key=api_key)
        logger.info("Using Qdrant vector store at %s (dim=%d).", url, dim)
        return store
    except Exception as exc:  # noqa: BLE001 - fall back rather than fail startup
        logger.warning(
            "Qdrant init failed (%s: %s); falling back to in-memory store.",
            type(exc).__name__,
            exc,
        )
        return InMemoryStore()
