"""Duplicate detection and version tracking.

Two independent similarity signals:

* **Exact duplicate** -- identical raw bytes (``content_hash``) or identical
  normalized text (``text_hash``). Confidence 1.0.
* **Near duplicate** -- word-shingle Jaccard similarity above
  ``NEAR_DUP_THRESHOLD``. Catches re-exports, minor edits, format conversions.

**Version tracking** groups documents that share a normalized title but differ
in content, orders them by detected date (falling back to upload time), and
emits :class:`DocumentVersion` records plus ``version_of`` links pointing from
the newer document to the one it supersedes.

:class:`DedupIndex` is the *stateful* path used while documents stream in one at
a time; :func:`detect_duplicates` / :func:`detect_versions` are the *stateless*
batch path used by the pipeline's ``detect_links``.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Optional

from ...models.document import (
    DocumentLink,
    DocumentLinkType,
    DocumentVersion,
    ParsedDocument,
)
from .metadata import primary_date

# Tunables. Near-dup is a Jaccard band: >= NEAR_DUP is a duplicate; the VERSION
# band (similar-but-changed) marks likely revisions of the same document.
NEAR_DUP_THRESHOLD = 0.85
VERSION_LOW = 0.35
VERSION_HIGH = NEAR_DUP_THRESHOLD
_SHINGLE_K = 8


def normalize_text(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    if not text:
        return ""
    lowered = text.lower()
    lowered = re.sub(r"[^a-z0-9\s]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def text_hash(text: str) -> str:
    """Hash of the normalized text (catches byte-different, text-identical dups)."""
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def shingles(text: str, k: int = _SHINGLE_K) -> frozenset[int]:
    """Set of hashed ``k``-word shingles for Jaccard similarity."""
    tokens = normalize_text(text).split()
    if not tokens:
        return frozenset()
    if len(tokens) < k:
        return frozenset({hash(" ".join(tokens))})
    return frozenset(
        hash(" ".join(tokens[i:i + k])) for i in range(len(tokens) - k + 1)
    )


def jaccard(a: frozenset[int], b: frozenset[int]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if not inter:
        return 0.0
    return inter / len(a | b)


def _doc_text(document: ParsedDocument) -> str:
    return document.full_text or "\n".join(
        e.text for e in document.elements if e.text
    )


def _normalized_title(document: ParsedDocument) -> str:
    """Title stripped of version tokens, for grouping revisions together."""
    meta = document.metadata
    base = meta.title or meta.filename
    base = base.rsplit(".", 1)[0] if "." in base else base
    base = base.lower()
    # Drop common version markers: v2, version 3, rev b, final, draft, 2024-01.
    base = re.sub(
        r"\b(v(?:er(?:sion)?)?\.?\s*\d+(?:\.\d+)?|rev\.?\s*[a-z0-9]+|"
        r"final|draft|copy|updated?|20\d{2}[-_ ]?\d{0,2})\b",
        " ",
        base,
    )
    base = re.sub(r"[_\-]+", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def _sort_key(document: ParsedDocument) -> datetime:
    dt = document.metadata.created_date or primary_date(_doc_text(document))
    return dt or document.metadata.uploaded_at


class _Entry:
    __slots__ = ("doc_id", "content_hash", "text_hash", "shingles")

    def __init__(self, document: ParsedDocument) -> None:
        self.doc_id = document.metadata.document_id
        self.content_hash = document.metadata.content_hash
        self.text_hash = text_hash(_doc_text(document))
        self.shingles = shingles(_doc_text(document))


class DedupIndex:
    """Incremental duplicate index for streaming ingestion.

    :meth:`check` reports whether an incoming document duplicates one already
    seen (without mutating state); :meth:`add` records it. Keeping the two
    separate lets the pipeline attach a warning yet still index the document.
    """

    def __init__(self) -> None:
        self._entries: list[_Entry] = []
        self._by_content: dict[str, str] = {}
        self._by_text: dict[str, str] = {}

    def check(self, document: ParsedDocument) -> Optional[DocumentLink]:
        """Return a duplicate link to an existing document, or None."""
        entry = _Entry(document)
        if entry.content_hash and entry.content_hash in self._by_content:
            return self._link(document.metadata.document_id,
                              self._by_content[entry.content_hash], 1.0,
                              "Identical file content (byte hash match).")
        if entry.text_hash in self._by_text:
            return self._link(document.metadata.document_id,
                              self._by_text[entry.text_hash], 0.99,
                              "Identical normalized text.")
        best_id, best_sim = None, 0.0
        for other in self._entries:
            sim = jaccard(entry.shingles, other.shingles)
            if sim > best_sim:
                best_id, best_sim = other.doc_id, sim
        if best_id is not None and best_sim >= NEAR_DUP_THRESHOLD:
            return self._link(document.metadata.document_id, best_id, best_sim,
                              f"Near-duplicate text (Jaccard {best_sim:.2f}).")
        return None

    def add(self, document: ParsedDocument) -> None:
        entry = _Entry(document)
        self._entries.append(entry)
        if entry.content_hash:
            self._by_content.setdefault(entry.content_hash, entry.doc_id)
        self._by_text.setdefault(entry.text_hash, entry.doc_id)

    @staticmethod
    def _link(source: str, target: str, conf: float, why: str) -> DocumentLink:
        return DocumentLink(
            source_document_id=source,
            target_document_id=target,
            link_type=DocumentLinkType.duplicate,
            confidence=round(conf, 3),
            rationale=why,
        )


def detect_duplicates(documents: list[ParsedDocument]) -> list[DocumentLink]:
    """Pairwise duplicate links across a batch (each pair reported once)."""
    entries = [_Entry(d) for d in documents]
    links: list[DocumentLink] = []
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a, b = entries[i], entries[j]
            if a.content_hash and a.content_hash == b.content_hash:
                conf, why = 1.0, "Identical file content (byte hash match)."
            elif a.text_hash == b.text_hash:
                conf, why = 0.99, "Identical normalized text."
            else:
                sim = jaccard(a.shingles, b.shingles)
                if sim < NEAR_DUP_THRESHOLD:
                    continue
                conf, why = sim, f"Near-duplicate text (Jaccard {sim:.2f})."
            links.append(DocumentLink(
                source_document_id=a.doc_id,
                target_document_id=b.doc_id,
                link_type=DocumentLinkType.duplicate,
                confidence=round(conf, 3),
                rationale=why,
            ))
    return links


def detect_versions(
    documents: list[ParsedDocument],
) -> tuple[list[DocumentVersion], list[DocumentLink]]:
    """Group same-title/different-content docs into an ordered version chain.

    Returns ``(version_records, version_links)``. Version numbers ascend with
    detected date; ``version_of`` links point newer -> older (supersedes).
    """
    groups: dict[str, list[ParsedDocument]] = {}
    for doc in documents:
        key = _normalized_title(doc)
        if key:
            groups.setdefault(key, []).append(doc)

    records: list[DocumentVersion] = []
    links: list[DocumentLink] = []
    for group in groups.values():
        if len(group) < 2:
            continue
        ordered = sorted(group, key=_sort_key)
        entries = {d.metadata.document_id: _Entry(d) for d in ordered}
        prev: Optional[ParsedDocument] = None
        version = 0
        for doc in ordered:
            entry = entries[doc.metadata.document_id]
            if prev is not None:
                prev_entry = entries[prev.metadata.document_id]
                # Skip exact duplicates -- those are handled as duplicate links,
                # not as a new version.
                if (entry.content_hash and
                        entry.content_hash == prev_entry.content_hash) or \
                        entry.text_hash == prev_entry.text_hash:
                    continue
                sim = jaccard(entry.shingles, prev_entry.shingles)
                if not (VERSION_LOW <= sim < VERSION_HIGH):
                    # Too dissimilar to be the same document's revision.
                    if sim < VERSION_LOW:
                        prev = doc
                        continue
            version += 1
            records.append(DocumentVersion(
                document_id=doc.metadata.document_id,
                version=version,
                content_hash=entry.content_hash or entry.text_hash,
                supersedes=prev.metadata.document_id if prev is not None else None,
                created_at=_sort_key(doc).astimezone(timezone.utc),
                note=f"v{version} of '{_normalized_title(doc)}'.",
            ))
            if prev is not None:
                links.append(DocumentLink(
                    source_document_id=doc.metadata.document_id,
                    target_document_id=prev.metadata.document_id,
                    link_type=DocumentLinkType.version_of,
                    confidence=0.9,
                    rationale=f"Later revision of the same document "
                              f"('{_normalized_title(doc)}').",
                ))
            prev = doc
    return records, links
