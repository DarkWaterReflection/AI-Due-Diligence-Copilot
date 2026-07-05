"""Structure-aware chunking of parsed documents.

Turns a :class:`ParsedDocument` into retrievable :class:`Chunk` objects while
preserving document structure so any hit can become a precise citation:

- Text is grouped by (page/slide, section); prose is split into ~512-token
  windows with ~15% overlap on sentence boundaries so no chunk cuts a word.
- Tables are serialised whole as markdown and never split — one chunk per
  table (``ChunkKind.table``).
- Image captions become their own small chunks (``ChunkKind.image_caption``).
- Every chunk carries document_id, document_name, document_type, page/slide and
  section in both typed fields and ``metadata`` for downstream filtering.

Token counts use a fast char-based estimate (~4 chars/token) — good enough for
budgeting chunk sizes without pulling a tokenizer into the hot path.
"""

from __future__ import annotations

import re

from ...models.chunk import Chunk, ChunkKind
from ...models.document import ElementType, ParsedDocument, ParsedTable

TARGET_TOKENS = 512
OVERLAP_RATIO = 0.15
_MIN_CHUNK_CHARS = 8

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n{2,}")


def estimate_tokens(text: str) -> int:
    """Cheap token estimate (~4 characters per token, min 1 for non-empty)."""
    n = len(text.strip())
    if n == 0:
        return 0
    return max(1, n // 4)


def _split_sentences(text: str) -> list[str]:
    parts = [s.strip() for s in _SENTENCE_RE.split(text)]
    return [s for s in parts if s]


def _window_prose(
    text: str,
    target_tokens: int = TARGET_TOKENS,
    overlap_ratio: float = OVERLAP_RATIO,
) -> list[str]:
    """Split prose into ~target_tokens windows with sentence-aligned overlap."""
    text = text.strip()
    if not text:
        return []
    if estimate_tokens(text) <= target_tokens:
        return [text]

    sentences = _split_sentences(text)
    if not sentences:
        return [text]

    overlap_tokens = int(target_tokens * overlap_ratio)
    windows: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for sent in sentences:
        st = estimate_tokens(sent)
        # A single oversized sentence becomes its own window (hard-split words).
        if st > target_tokens and not current:
            windows.extend(_hard_split(sent, target_tokens))
            continue
        if current_tokens + st > target_tokens and current:
            windows.append(" ".join(current))
            current, current_tokens = _carry_overlap(current, overlap_tokens)
        current.append(sent)
        current_tokens += st

    if current:
        windows.append(" ".join(current))
    return windows


def _carry_overlap(sentences: list[str], overlap_tokens: int) -> tuple[list[str], int]:
    """Return the trailing sentences that fit within the overlap budget."""
    if overlap_tokens <= 0:
        return [], 0
    carried: list[str] = []
    total = 0
    for sent in reversed(sentences):
        st = estimate_tokens(sent)
        if total + st > overlap_tokens and carried:
            break
        carried.insert(0, sent)
        total += st
    return carried, total


def _hard_split(text: str, target_tokens: int) -> list[str]:
    """Fallback word-level split for a single very long sentence."""
    words = text.split()
    approx_words = max(1, int(target_tokens / 1.3))
    return [
        " ".join(words[i : i + approx_words])
        for i in range(0, len(words), approx_words)
    ]


def _table_markdown(table: ParsedTable) -> str:
    """Serialise a table to markdown, preferring a pre-rendered version."""
    if table.markdown:
        return table.markdown.strip()
    lines: list[str] = []
    if table.headers:
        lines.append("| " + " | ".join(table.headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(table.headers)) + " |")
    for row in table.rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines).strip()


class DocumentChunker:
    """Converts a parsed document into structure-aware chunks."""

    def __init__(
        self,
        target_tokens: int = TARGET_TOKENS,
        overlap_ratio: float = OVERLAP_RATIO,
    ) -> None:
        self.target_tokens = target_tokens
        self.overlap_ratio = overlap_ratio

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        meta = document.metadata
        chunks: list[Chunk] = []
        index = 0
        # Buffer of consecutive text elements sharing a (page, slide, section).
        buf_text: list[str] = []
        buf_key: tuple = (None, None, None)

        def flush_text() -> None:
            nonlocal index, buf_text, buf_key
            if not buf_text:
                return
            page, slide, section = buf_key
            joined = "\n".join(buf_text).strip()
            buf_text = []
            for window in _window_prose(joined, self.target_tokens, self.overlap_ratio):
                if len(window.strip()) < _MIN_CHUNK_CHARS:
                    continue
                chunks.append(
                    self._make_chunk(
                        document, window, ChunkKind.text, page, slide, section, index
                    )
                )
                index += 1

        for el in document.elements:
            key = (el.page, el.slide, el.section)
            if el.element_type == ElementType.text and el.text and el.text.strip():
                if key != buf_key:
                    flush_text()
                    buf_key = key
                buf_text.append(el.text.strip())
            elif el.element_type == ElementType.table and el.table is not None:
                flush_text()
                buf_key = key
                md = _table_markdown(el.table)
                if md:
                    chunks.append(
                        self._make_chunk(
                            document, md, ChunkKind.table,
                            el.page, el.slide, el.section, index,
                        )
                    )
                    index += 1
            elif el.element_type == ElementType.image and el.image_caption:
                flush_text()
                buf_key = key
                chunks.append(
                    self._make_chunk(
                        document, el.image_caption.strip(), ChunkKind.image_caption,
                        el.page, el.slide, el.section, index,
                    )
                )
                index += 1
        flush_text()

        # Tables attached at the document level (not inline in elements).
        inline_table_ids = {
            el.table.table_id
            for el in document.elements
            if el.element_type == ElementType.table and el.table is not None
        }
        for table in document.tables:
            if table.table_id in inline_table_ids:
                continue
            md = _table_markdown(table)
            if md:
                chunks.append(
                    self._make_chunk(
                        document, md, ChunkKind.table, table.page, None, None, index
                    )
                )
                index += 1

        # Last resort: if the parser gave us only ``full_text``, window it.
        if not chunks and document.full_text and document.full_text.strip():
            for window in _window_prose(
                document.full_text, self.target_tokens, self.overlap_ratio
            ):
                chunks.append(
                    self._make_chunk(
                        document, window, ChunkKind.text, None, None, None, index
                    )
                )
                index += 1

        return chunks

    def _make_chunk(
        self,
        document: ParsedDocument,
        text: str,
        kind: ChunkKind,
        page,
        slide,
        section,
        index: int,
    ) -> Chunk:
        meta = document.metadata
        return Chunk(
            document_id=meta.document_id,
            document_name=meta.filename,
            text=text,
            kind=kind,
            document_type=meta.document_type,
            page=page,
            slide=slide,
            section=section,
            chunk_index=index,
            token_count=estimate_tokens(text),
            metadata={
                "document_id": meta.document_id,
                "document_name": meta.filename,
                "doc_type": meta.document_type.value,
                "kind": kind.value,
                "page": page,
                "slide": slide,
                "section": section,
            },
        )
