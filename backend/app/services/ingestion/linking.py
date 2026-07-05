"""Cross-document relationship detection.

Given a batch of parsed documents this finds *semantic* links (as opposed to the
duplicate/version links produced by :mod:`.dedup`):

* **references** -- one document names another by title/filename, or uses an
  explicit cross-reference cue ("see appendix", "as shown in exhibit").
* **related** -- documents that share a meaningful set of named entities.
* **supports** -- documents about the same company that also share concrete
  financial figures (a light corroboration signal).

Entity sets are read from ``metadata.extra['entities_detail']`` when the
pipeline has attached them; otherwise they are recomputed on the fly so the
module is usable standalone.
"""

from __future__ import annotations

import re
from typing import Optional

from ...models.document import DocumentLink, DocumentLinkType, ParsedDocument
from .entities import EntityExtractor

# Minimum shared named entities / Jaccard for a "related" link.
_MIN_SHARED_ENTITIES = 2
_RELATED_JACCARD = 0.15

_REFERENCE_CUE = re.compile(
    r"\b(?:see|refer to|as (?:shown|described|detailed) in|per|pursuant to)\s+"
    r"(?:the\s+)?(appendix|exhibit|schedule|annex|attachment|section)\b",
    re.I,
)


def _doc_text(document: ParsedDocument) -> str:
    return document.full_text or "\n".join(
        e.text for e in document.elements if e.text
    )


def _entity_sets(
    documents: list[ParsedDocument],
) -> dict[str, tuple[set[str], set[str], set[str]]]:
    """Map doc_id -> (named_lower, companies_lower, monetary) entity sets."""
    extractor = EntityExtractor()
    out: dict[str, tuple[set[str], set[str], set[str]]] = {}
    for doc in documents:
        detail = doc.metadata.extra.get("entities_detail")
        if isinstance(detail, dict):
            companies = detail.get("companies", [])
            people = detail.get("people", [])
            customers = detail.get("customers", [])
            monetary = detail.get("monetary", [])
        else:
            ents = extractor.extract(_doc_text(doc))
            companies, people = ents.companies, ents.people
            customers, monetary = ents.customers, ents.monetary
        named = {e.lower() for e in (*companies, *people, *customers) if e}
        out[doc.metadata.document_id] = (
            named,
            {c.lower() for c in companies if c},
            {re.sub(r"\s+", "", m.lower()) for m in monetary if m},
        )
    return out


def _title_tokens(document: ParsedDocument) -> Optional[str]:
    meta = document.metadata
    title = meta.title or meta.filename.rsplit(".", 1)[0]
    title = re.sub(r"[_\-]+", " ", title).strip()
    return title if len(title) >= 4 else None


def detect_references(documents: list[ParsedDocument]) -> list[DocumentLink]:
    """Directional links where one document names or cross-references another."""
    links: list[DocumentLink] = []
    texts = {d.metadata.document_id: _doc_text(d).lower() for d in documents}
    for source in documents:
        src_id = source.metadata.document_id
        src_text = texts[src_id]
        if not src_text:
            continue
        has_cue = bool(_REFERENCE_CUE.search(src_text))
        for target in documents:
            tgt_id = target.metadata.document_id
            if tgt_id == src_id:
                continue
            title = _title_tokens(target)
            names = [n for n in (title, target.metadata.filename) if n]
            if any(n and n.lower() in src_text for n in names):
                links.append(DocumentLink(
                    source_document_id=src_id,
                    target_document_id=tgt_id,
                    link_type=DocumentLinkType.references,
                    confidence=0.8 if has_cue else 0.6,
                    rationale=f"'{source.metadata.filename}' names "
                              f"'{target.metadata.filename}'.",
                ))
    return links


def detect_relations(documents: list[ParsedDocument]) -> list[DocumentLink]:
    """Undirected 'related'/'supports' links from shared entities and figures."""
    sets = _entity_sets(documents)
    links: list[DocumentLink] = []
    for i in range(len(documents)):
        for j in range(i + 1, len(documents)):
            a, b = documents[i], documents[j]
            a_named, a_co, a_money = sets[a.metadata.document_id]
            b_named, b_co, b_money = sets[b.metadata.document_id]
            shared = a_named & b_named
            union = a_named | b_named
            sim = len(shared) / len(union) if union else 0.0
            if len(shared) >= _MIN_SHARED_ENTITIES and sim >= _RELATED_JACCARD:
                shared_money = a_money & b_money
                if (a_co & b_co) and shared_money:
                    link_type = DocumentLinkType.supports
                    why = (f"Same company and {len(shared_money)} shared "
                           f"financial figure(s).")
                    conf = min(0.9, 0.5 + 0.1 * len(shared_money))
                else:
                    link_type = DocumentLinkType.related
                    why = (f"{len(shared)} shared entities: "
                           f"{', '.join(sorted(shared)[:4])}.")
                    conf = min(0.85, 0.4 + 0.1 * len(shared))
                links.append(DocumentLink(
                    source_document_id=a.metadata.document_id,
                    target_document_id=b.metadata.document_id,
                    link_type=link_type,
                    confidence=round(conf, 3),
                    rationale=why,
                ))
    return links


def detect_semantic_links(documents: list[ParsedDocument]) -> list[DocumentLink]:
    """All non-duplicate cross-document links for a batch."""
    return detect_references(documents) + detect_relations(documents)
