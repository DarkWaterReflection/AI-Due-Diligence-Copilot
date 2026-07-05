"""GET /report/{id} and POST /export/pdf.

The report endpoint returns a persisted ``InvestmentReport``. The export
endpoint renders that report to PDF / Markdown / HTML bytes and streams them
back with the correct content-type and download disposition.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.container import Container, ServiceUnavailableError
from ...core.logging import get_logger
from ...db import repository as repo
from ...models.api import ExportRequest, ReportResponse
from ...models.report import ExportFormat
from ..deps import container, db_session

router = APIRouter(tags=["report"])
logger = get_logger(__name__)

_CONTENT_TYPES: dict[ExportFormat, str] = {
    ExportFormat.pdf: "application/pdf",
    ExportFormat.markdown: "text/markdown; charset=utf-8",
    ExportFormat.html: "text/html; charset=utf-8",
}


@router.get("/report/{report_id}", response_model=ReportResponse)
async def get_report(
    report_id: str = Path(..., min_length=1),
    db: AsyncSession = Depends(db_session),
) -> ReportResponse:
    report = await repo.get_report(db, report_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found.",
        )
    return ReportResponse(report=report)


@router.post("/export/pdf")
async def export_report(
    request: ExportRequest,
    db: AsyncSession = Depends(db_session),
    box: Container = Depends(container),
) -> Response:
    report = await repo.get_report(db, request.report_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{request.report_id}' not found.",
        )

    try:
        exporter = box.exporter_for(request.format)
    except ServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    try:
        content, filename = await exporter.export(report, request.format)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Export failed for report %s", request.report_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Export error: {exc}",
        ) from exc

    media_type = _CONTENT_TYPES.get(request.format, "application/octet-stream")
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
