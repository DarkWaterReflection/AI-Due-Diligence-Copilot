"""XLSX parser.

Each worksheet becomes one ``ParsedTable`` (first non-empty row treated as the
header row) plus a table element. Numeric cells are normalized via
``table_utils`` so the financial-analysis engine receives clean values.
Uses openpyxl in read-only/data-only mode (formula cells yield their cached
value). Never raises on malformed input.
"""

from __future__ import annotations

import io
from typing import Optional

from ....models.document import (
    DocumentMetadata,
    ElementType,
    ParsedDocument,
    ParsedElement,
    ParsedTable,
    SourceFormat,
)
from ...interfaces import DocumentParser
from .table_utils import clean_text, make_table, rows_are_empty


class XLSXParser(DocumentParser):
    """Parses Excel workbooks into per-sheet tables."""

    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        return source_format == SourceFormat.xlsx or filename.lower().endswith(
            (".xlsx", ".xlsm")
        )

    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        metadata.source_format = SourceFormat.xlsx
        metadata.size_bytes = metadata.size_bytes or len(content)
        warnings: list[str] = []
        elements: list[ParsedElement] = []
        tables: list[ParsedTable] = []

        try:
            from openpyxl import load_workbook  # type: ignore
        except Exception as exc:  # pragma: no cover - dep guard
            warnings.append(f"openpyxl unavailable: {exc}")
            return ParsedDocument(metadata=metadata, parse_warnings=warnings)

        try:
            wb = load_workbook(
                io.BytesIO(content), read_only=True, data_only=True
            )
        except Exception as exc:
            warnings.append(f"XLSX could not be opened: {exc}")
            return ParsedDocument(metadata=metadata, parse_warnings=warnings)

        try:
            sheet_names = list(wb.sheetnames)
        except Exception as exc:
            warnings.append(f"Workbook sheets unreadable: {exc}")
            sheet_names = []

        for sheet_name in sheet_names:
            try:
                ws = wb[sheet_name]
                grid = self._read_sheet(ws)
            except Exception as exc:
                warnings.append(f"Sheet '{sheet_name}' failed: {exc}")
                continue
            if not grid or rows_are_empty(grid):
                continue
            headers, body = self._split_header(grid)
            table = make_table(headers, body, caption=sheet_name)
            table.caption = sheet_name
            tables.append(table)
            elements.append(
                ParsedElement(
                    element_type=ElementType.table,
                    table=table,
                    section=sheet_name,
                    metadata={"sheet": sheet_name},
                )
            )

        try:
            wb.close()
        except Exception:
            pass

        metadata.page_count = len(tables) or metadata.page_count
        full_text = "\n\n".join(
            t.markdown for t in tables if t.markdown
        ) or None
        return ParsedDocument(
            metadata=metadata,
            elements=elements,
            full_text=full_text,
            tables=tables,
            parse_warnings=warnings,
        )

    # --- helpers -----------------------------------------------------------

    @staticmethod
    def _read_sheet(ws) -> list[list[str]]:
        grid: list[list[str]] = []
        for row in ws.iter_rows(values_only=True):
            grid.append([clean_text(cell) for cell in row])
        # Trim wholly-empty trailing rows for cleanliness.
        while grid and not any(cell for cell in grid[-1]):
            grid.pop()
        return grid

    @staticmethod
    def _split_header(grid: list[list[str]]) -> tuple[list[str], list[list[str]]]:
        # Use the first row that contains any content as the header row.
        header_idx = 0
        for idx, row in enumerate(grid):
            if any(cell for cell in row):
                header_idx = idx
                break
        headers = grid[header_idx]
        body = grid[header_idx + 1:]
        return headers, body
