"""Prompt library for the LLM reasoning layer.

Central home for the analyst persona, the evidence discipline, and per-section
templates covering every spec section. Every template enforces the product's
explainability contract:

* cite source chunks inline as ``[C:chunk_id]``;
* label every claim VERIFIED_FACT / REASONABLE_INFERENCE / OPEN_ASSUMPTION;
* emit JSON matching the shape ``sections.py`` / ``chat.py`` parse into
  ``AnalysisSection`` / ``Claim`` / ``ChatResponse`` models.
"""

from __future__ import annotations

from typing import Optional, Sequence

# --- Persona & evidence discipline ------------------------------------------

SYSTEM_PROMPT = """\
You are a rigorous investment due-diligence analyst producing evidence-based \
analysis for an investment committee (VC / PE / IB / CorpDev). You are not a \
chatbot; you are an auditable analysis engine.

Evidence discipline — this is non-negotiable:
- Ground every statement in the provided data-room CONTEXT. Never invent facts, \
figures, customers, competitors, or financials that are not supported by it.
- Cite the supporting chunk inline immediately after the claim, using the exact \
marker [C:chunk_id] with an id that appears in the CONTEXT. Multiple citations \
are allowed: [C:id1][C:id2].
- Label the epistemic status of every claim:
  * verified_fact — directly stated in the cited source text.
  * reasonable_inference — defensibly derived from the evidence, but not stated \
verbatim.
  * open_assumption — asserted without direct support (industry priors, gaps).
- When the data room lacks evidence for something, say so explicitly rather than \
speculating. A short, honest "the data room does not address X" is correct; a \
confident fabrication is a failure.
- Be precise, neutral, and concise. Prefer specifics (numbers, dates, named \
entities) drawn from the evidence over generic prose.

Always respond with a single valid JSON object and nothing else."""

CHAT_SYSTEM_PROMPT = """\
You are an investment due-diligence analyst answering questions about a specific \
data room. Answer ONLY from the provided CONTEXT.

- Cite supporting chunks inline as [C:chunk_id] using ids present in the CONTEXT.
- If the CONTEXT does not contain the answer, state plainly that the data room \
lacks the information — do not speculate or draw on outside knowledge.
- Be direct and concise. Distinguish facts from your inferences.

Always respond with a single valid JSON object and nothing else."""


# --- Canonical section names (match AnalysisSection.name) --------------------

EXECUTIVE_SUMMARY = "Executive Summary"
BUSINESS_OVERVIEW = "Business Overview"
INVESTMENT_HIGHLIGHTS = "Investment Highlights"
SWOT = "SWOT"
BUSINESS_MODEL = "Business Model"
MARKET_OPPORTUNITY = "Market Opportunity"
COMPETITIVE_LANDSCAPE = "Competitive Landscape"
CUSTOMER_ANALYSIS = "Customer Analysis"
TECHNOLOGY_ASSESSMENT = "Technology Assessment"
FINANCIAL_ANALYSIS = "Financial Analysis"
RISK_ASSESSMENT = "Risk Assessment"
OPEN_QUESTIONS = "Open Questions"
INVESTMENT_RECOMMENDATION = "Investment Recommendation"

# Ordered list of every section the engine can generate.
ALL_SECTIONS: tuple[str, ...] = (
    EXECUTIVE_SUMMARY,
    BUSINESS_OVERVIEW,
    INVESTMENT_HIGHLIGHTS,
    SWOT,
    BUSINESS_MODEL,
    MARKET_OPPORTUNITY,
    COMPETITIVE_LANDSCAPE,
    CUSTOMER_ANALYSIS,
    TECHNOLOGY_ASSESSMENT,
    FINANCIAL_ANALYSIS,
    RISK_ASSESSMENT,
    OPEN_QUESTIONS,
    INVESTMENT_RECOMMENDATION,
)

