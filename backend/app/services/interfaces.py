"""Abstract service contracts for the AI Due Diligence Copilot.

Every implementation agent builds against the abstract base classes defined
here. Method signatures are typed against the shared models in
``backend.app.models`` and are the binding interface between layers.

Design notes:
- Interfaces are ABCs (not Protocols) so implementations inherit and are
  discoverable, and so we can provide shared helpers later if needed.
- I/O-bound operations (parsing, retrieval, LLM calls) are ``async`` to fit
  FastAPI's async request model. Pure-compute helpers stay synchronous.
- The LLM layer threads a ``UsageStats`` object through every call so token
  and cost accounting is never lost.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional, Sequence

from ..models.analysis import AnalysisSection, FullAnalysis
from ..models.api import UsageStats
from ..models.chat import ChatMessage, ChatResponse
from ..models.chunk import Chunk, RetrievalResult
from ..models.document import (
    DocumentLink,
    DocumentMetadata,
    ParsedDocument,
    SourceFormat,
)
from ..models.financial import FinancialSummary
from ..models.missing_info import MissingInfoReport
from ..models.report import ExportFormat, InvestmentReport
from ..models.risk import RiskProfile


# --- Ingestion & parsing ----------------------------------------------------


class DocumentParser(ABC):
    """Parses a single raw file into a ``ParsedDocument``.

    One implementation per format family (PDF, PPTX, DOCX, XLSX, CSV, MD,
    image). ``supports`` lets the pipeline route a file to the right parser.
    """

    @abstractmethod
    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        """Return True if this parser can handle the given format/filename."""

    @abstractmethod
    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        """Parse raw bytes into structured elements (text/tables/images)."""


class IngestionPipeline(ABC):
    """Orchestrates raw upload -> parsed -> metadata/entities -> dedup/version
    -> cross-link -> indexed. Returns the parsed documents and any discovered
    inter-document links.
    """

    @abstractmethod
    async def ingest(
        self,
        content: bytes,
        filename: str,
        session_id: str,
        declared_type: Optional[str] = None,
    ) -> ParsedDocument:
        """Ingest a single document end-to-end and index it for retrieval."""

    @abstractmethod
    async def ingest_batch(
        self, files: Sequence[tuple[str, bytes]], session_id: str
    ) -> list[ParsedDocument]:
        """Ingest multiple documents; performs cross-document linking."""

    @abstractmethod
    async def detect_links(
        self, documents: Sequence[ParsedDocument]
    ) -> list[DocumentLink]:
        """Detect duplicates, versions and cross-references among documents."""


# --- RAG --------------------------------------------------------------------


class RAGService(ABC):
    """Chunking + embeddings + hybrid (dense + BM25) retrieval with citations."""

    @abstractmethod
    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        """Structure-aware chunking (per page/slide, tables kept intact)."""

    @abstractmethod
    async def index(self, chunks: Sequence[Chunk], session_id: str) -> int:
        """Embed and upsert chunks into the vector + lexical stores.

        Returns the number of chunks indexed.
        """

    @abstractmethod
    async def search(
        self,
        query: str,
        session_id: str,
        top_k: int = 8,
        filters: Optional[dict] = None,
    ) -> list[RetrievalResult]:
        """Dense semantic search with optional metadata filtering."""

    @abstractmethod
    async def hybrid_search(
        self,
        query: str,
        session_id: str,
        top_k: int = 8,
        filters: Optional[dict] = None,
    ) -> list[RetrievalResult]:
        """Fused dense + lexical retrieval; each result carries a Citation."""

    @abstractmethod
    async def evaluate(
        self, queries: Sequence[str], session_id: str
    ) -> dict[str, float]:
        """Retrieval-quality evaluation (e.g. hit rate, MRR) for the ADR."""


# --- Financial --------------------------------------------------------------


class FinancialAnalyzer(ABC):
    """Extracts financial metrics and computes trend analysis."""

    @abstractmethod
    async def extract_metrics(
        self, documents: Sequence[ParsedDocument]
    ) -> FinancialSummary:
        """Extract and compute all spec metrics with provenance citations."""

    @abstractmethod
    def analyze_trends(self, summary: FinancialSummary) -> FinancialSummary:
        """Populate trend series, CAGR and directional commentary in place."""


# --- LLM --------------------------------------------------------------------


class LLMService(ABC):
    """LLM provider client with token/cost accounting on every call.

    Implementations wrap the Anthropic Claude API. ``UsageStats`` returned by
    each method is additive so callers can aggregate cost across a run.
    """

    @abstractmethod
    async def complete(
        self,
        prompt: str,
        system: Optional[str] = None,
        max_tokens: int = 1024,
        temperature: float = 0.2,
    ) -> tuple[str, UsageStats]:
        """Raw completion. Returns (text, usage)."""

    @abstractmethod
    async def generate_section(
        self,
        section_name: str,
        context: Sequence[RetrievalResult],
        instructions: Optional[str] = None,
    ) -> tuple[AnalysisSection, UsageStats]:
        """Generate one evidence-labeled analysis section from retrieved context."""

    @abstractmethod
    async def answer_question(
        self,
        question: str,
        context: Sequence[RetrievalResult],
        history: Optional[Sequence[ChatMessage]] = None,
    ) -> tuple[ChatResponse, UsageStats]:
        """Answer a chat question grounded in retrieved context with citations."""


# --- Risk & missing info ----------------------------------------------------


class RiskAnalyzer(ABC):
    """Identifies risks across the 13 categories with supporting evidence."""

    @abstractmethod
    async def assess(
        self,
        documents: Sequence[ParsedDocument],
        financials: Optional[FinancialSummary] = None,
    ) -> RiskProfile:
        """Produce an evidence-backed risk profile."""


class MissingInfoDetector(ABC):
    """Detects information gaps and generates diligence questions."""

    @abstractmethod
    async def detect(
        self,
        documents: Sequence[ParsedDocument],
        financials: Optional[FinancialSummary] = None,
    ) -> MissingInfoReport:
        """Identify gaps and produce a prioritized diligence request list."""


# --- Report -----------------------------------------------------------------


class ReportGenerator(ABC):
    """Assembles the 13-section Investment Committee report from an analysis."""

    @abstractmethod
    async def generate(
        self,
        analysis: FullAnalysis,
        company_name: Optional[str] = None,
    ) -> InvestmentReport:
        """Compose the full IC report from a completed analysis."""


class ReportExporter(ABC):
    """Renders an ``InvestmentReport`` to PDF / Markdown / HTML bytes."""

    @abstractmethod
    def supports(self, fmt: ExportFormat) -> bool:
        """Return True if this exporter handles the given format."""

    @abstractmethod
    async def export(
        self, report: InvestmentReport, fmt: ExportFormat
    ) -> tuple[bytes, str]:
        """Render the report. Returns (content_bytes, filename)."""


__all__ = [
    "DocumentParser",
    "IngestionPipeline",
    "RAGService",
    "FinancialAnalyzer",
    "LLMService",
    "RiskAnalyzer",
    "MissingInfoDetector",
    "ReportGenerator",
    "ReportExporter",
]
