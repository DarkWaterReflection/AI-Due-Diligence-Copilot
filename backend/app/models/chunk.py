"""Chunk, citation and retrieval models for the RAG pipeline.

These types are the contract between the ingestion/RAG layer and every
downstream consumer. A ``Citation`` is the atomic unit of source attribution
and must be reproducible from a ``Chunk``. Pydantic v2.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from .document import DocumentType


def _new_id() -> str:
    return uuid4().hex


class ChunkKind(str, Enum):
    """Structural origin of a chunk, used for retrieval filtering."""

    text = "text"
    table = "table"
    image_caption = "image_caption"


class Chunk(BaseModel):
    """A retrievable unit of a document.

    Chunks are structure-aware: they carry the page/slide and section they came
    from so that any retrieval can be turned into a precise ``Citation``.
    """

    id: str = Field(default_factory=_new_id)
    document_id: str
    document_name: str
    text: str
    kind: ChunkKind = ChunkKind.text
    document_type: DocumentType = DocumentType.other
    page: Optional[int] = None
    slide: Optional[int] = None
    section: Optional[str] = None
    chunk_index: int = Field(default=0, description="Ordinal within the document.")
    token_count: Optional[int] = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_citation(self, snippet: Optional[str] = None) -> "Citation":
        """Derive a citation pointing at this chunk."""
        return Citation(
            document_id=self.document_id,
            document_name=self.document_name,
            page=self.page,
            slide=self.slide,
            section=self.section,
            snippet=snippet if snippet is not None else self.text[:400],
            chunk_id=self.id,
        )


class Citation(BaseModel):
    """A precise, reproducible pointer to source evidence.

    Every factual claim produced by the system must be backed by one or more
    citations. ``snippet`` is the quoted supporting text.
    """

    document_id: str
    document_name: str
    page: Optional[int] = None
    slide: Optional[int] = None
    section: Optional[str] = None
    snippet: str = Field(description="Verbatim supporting text from the source.")
    chunk_id: Optional[str] = None

    def label(self) -> str:
        """Human-readable inline citation label, e.g. 'deck.pdf p.4'."""
        loc = ""
        if self.page is not None:
            loc = f" p.{self.page}"
        elif self.slide is not None:
            loc = f" slide {self.slide}"
        return f"{self.document_name}{loc}"


class RetrievalResult(BaseModel):
    """A single scored hit returned by the RAG service."""

    chunk: Chunk
    score: float = Field(description="Fused/normalized relevance score.")
    dense_score: Optional[float] = None
    lexical_score: Optional[float] = None
    citation: Citation

    @classmethod
    def from_chunk(
        cls,
        chunk: Chunk,
        score: float,
        dense_score: Optional[float] = None,
        lexical_score: Optional[float] = None,
    ) -> "RetrievalResult":
        return cls(
            chunk=chunk,
            score=score,
            dense_score=dense_score,
            lexical_score=lexical_score,
            citation=chunk.to_citation(),
        )
