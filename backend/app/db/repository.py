"""Repository functions over the persistence layer.

Thin async CRUD helpers that translate between Pydantic domain models and the
JSON-backed ORM rows in ``models.py``. Routes call these; they never touch the
ORM directly.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.analysis import FullAnalysis
from ..models.api import MetricsResponse
from ..models.document import ParsedDocument
from ..models.report import InvestmentReport
from .models import (
    AnalysisRow,
    DocumentRow,
    MetricsSnapshotRow,
    ReportRow,
    SessionRow,
)


# --- Sessions ---------------------------------------------------------------


async def ensure_session(
    db: AsyncSession, session_id: str, company_name: Optional[str] = None
) -> SessionRow:
    """Return the session row, creating it if absent."""
    row = await db.get(SessionRow, session_id)
    if row is None:
        row = SessionRow(id=session_id, company_name=company_name)
        db.add(row)
        await db.flush()
    elif company_name and not row.company_name:
        row.company_name = company_name
    return row


# --- Documents --------------------------------------------------------------


async def save_document(
    db: AsyncSession, session_id: str, document: ParsedDocument
) -> DocumentRow:
    """Persist (or replace) a parsed document under a session."""
    meta = document.metadata
    row = await db.get(DocumentRow, document.document_id)
    payload = document.model_dump(mode="json")
    if row is None:
        row = DocumentRow(
            id=document.document_id,
            session_id=session_id,
            filename=meta.filename,
            document_type=meta.document_type.value,
            content_hash=meta.content_hash,
            payload=payload,
        )
        db.add(row)
        session = await db.get(SessionRow, session_id)
        if session is not None:
            session.document_count = (session.document_count or 0) + 1
    else:
        row.payload = payload
        row.filename = meta.filename
        row.document_type = meta.document_type.value
        row.content_hash = meta.content_hash
    await db.flush()
    return row


async def get_documents(db: AsyncSession, session_id: str) -> list[ParsedDocument]:
    """Load all parsed documents for a session."""
    result = await db.execute(
        select(DocumentRow).where(DocumentRow.session_id == session_id)
    )
    return [ParsedDocument.model_validate(r.payload) for r in result.scalars().all()]


async def get_document(db: AsyncSession, document_id: str) -> Optional[ParsedDocument]:
    row = await db.get(DocumentRow, document_id)
    return ParsedDocument.model_validate(row.payload) if row else None


# --- Analyses ---------------------------------------------------------------


async def save_analysis(
    db: AsyncSession, session_id: str, analysis: FullAnalysis
) -> AnalysisRow:
    row = AnalysisRow(
        id=analysis.analysis_id,
        session_id=session_id,
        company_name=analysis.company_name,
        payload=analysis.model_dump(mode="json"),
    )
    await db.merge(row)
    await db.flush()
    return row


async def get_analysis(db: AsyncSession, analysis_id: str) -> Optional[FullAnalysis]:
    row = await db.get(AnalysisRow, analysis_id)
    return FullAnalysis.model_validate(row.payload) if row else None


# --- Reports ----------------------------------------------------------------


async def save_report(
    db: AsyncSession, report: InvestmentReport, session_id: Optional[str] = None
) -> ReportRow:
    row = ReportRow(
        id=report.report_id,
        session_id=session_id,
        analysis_id=report.analysis_id,
        company_name=report.company_name,
        payload=report.model_dump(mode="json"),
    )
    await db.merge(row)
    await db.flush()
    return row


async def get_report(db: AsyncSession, report_id: str) -> Optional[InvestmentReport]:
    row = await db.get(ReportRow, report_id)
    return InvestmentReport.model_validate(row.payload) if row else None


# --- Metrics snapshots ------------------------------------------------------


async def save_metrics_snapshot(
    db: AsyncSession,
    metrics: MetricsResponse,
    session_id: Optional[str] = None,
    note: Optional[str] = None,
) -> None:
    db.add(
        MetricsSnapshotRow(
            session_id=session_id,
            payload=metrics.model_dump(mode="json"),
            note=note,
        )
    )
    await db.flush()
