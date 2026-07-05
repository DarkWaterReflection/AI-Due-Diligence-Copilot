"""Ingestion pipeline orchestration.

Wires the ingestion stages into the :class:`IngestionPipeline` contract:

    raw bytes -> format detection -> base metadata -> parse (routed parser)
    -> metadata enrichment -> entity extraction -> dedup/version check
    -> chunk + index (via the RAG service)

The pipeline never raises on a bad document: each stage is guarded and failures
are recorded in ``ParsedDocument.parse_warnings`` so a single corrupt file can
never abort a data-room upload.

Parsers are supplied by the ``ocr-parsing`` package via ``get_parsers()``. That
factory is imported lazily (at first use) so this module loads even while the
parser package is still being built.
"""

from __future__ import annotations

import asyncio
from typing import Optional, Sequence

from ...models.document import (
    DocumentLink,
    DocumentMetadata,
    ParsedDocument,
    SourceFormat,
)
from ..interfaces import DocumentParser, IngestionPipeline, RAGService
from .dedup import DedupIndex, detect_duplicates, detect_versions
from .entities import EntityExtractor
from .linking import detect_semantic_links
from .metadata import MetadataExtractor, detect_format


class DefaultIngestionPipeline(IngestionPipeline):
    """Concrete ingestion pipeline backed by a :class:`RAGService`."""

    def __init__(
        self,
        rag: RAGService,
        parsers: Optional[Sequence[DocumentParser]] = None,
    ) -> None:
        self._rag = rag
        self._parsers = list(parsers) if parsers is not None else None
        self._metadata = MetadataExtractor()
        self._entities = EntityExtractor()
        # One dedup index per session so cross-session content never collides.
        self._indexes: dict[str, DedupIndex] = {}

    # --- parser access ------------------------------------------------------

    def _get_parsers(self) -> list[DocumentParser]:
        """Lazily resolve the parser list from the ocr-parsing package."""
        if self._parsers is None:
            try:
                from .parsers import get_parsers  # deferred: sibling package
                self._parsers = list(get_parsers())
            except Exception:  # noqa: BLE001 - degrade gracefully if unavailable
                self._parsers = []
        return self._parsers

    def _route(
        self, source_format: SourceFormat, filename: str
    ) -> Optional[DocumentParser]:
        for parser in self._get_parsers():
            try:
                if parser.supports(source_format, filename):
                    return parser
            except Exception:  # noqa: BLE001 - a broken parser must not abort routing
                continue
        return None

    # --- per-document parse (safe to run in parallel) -----------------------

    async def _parse_only(
        self,
        content: bytes,
        filename: str,
        declared_type: Optional[str] = None,
    ) -> ParsedDocument:
        """Format detect -> base metadata -> parse -> enrich -> entities."""
        base_meta = self._safe_base_metadata(content, filename, declared_type)
        parser = self._route(base_meta.source_format, filename)

        if parser is None:
            document = self._fallback_document(content, base_meta)
            document.parse_warnings.append(
                f"No parser available for format "
                f"'{base_meta.source_format.value}'; used plain-text fallback."
            )
        else:
            try:
                document = await parser.parse(content, filename, base_meta)
            except Exception as exc:  # noqa: BLE001 - never crash on a bad doc
                document = self._fallback_document(content, base_meta)
                document.parse_warnings.append(f"Parser error: {exc!r}")

        self._safe_enrich(document)
        self._safe_entities(document)
        return document

    # --- IngestionPipeline API ---------------------------------------------

    async def ingest(
        self,
        content: bytes,
        filename: str,
        session_id: str,
        declared_type: Optional[str] = None,
    ) -> ParsedDocument:
        document = await self._parse_only(content, filename, declared_type)
        self._check_duplicate(document, session_id)
        await self._index(document, session_id)
        return document

    async def ingest_batch(
        self, files: Sequence[tuple[str, bytes]], session_id: str
    ) -> list[ParsedDocument]:
        # Parse every file in parallel (parsing/OCR is the I/O-bound stage).
        parsed = await asyncio.gather(
            *(self._parse_only(content, filename) for filename, content in files),
            return_exceptions=True,
        )
        documents: list[ParsedDocument] = []
        for (filename, content), result in zip(files, parsed):
            if isinstance(result, BaseException):
                fallback = self._fallback_document(
                    content,
                    self._safe_base_metadata(content, filename, None),
                )
                fallback.parse_warnings.append(f"Ingestion error: {result!r}")
                documents.append(fallback)
            else:
                documents.append(result)

        # Dedup + index sequentially so the shared index is deterministic.
        for document in documents:
            self._check_duplicate(document, session_id)
            await self._index(document, session_id)

        # Cross-document analysis over the whole batch.
        links = await self.detect_links(documents)
        self._attach_links(documents, links)
        return documents

    async def detect_links(
        self, documents: Sequence[ParsedDocument]
    ) -> list[DocumentLink]:
        docs = list(documents)
        links: list[DocumentLink] = []
        try:
            links.extend(detect_duplicates(docs))
            versions, version_links = detect_versions(docs)
            links.extend(version_links)
            self._attach_versions(docs, versions)
            links.extend(detect_semantic_links(docs))
        except Exception:  # noqa: BLE001 - linking is best-effort enrichment
            pass
        return links

    # --- internal helpers ---------------------------------------------------

    def _safe_base_metadata(
        self, content: bytes, filename: str, declared_type: Optional[str]
    ) -> DocumentMetadata:
        try:
            return self._metadata.base_metadata(filename, content, declared_type)
        except Exception:  # noqa: BLE001
            return DocumentMetadata(
                filename=filename,
                source_format=detect_format(filename, content),
                size_bytes=len(content),
            )

    def _fallback_document(
        self, content: bytes, metadata: DocumentMetadata
    ) -> ParsedDocument:
        """Best-effort plain-text document when no parser handled the file."""
        text = ""
        if metadata.source_format in (
            SourceFormat.txt,
            SourceFormat.markdown,
            SourceFormat.csv,
            SourceFormat.unknown,
        ):
            try:
                text = content.decode("utf-8", errors="replace").strip()
            except Exception:  # noqa: BLE001
                text = ""
        from ...models.document import ElementType, ParsedElement

        elements = (
            [ParsedElement(element_type=ElementType.text, text=text, page=1)]
            if text
            else []
        )
        return ParsedDocument(
            metadata=metadata,
            elements=elements,
            full_text=text or None,
        )

    def _safe_enrich(self, document: ParsedDocument) -> None:
        try:
            self._metadata.enrich(document)
        except Exception as exc:  # noqa: BLE001
            document.parse_warnings.append(f"Metadata enrichment failed: {exc!r}")

    def _safe_entities(self, document: ParsedDocument) -> None:
        try:
            text = document.full_text or "\n".join(
                e.text for e in document.elements if e.text
            )
            ents = self._entities.extract(text)
            document.metadata.entities = ents.flat()
            document.metadata.extra["entities_detail"] = ents.as_dict()
        except Exception as exc:  # noqa: BLE001
            document.parse_warnings.append(f"Entity extraction failed: {exc!r}")

    def _check_duplicate(self, document: ParsedDocument, session_id: str) -> None:
        index = self._indexes.setdefault(session_id, DedupIndex())
        try:
            dup = index.check(document)
            if dup is not None:
                document.metadata.extra["duplicate_of"] = dup.target_document_id
                document.parse_warnings.append(
                    f"Possible duplicate of document {dup.target_document_id} "
                    f"({dup.rationale})"
                )
            index.add(document)
        except Exception as exc:  # noqa: BLE001
            document.parse_warnings.append(f"Dedup check failed: {exc!r}")

    async def _index(self, document: ParsedDocument, session_id: str) -> None:
        try:
            chunks = self._rag.chunk(document)
            if chunks:
                count = await self._rag.index(chunks, session_id)
                document.metadata.extra["chunk_count"] = count
        except Exception as exc:  # noqa: BLE001 - indexing failure must not lose the doc
            document.parse_warnings.append(f"Indexing failed: {exc!r}")

    @staticmethod
    def _attach_links(
        documents: Sequence[ParsedDocument], links: list[DocumentLink]
    ) -> None:
        by_id = {d.metadata.document_id: d for d in documents}
        for link in links:
            src = by_id.get(link.source_document_id)
            if src is not None:
                src.metadata.extra.setdefault("links", []).append(
                    link.model_dump(mode="json")
                )

    @staticmethod
    def _attach_versions(documents: Sequence[ParsedDocument], versions) -> None:
        by_id = {d.metadata.document_id: d for d in documents}
        for record in versions:
            doc = by_id.get(record.document_id)
            if doc is not None:
                doc.metadata.extra["version"] = record.model_dump(mode="json")


def create_ingestion_pipeline(rag: RAGService) -> IngestionPipeline:
    """Factory used by the API layer to construct the ingestion pipeline."""
    return DefaultIngestionPipeline(rag)
