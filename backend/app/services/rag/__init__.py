"""RAG package: structure-aware chunking, dense + BM25 hybrid retrieval,
citations and retrieval evaluation.

Binding contract for the rest of the app::

    from app.services.rag import create_rag_service
    rag = create_rag_service()  # -> RAGService

Configuration is read from environment variables (no import from app.core):

- ``QDRANT_URL``        empty/unset -> in-memory vector store; else QdrantStore
- ``QDRANT_API_KEY``    optional Qdrant auth
- ``QDRANT_COLLECTION`` collection name (default ``dd_chunks``)
- ``RAG_EMBED_MODEL``   fastembed model (default ``BAAI/bge-small-en-v1.5``)
- ``RAG_EVAL_TOP_K``    top-k for evaluation (default 8)
"""

from __future__ import annotations

from .chunking import DocumentChunker
from .embeddings import Embedder, create_embedder
from .lexical import LexicalIndex
from .retrieval import HybridRAGService, create_rag_service
from .vectorstore import (
    InMemoryStore,
    QdrantStore,
    VectorStore,
    create_vector_store,
)

__all__ = [
    "create_rag_service",
    "HybridRAGService",
    "DocumentChunker",
    "Embedder",
    "create_embedder",
    "LexicalIndex",
    "VectorStore",
    "InMemoryStore",
    "QdrantStore",
    "create_vector_store",
]
