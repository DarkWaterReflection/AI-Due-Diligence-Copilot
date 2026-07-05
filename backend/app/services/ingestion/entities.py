"""Lightweight, dependency-free entity extraction.

Regex/heuristic extraction of the entity types most useful for cross-document
linking and downstream analysis: company names, people (with titles), monetary
amounts, percentages, dates and customer mentions. No spaCy/NLTK -- these are
deliberately shallow but cheap and predictable.

The public surface is :class:`EntityExtractor.extract`, which returns a
structured :class:`ExtractedEntities` bundle. :meth:`ExtractedEntities.flat`
gives the deduplicated ``list[str]`` that lands on
``DocumentMetadata.entities``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .metadata import detect_dates

# Cap scanned text so a huge document cannot dominate CPU; the head of a
# document carries the overwhelming majority of named entities.
_MAX_SCAN = 60000

_COMPANY_SUFFIX = (
    r"Inc|Incorporated|LLC|L\.L\.C|Ltd|Limited|Corp|Corporation|Co|Company|"
    r"GmbH|PLC|LP|LLP|AG|S\.A|SAS|B\.V|N\.V|Pty|Group|Holdings|Technologies|"
    r"Labs|Ventures|Capital|Partners|Systems|Solutions|Software|Networks"
)

_COMPANY_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&'.\-]+(?:\s+[A-Z][A-Za-z0-9&'.\-]+){0,4}"
    r"\s+(?:" + _COMPANY_SUFFIX + r")\.?)\b"
)

_TITLE = (
    r"CEO|CFO|CTO|COO|CMO|CRO|CPO|Chief\s+[A-Z][a-z]+\s+Officer|"
    r"Co[-\s]?Founder|Founder|President|Chair(?:man|woman|person)?|"
    r"Managing\s+Director|General\s+Partner|Vice\s+President|VP|"
    r"Head\s+of\s+[A-Z][a-z]+|Director|Partner"
)

_NAME = r"[A-Z][a-z]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-z]+){1,2}"

# "Jane Smith, CEO"  and  "CEO Jane Smith" / "CEO, Jane Smith"
_PERSON_AFTER = re.compile(rf"\b({_NAME})\s*[,\-–—(]\s*(?:the\s+)?({_TITLE})\b")
_PERSON_BEFORE = re.compile(rf"\b({_TITLE})[,:\s]+({_NAME})\b")

_MONEY_RE = re.compile(
    r"(?:(?:US)?\$|USD|EUR|GBP|€|£)\s?\d[\d,]*(?:\.\d+)?\s?"
    r"(?:k|K|m|M|bn|B|MM|mn|Mn|Bn|thousand|million|billion)?\b"
    r"|\b\d[\d,]*(?:\.\d+)?\s?(?:thousand|million|billion)\b",
    re.I,
)

_PERCENT_RE = re.compile(r"\b\d{1,3}(?:\.\d+)?\s?%")

_CUSTOMER_CUE = re.compile(
    r"(?:customers?|clients?|accounts?)\s+(?:include|such as|like|are)\s*:?\s*"
    r"([^\n.]{3,200})",
    re.I,
)

# Obvious non-company capitalised phrases we do not want as "companies".
_COMPANY_STOP = {
    "The Company", "The Group", "The Partners", "Our Company",
}


@dataclass
class ExtractedEntities:
    """Structured entity bundle attached to a document's metadata."""

    companies: list[str] = field(default_factory=list)
    people: list[str] = field(default_factory=list)
    monetary: list[str] = field(default_factory=list)
    percentages: list[str] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    customers: list[str] = field(default_factory=list)

    def flat(self) -> list[str]:
        """Deduplicated, order-preserving union of named entities.

        Monetary/percentage values are numeric noise for entity-overlap linking,
        so only the *named* entities (companies, people, customers) are included.
        """
        seen: dict[str, None] = {}
        for name in (*self.companies, *self.people, *self.customers):
            seen.setdefault(name, None)
        return list(seen)

    def as_dict(self) -> dict[str, list[str]]:
        return {
            "companies": self.companies,
            "people": self.people,
            "monetary": self.monetary,
            "percentages": self.percentages,
            "dates": self.dates,
            "customers": self.customers,
        }


def _dedup(items: list[str], limit: int) -> list[str]:
    seen: dict[str, None] = {}
    for raw in items:
        cleaned = re.sub(r"\s+", " ", raw).strip(" ,;:-–—")
        if cleaned and cleaned not in seen:
            seen[cleaned] = None
        if len(seen) >= limit:
            break
    return list(seen)


class EntityExtractor:
    """Extracts shallow named entities from parsed document text."""

    def extract(self, text: str) -> ExtractedEntities:
        if not text:
            return ExtractedEntities()
        sample = text[:_MAX_SCAN]

        companies = [
            m.group(1) for m in _COMPANY_RE.finditer(sample)
            if m.group(1) not in _COMPANY_STOP
        ]

        people: list[str] = []
        for m in _PERSON_AFTER.finditer(sample):
            people.append(f"{m.group(1)} ({m.group(2)})")
        for m in _PERSON_BEFORE.finditer(sample):
            people.append(f"{m.group(2)} ({m.group(1)})")

        monetary = [m.group(0).strip() for m in _MONEY_RE.finditer(sample)]
        percentages = [m.group(0).strip() for m in _PERCENT_RE.finditer(sample)]
        dates = [d.date().isoformat() for d in detect_dates(sample)]

        customers: list[str] = []
        for m in _CUSTOMER_CUE.finditer(sample):
            fragment = m.group(1)
            # Split a "such as A, B and C" list into individual names.
            parts = re.split(r",|\band\b|&|/", fragment)
            for part in parts:
                candidate = part.strip(" .;:-–—")
                if candidate and candidate[0].isupper() and len(candidate) <= 60:
                    customers.append(candidate)

        return ExtractedEntities(
            companies=_dedup(companies, 50),
            people=_dedup(people, 50),
            monetary=_dedup(monetary, 100),
            percentages=_dedup(percentages, 100),
            dates=_dedup(dates, 50),
            customers=_dedup(customers, 50),
        )
