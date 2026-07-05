"""Shared Pydantic v2 domain models for the AI Due Diligence Copilot.

This package is the canonical data contract between all backend services.
Downstream agents import concrete types from here; do not redefine these
shapes locally.
"""

from __future__ import annotations

from .analysis import (
    AnalysisSection,
    Claim,
    EvidenceLevel,
    FullAnalysis,
    InvestmentRecommendation,
    SWOT,
    SWOTItem,
    Verdict,
)
from .api import (
    AnalyzeRequest,
    AnalyzeResponse,
    ComponentHealth,
    ErrorResponse,
    ExportRequest,
    ExportResponse,
    HealthResponse,
    MetricsResponse,
    ReportResponse,
    UploadResponse,
    UploadedDocument,
    UsageStats,
)
from .chat import ChatMessage, ChatRequest, ChatResponse, ChatRole
from .chunk import Chunk, ChunkKind, Citation, RetrievalResult
from .document import (
    DocumentLink,
    DocumentLinkType,
    DocumentMetadata,
    DocumentType,
    DocumentVersion,
    ElementType,
    ParsedDocument,
    ParsedElement,
    ParsedTable,
    SourceFormat,
)
from .financial import (
    ExtractionMethod,
    FinancialMetric,
    FinancialSummary,
    FinancialTrend,
    MetricName,
    MetricUnit,
)
from .missing_info import (
    DiligenceQuestion,
    MissingInfoCategory,
    MissingInfoItem,
    MissingInfoReport,
    Priority,
)
from .report import (
    ExportFormat,
    InvestmentReport,
    ReportSection,
    ReportSectionName,
)
from .risk import RiskAssessment, RiskCategory, RiskProfile, RiskSeverity

__all__ = [
    "AnalysisSection", "Claim", "EvidenceLevel", "FullAnalysis",
    "InvestmentRecommendation", "SWOT", "SWOTItem", "Verdict",
    "AnalyzeRequest", "AnalyzeResponse", "ComponentHealth", "ErrorResponse",
    "ExportRequest", "ExportResponse", "HealthResponse", "MetricsResponse",
    "ReportResponse", "UploadResponse", "UploadedDocument", "UsageStats",
    "ChatMessage", "ChatRequest", "ChatResponse", "ChatRole",
    "Chunk", "ChunkKind", "Citation", "RetrievalResult",
    "DocumentLink", "DocumentLinkType", "DocumentMetadata", "DocumentType",
    "DocumentVersion", "ElementType", "ParsedDocument", "ParsedElement",
    "ParsedTable", "SourceFormat",
    "ExtractionMethod", "FinancialMetric", "FinancialSummary",
    "FinancialTrend", "MetricName", "MetricUnit",
    "DiligenceQuestion", "MissingInfoCategory", "MissingInfoItem",
    "MissingInfoReport", "Priority",
    "ExportFormat", "InvestmentReport", "ReportSection", "ReportSectionName",
    "RiskAssessment", "RiskCategory", "RiskProfile", "RiskSeverity",
]
