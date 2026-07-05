"""API request/response envelopes for the 7 backend endpoints.

Thin transport wrappers over the domain models. Endpoints:
POST /upload, POST /chat, POST /analyze, GET /report/{id},
POST /export/pdf, GET /health, GET /metrics. Pydantic v2.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from .analysis import FullAnalysis
from .document import DocumentMetadata, DocumentType
from .report import ExportFormat, InvestmentReport


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --- Upload -----------------------------------------------------------------


class UploadedDocument(BaseModel):
    """Per-file result within an upload batch."""

    document_id: str
    filename: str
    document_type: DocumentType
    status: str = Field(description="'ingested' | 'duplicate' | 'failed'.")
    metadata: Optional[DocumentMetadata] = None
    error: Optional[str] = None


class UploadResponse(BaseModel):
    """Result of POST /upload (one or more files)."""

    session_id: str
    documents: list[UploadedDocument] = Field(default_factory=list)
    ingested_count: int = 0
    failed_count: int = 0


# --- Analyze ----------------------------------------------------------------


class AnalyzeRequest(BaseModel):
    """Trigger a full analysis over an uploaded data room."""

    session_id: str
    company_name: Optional[str] = None
    focus_areas: list[str] = Field(
        default_factory=list, description="Optional emphasis areas for the analysis."
    )


class UsageStats(BaseModel):
    """Token/cost/latency accounting attached to LLM-driven responses."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    model: Optional[str] = None


class AnalyzeResponse(BaseModel):
    """Result of POST /analyze."""

    session_id: str
    analysis: FullAnalysis
    report_id: Optional[str] = None
    usage: UsageStats = Field(default_factory=UsageStats)


# --- Report / Export --------------------------------------------------------


class ReportResponse(BaseModel):
    """Result of GET /report/{id}."""

    report: InvestmentReport


class ExportRequest(BaseModel):
    """Request to render a report to a file format."""

    report_id: str
    format: ExportFormat = ExportFormat.pdf


class ExportResponse(BaseModel):
    """Result of POST /export/{format}: a downloadable artifact reference."""

    report_id: str
    format: ExportFormat
    filename: str
    download_url: Optional[str] = None
    content_base64: Optional[str] = Field(
        default=None, description="Inline artifact when no object store is configured."
    )


# --- Health / Metrics -------------------------------------------------------


class ComponentHealth(str, Enum):
    ok = "ok"
    degraded = "degraded"
    down = "down"


class HealthResponse(BaseModel):
    """Result of GET /health."""

    status: ComponentHealth = ComponentHealth.ok
    version: str = "0.1.0"
    timestamp: datetime = Field(default_factory=_utcnow)
    components: dict[str, ComponentHealth] = Field(default_factory=dict)


class MetricsResponse(BaseModel):
    """Result of GET /metrics: observability rollups.

    Covers the metrics named in the spec: processing time, retrieval latency,
    LLM latency, token usage, estimated cost, risk distribution, evidence
    coverage, confidence scores.
    """

    documents_processed: int = 0
    avg_processing_ms: float = 0.0
    avg_retrieval_latency_ms: float = 0.0
    avg_llm_latency_ms: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    risk_distribution: dict[str, int] = Field(default_factory=dict)
    evidence_coverage: Optional[float] = Field(
        default=None, ge=0.0, le=1.0, description="Fraction of claims with citations."
    )
    avg_confidence_score: Optional[float] = None
    uptime_seconds: float = 0.0


class ErrorResponse(BaseModel):
    """Standard error envelope."""

    error: str
    detail: Optional[str] = None
    status_code: int = 500
