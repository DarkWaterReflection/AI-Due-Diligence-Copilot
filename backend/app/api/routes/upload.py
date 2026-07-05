"""POST /upload — ingest one or more data-room documents.

Validates each file at the boundary (extension + size), runs the ingestion
pipeline (which parses, extracts metadata, dedups, versions and indexes for
retrieval), persists the resulting ``ParsedDocument`` records, and returns a
per-file status envelope.
"""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import Settings
from ...core.container import Container, ServiceUnavailableError
from ...core.logging import get_logger
from ...core.observability import MetricsRegistry, track_latency
from ...db import repository as repo
from ...models.api import UploadedDocument, UploadResponse
from ...models.document import ParsedDocument
from ..deps import container, db_session, metrics, settings

router = APIRouter(tags=["upload"])
logger = get_logger(__name__)


def _status_for(document: ParsedDocument) -> str:
    """Derive a per-file status from ingestion output."""
    extra = document.metadata.extra or {}
    if extra.get("duplicate") or extra.get("is_duplicate"):
        return "duplicate"
    return "ingested"


@router.post("/upload", response_model=UploadResponse)
async def upload_documents(
    files: list[UploadFile] = File(..., description="One or more data-room files."),
    session_id: str | None = Form(default=None),
    company_name: str | None = Form(default=None),
    db: AsyncSession = Depends(db_session),
    cfg: Settings = Depends(settings),
    box: Container = Depends(container),
    obs: MetricsRegistry = Depends(metrics),
) -> UploadResponse:
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="No files provided."
        )
    if len(files) > cfg.max_batch_files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Too many files: max {cfg.max_batch_files} per upload.",
        )

    session_id = session_id or uuid4().hex
    await repo.ensure_session(db, session_id, company_name)

    documents: list[UploadedDocument] = []
    valid_payloads: list[tuple[str, bytes]] = []

    # --- Boundary validation -------------------------------------------------
    for upload in files:
        filename = upload.filename or "unnamed"
        if not cfg.extension_allowed(filename):
            documents.append(
                UploadedDocument(
                    document_id=uuid4().hex,
                    filename=filename,
                    document_type="other",
                    status="failed",
                    error="Unsupported file extension.",
                )
            )
            continue
        content = await upload.read()
        if len(content) == 0:
            documents.append(
                UploadedDocument(
                    document_id=uuid4().hex,
                    filename=filename,
                    document_type="other",
                    status="failed",
                    error="Empty file.",
                )
            )
            continue
        if len(content) > cfg.max_upload_size_bytes:
            documents.append(
                UploadedDocument(
                    document_id=uuid4().hex,
                    filename=filename,
                    document_type="other",
                    status="failed",
                    error=f"File exceeds {cfg.max_upload_size_mb} MB limit.",
                )
            )
            continue
        valid_payloads.append((filename, content))

    # --- Ingestion -----------------------------------------------------------
    if valid_payloads:
        try:
            pipeline = box.ingestion()
        except ServiceUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
            ) from exc

        try:
            with track_latency("processing"):
                parsed = await pipeline.ingest_batch(valid_payloads, session_id)
        except Exception as exc:  # noqa: BLE001 - report as failed, don't 500 the batch
            logger.exception("Ingestion failed for session %s", session_id)
            for filename, _ in valid_payloads:
                documents.append(
                    UploadedDocument(
                        document_id=uuid4().hex,
                        filename=filename,
                        document_type="other",
                        status="failed",
                        error=f"Ingestion error: {exc}",
                    )
                )
            parsed = []

        for doc in parsed:
            await repo.save_document(db, session_id, doc)
            documents.append(
                UploadedDocument(
                    document_id=doc.document_id,
                    filename=doc.metadata.filename,
                    document_type=doc.metadata.document_type,
                    status=_status_for(doc),
                    metadata=doc.metadata,
                )
            )
        obs.record_processing(0.0, documents=len(parsed))

    ingested = sum(1 for d in documents if d.status in ("ingested", "duplicate"))
    failed = sum(1 for d in documents if d.status == "failed")
    return UploadResponse(
        session_id=session_id,
        documents=documents,
        ingested_count=ingested,
        failed_count=failed,
    )
