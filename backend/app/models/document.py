"""Document domain models.

Schemas describing raw and parsed documents flowing through the ingestion
pipeline: metadata, parsed structural elements (text/table/image), version
tracking, and cross-document links. Pydantic v2.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return uuid4().hex


class DocumentType(str, Enum):
    """Canonical document taxonomy for the data room."""

    pitch_deck = "pitch_deck"
    income_statement = "income_statement"
    balance_sheet = "balance_sheet"
    cash_flow = "cash_flow"
    customer_interview = "customer_interview"
    board_deck = "board_deck"
    cap_table = "cap_table"
    legal = "legal"
    commercial_agreement = "commercial_agreement"
    product_doc = "product_doc"
    market_research = "market_research"
    technical_doc = "technical_doc"
    other = "other"


class SourceFormat(str, Enum):
    """Physical file format of an uploaded document."""

    pdf = "pdf"
    pptx = "pptx"
    docx = "docx"
    xlsx = "xlsx"
    csv = "csv"
    markdown = "markdown"
    txt = "txt"
    image = "image"
    unknown = "unknown"


class ElementType(str, Enum):
    """Kind of parsed structural element."""

    text = "text"
    table = "table"
    image = "image"


class DocumentMetadata(BaseModel):
    """Descriptive metadata extracted for a document."""

    document_id: str = Field(default_factory=_new_id)
    filename: str
    source_format: SourceFormat = SourceFormat.unknown
    document_type: DocumentType = DocumentType.other
    title: Optional[str] = None
    author: Optional[str] = None
    company: Optional[str] = None
    created_date: Optional[datetime] = None
    page_count: Optional[int] = None
    size_bytes: Optional[int] = None
    language: Optional[str] = None
    content_hash: Optional[str] = Field(
        default=None, description="Hash of raw content for dedup detection."
    )
    entities: list[str] = Field(
        default_factory=list, description="Named entities extracted from the document."
    )
    tags: list[str] = Field(default_factory=list)
    uploaded_at: datetime = Field(default_factory=_utcnow)
    extra: dict[str, Any] = Field(default_factory=dict)


class ParsedTable(BaseModel):
    """A table extracted from a document, preserved as structured rows."""

    table_id: str = Field(default_factory=_new_id)
    caption: Optional[str] = None
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    page: Optional[int] = None
    markdown: Optional[str] = Field(
        default=None, description="Markdown rendering for embedding/LLM consumption."
    )


class ParsedElement(BaseModel):
    """A single structural element produced by a parser.

    Exactly one of ``text``, ``table`` or ``image_ref`` is populated according
    to ``element_type``.
    """

    element_id: str = Field(default_factory=_new_id)
    element_type: ElementType
    text: Optional[str] = None
    table: Optional[ParsedTable] = None
    image_ref: Optional[str] = Field(
        default=None, description="Path/URI to extracted image asset."
    )
    image_caption: Optional[str] = None
    page: Optional[int] = Field(default=None, description="1-based page number.")
    slide: Optional[int] = Field(default=None, description="1-based slide number.")
    section: Optional[str] = None
    bbox: Optional[list[float]] = Field(
        default=None, description="Bounding box [x0, y0, x1, y1] when available."
    )
    ocr_used: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ParsedDocument(BaseModel):
    """Fully parsed document: metadata plus ordered structural elements."""

    metadata: DocumentMetadata
    elements: list[ParsedElement] = Field(default_factory=list)
    full_text: Optional[str] = Field(
        default=None, description="Concatenated plain text for convenience."
    )
    tables: list[ParsedTable] = Field(default_factory=list)
    parse_warnings: list[str] = Field(default_factory=list)

    @property
    def document_id(self) -> str:
        return self.metadata.document_id


class DocumentVersion(BaseModel):
    """A tracked version of a document within the data room."""

    document_id: str
    version: int = 1
    content_hash: str
    supersedes: Optional[str] = Field(
        default=None, description="document_id of the prior version, if any."
    )
    created_at: datetime = Field(default_factory=_utcnow)
    note: Optional[str] = None


class DocumentLinkType(str, Enum):
    """Semantic relationship between two documents."""

    duplicate = "duplicate"
    version_of = "version_of"
    references = "references"
    supports = "supports"
    contradicts = "contradicts"
    related = "related"


class DocumentLink(BaseModel):
    """A directed cross-document relationship discovered during ingestion."""

    link_id: str = Field(default_factory=_new_id)
    source_document_id: str
    target_document_id: str
    link_type: DocumentLinkType = DocumentLinkType.related
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    rationale: Optional[str] = None