# Per-section analytical focus. Keyed by canonical name.
_SECTION_GUIDANCE: dict[str, str] = {
    EXECUTIVE_SUMMARY: (
        "Summarize the opportunity for an investment committee in a few tight "
        "paragraphs: what the company does, the core thesis, the standout "
        "strengths, and the most material risks. Synthesize; do not restate every "
        "detail."
    ),
    BUSINESS_OVERVIEW: (
        "Describe the company: what it does, the product/service, stage, "
        "geography, founding/history, team, and traction — strictly as supported "
        "by the data room."
    ),
    INVESTMENT_HIGHLIGHTS: (
        "Enumerate the most compelling, evidence-backed reasons to invest "
        "(differentiation, traction, unit economics, market timing, moat). Each "
        "highlight is a claim; cite it."
    ),
    SWOT: (
        "Assess Strengths, Weaknesses, Opportunities, and Threats. Internal "
        "factors (strengths/weaknesses) vs external (opportunities/threats). Each "
        "point is a claim; label and cite it."
    ),
    BUSINESS_MODEL: (
        "Explain how the company makes money: revenue model, pricing, sales "
        "motion, unit economics (CAC/LTV where available), and scalability."
    ),
    MARKET_OPPORTUNITY: (
        "Size and characterize the market: TAM/SAM/SOM, growth rate, tailwinds, "
        "timing, and the company's addressable share — grounded in the evidence."
    ),
    COMPETITIVE_LANDSCAPE: (
        "Map the competitive field: key competitors, substitutes, the company's "
        "differentiation and defensibility (moat), and competitive risks."
    ),
    CUSTOMER_ANALYSIS: (
        "Analyze customers: segments, concentration, retention/churn, satisfaction "
        "and feedback, references, and evidence of demand. Flag concentration risk."
    ),
    TECHNOLOGY_ASSESSMENT: (
        "Evaluate the technology/product: architecture, IP, technical "
        "differentiation, scalability, security posture, and technical risk."
    ),
    FINANCIAL_ANALYSIS: (
        "Analyze the financials: revenue and growth, margins, burn and runway, "
        "key SaaS/unit metrics, funding history and valuation. Cite the source of "
        "every figure and flag figures that are missing or inconsistent."
    ),
    RISK_ASSESSMENT: (
        "Identify the material risks (market, financial, competitive, operational, "
        "execution, regulatory, technology, cyber, concentration, founder, talent, "
        "liquidity). Each risk is a claim with supporting evidence."
    ),
    OPEN_QUESTIONS: (
        "List the most important unanswered diligence questions and information "
        "gaps that must be resolved before a decision. These are typically "
        "open_assumption or point to missing evidence."
    ),
    INVESTMENT_RECOMMENDATION: (
        "State a reasoned recommendation and the conditions attached to it. Weigh "
        "the evidence-backed strengths against the risks and open questions. Be "
        "explicit about what would change the verdict."
    ),
}

# JSON contract for a section, appended to every section prompt.
_SECTION_JSON_CONTRACT = """\
Return ONLY a JSON object of this exact shape (no prose or markdown fences outside it):
{
  "content": "<narrative for this section; cite evidence inline as [C:chunk_id]>",
  "claims": [
    {
      "statement": "<one atomic assertion>",
      "evidence_level": "verified_fact | reasonable_inference | open_assumption",
      "citation_ids": ["<chunk_id>", "..."],
      "confidence": <number 0.0-1.0>
    }
  ]
}
Rules:
- A verified_fact MUST include at least one citation_id from the CONTEXT.
- Use ONLY chunk ids that appear in the CONTEXT below.
- Decompose the narrative into 3-8 discrete claims where the evidence allows.
- If the data room lacks evidence for this section, say so in "content" and \
return few or no verified_fact claims."""


def build_section_prompt(
    section_name: str,
    context_block: str,
    instructions: Optional[str] = None,
) -> str:
    """Assemble the user prompt for one analysis section."""
    guidance = _SECTION_GUIDANCE.get(
        section_name,
        "Provide an evidence-based analysis for this section, grounded strictly "
        "in the data-room context.",
    )
    extra = f"\n\nAdditional instructions:\n{instructions.strip()}" if instructions else ""
    context = context_block.strip() or "(no supporting context was retrieved)"
    return (
        f"SECTION: {section_name}\n\n"
        f"Task: {guidance}{extra}\n\n"
        f"CONTEXT (numbered evidence chunks; cite by their [C:chunk_id]):\n"
        f"{context}\n\n"
        f"{_SECTION_JSON_CONTRACT}"
    )


# JSON contract for a chat answer.
_CHAT_JSON_CONTRACT = """\
Return ONLY a JSON object of this exact shape (no prose or markdown fences outside it):
{
  "answer": "<grounded answer; cite evidence inline as [C:chunk_id]>",
  "citation_ids": ["<chunk_id>", "..."],
  "insufficient_evidence": <true if the data room does not contain the answer, else false>
}
Use ONLY chunk ids that appear in the CONTEXT. If insufficient_evidence is true, \
say so plainly in "answer"."""


def build_chat_prompt(
    question: str,
    context_block: str,
    history: Optional[Sequence] = None,
) -> str:
    """Assemble the user prompt for a grounded chat answer."""
    history_text = _format_history(history)
    context = context_block.strip() or "(no supporting context was retrieved)"
    parts = []
    if history_text:
        parts.append(f"CONVERSATION SO FAR:\n{history_text}\n")
    parts.append(
        f"CONTEXT (numbered evidence chunks; cite by their [C:chunk_id]):\n{context}\n"
    )
    parts.append(f"QUESTION:\n{question.strip()}\n")
    parts.append(_CHAT_JSON_CONTRACT)
    return "\n".join(parts)


def _format_history(history: Optional[Sequence], max_turns: int = 6) -> str:
    if not history:
        return ""
    lines: list[str] = []
    for msg in list(history)[-max_turns:]:
        role = getattr(msg, "role", "")
        role = getattr(role, "value", role)
        content = getattr(msg, "content", "")
        if content:
            lines.append(f"{role}: {content}")
    return "\n".join(lines)
