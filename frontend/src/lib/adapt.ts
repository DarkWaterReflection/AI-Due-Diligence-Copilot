/**
 * Adapter layer: converts backend wire shapes (types/wire.ts) into the UI
 * view-models (types/index.ts). This is the single place where the two
 * vocabularies are reconciled — enum spellings, nested envelopes, field
 * renames — so components stay decoupled from the transport contract.
 */

import { titleCase } from './format';
import type {
  AnalysisClaim,
  AnalysisResult,
  AnalysisSection,
  Citation,
  DiligenceQuestion,
  DocumentMeta,
  FinancialMetric,
  FinancialSummary,
  FinancialTrend,
  Metrics,
  MissingInfoItem,
  Recommendation,
  Risk,
} from '@/types';
import type {
  WireAnalyzeResponse,
  WireCitation,
  WireClaim,
  WireDiligenceQuestion,
  WireFinancialMetric,
  WireFinancialSummary,
  WireFullAnalysis,
  WireInvestmentRecommendation,
  WireMetricsResponse,
  WireMissingInfoItem,
  WireRiskAssessment,
  WireUploadedDocument,
} from '@/types/wire';

// --- primitive maps ---------------------------------------------------------

/** verified_fact | reasonable_inference | open_assumption → UI vocabulary. */
export function normEvidence(level: string): string {
  switch (level) {
    case 'reasonable_inference':
      return 'inference';
    case 'open_assumption':
      return 'assumption';
    default:
      return level; // verified_fact passes through
  }
}

/** P0..P3 → critical/high/medium/low used by the checklist and questions UI. */
export function normPriority(p?: string): string {
  switch (String(p ?? '').toUpperCase()) {
    case 'P0':
      return 'critical';
    case 'P1':
      return 'high';
    case 'P2':
      return 'medium';
    case 'P3':
      return 'low';
    default:
      return String(p ?? '').toLowerCase();
  }
}

const UNIT_LABELS: Record<string, string> = {
  usd: '$',
  usd_thousands: '$K',
  usd_millions: '$M',
  percent: '%',
  ratio: 'x',
  months: 'months',
  count: '',
  unknown: '',
};

function unitLabel(unit?: string): string {
  return UNIT_LABELS[String(unit ?? '')] ?? String(unit ?? '');
}

// --- citations --------------------------------------------------------------

export function adaptCitation(c: WireCitation): Citation {
  return {
    document_id: c.document_id,
    document_name: c.document_name,
    page: c.page ?? null,
    slide: c.slide ?? null,
    section: c.section ?? null,
    snippet: c.snippet,
    chunk_id: c.chunk_id ?? null,
  };
}

function adaptCitations(cs?: WireCitation[]): Citation[] {
  return (cs ?? []).map(adaptCitation);
}

// --- documents --------------------------------------------------------------

/** Flatten an UploadedDocument (+ its nested metadata) into a DocumentMeta. */
export function adaptDocument(d: WireUploadedDocument): DocumentMeta {
  const m = d.metadata;
  return {
    id: d.document_id,
    filename: d.filename,
    doc_type: d.document_type,
    status: d.status,
    pages: m?.page_count ?? null,
    page_count: m?.page_count ?? null,
    size_bytes: m?.size_bytes ?? null,
    uploaded_at: m?.uploaded_at ?? null,
    language: m?.language ?? null,
    entities: m?.entities ?? null,
    error: d.error ?? null,
  };
}

// --- financial --------------------------------------------------------------

function metricDisplayValue(m: WireFinancialMetric): number | string | null {
  if (m.display_value) return m.display_value;
  return m.value ?? null;
}

function adaptMetric(m: WireFinancialMetric): FinancialMetric {
  return {
    name: titleCase(m.name),
    value: metricDisplayValue(m),
    unit: unitLabel(m.unit),
    period: m.period ?? null,
    currency: m.currency ?? null,
    citations: m.source ? [adaptCitation(m.source)] : [],
  };
}

function adaptTrend(t: WireFinancialSummary['trends'][number]): FinancialTrend {
  return {
    metric: titleCase(t.name),
    unit: unitLabel(t.unit),
    points: (t.points ?? [])
      .filter((p) => p.value != null && p.period)
      .map((p) => ({ period: p.period as string, value: p.value as number })),
  };
}

function adaptFinancial(fs?: WireFinancialSummary | null): FinancialSummary | null {
  if (!fs) return null;
  const notesParts: string[] = [];
  if (fs.highlights?.length) notesParts.push(`Highlights: ${fs.highlights.join('; ')}`);
  if (fs.concerns?.length) notesParts.push(`Concerns: ${fs.concerns.join('; ')}`);
  return {
    metrics: (fs.metrics ?? []).map(adaptMetric),
    currency: fs.currency ?? null,
    notes: notesParts.length ? notesParts.join(' · ') : null,
    trends: (fs.trends ?? []).map(adaptTrend).filter((t) => t.points.length > 1),
  };
}

// --- risk -------------------------------------------------------------------

function adaptRisk(r: WireRiskAssessment): Risk {
  return {
    id: r.id,
    title: r.title,
    category: r.category,
    severity: r.severity,
    description: r.rationale,
    likelihood: r.likelihood ?? null,
    mitigation: r.mitigations && r.mitigations.length ? r.mitigations.join(' ') : null,
    citations: adaptCitations(r.evidence),
  };
}

// --- missing info / questions ----------------------------------------------

function adaptMissing(i: WireMissingInfoItem): MissingInfoItem {
  return {
    id: i.id,
    category: titleCase(i.category),
    item: i.title || i.description,
    priority: normPriority(i.priority),
    rationale: i.rationale ?? i.description ?? null,
  };
}

function adaptQuestion(q: WireDiligenceQuestion): DiligenceQuestion {
  return {
    id: q.id,
    question: q.question,
    category: titleCase(q.category),
    priority: normPriority(q.priority),
    rationale: q.rationale ?? null,
  };
}

// --- analysis sections / claims / recommendation ---------------------------

function adaptClaim(c: WireClaim): AnalysisClaim {
  return {
    statement: c.statement,
    evidence_level: normEvidence(c.evidence_level),
    citations: adaptCitations(c.citations),
  };
}

function adaptSection(s: WireFullAnalysis['sections'][number]): AnalysisSection {
  return {
    title: s.name,
    body: s.content,
    claims: (s.claims ?? []).map(adaptClaim),
    citations: adaptCitations(s.citations),
  };
}

function adaptRecommendation(r?: WireInvestmentRecommendation | null): Recommendation | null {
  if (!r) return null;
  return {
    verdict: r.verdict,
    summary: r.rationale,
    rationale: r.key_reasons && r.key_reasons.length ? r.key_reasons.join(' ') : null,
    conditions: r.conditions ?? [],
    citations: adaptCitations(r.citations),
  };
}

// --- top-level analyze / metrics -------------------------------------------

export function adaptAnalysis(res: WireAnalyzeResponse): AnalysisResult {
  const a = res.analysis;
  return {
    report_id: res.report_id ?? null,
    financial_summary: adaptFinancial(a.financial_summary),
    risks: (a.risk_profile?.assessments ?? []).map(adaptRisk),
    missing_info: (a.missing_info?.items ?? []).map(adaptMissing),
    questions: (a.missing_info?.questions ?? []).map(adaptQuestion),
    analysis_sections: (a.sections ?? []).map(adaptSection),
    recommendation: adaptRecommendation(a.recommendation),
    confidence_score: a.recommendation?.confidence_score ?? null,
  };
}

export function adaptMetrics(m: WireMetricsResponse): Metrics {
  return {
    processing_time_ms: m.avg_processing_ms ?? null,
    retrieval_latency_ms: m.avg_retrieval_latency_ms ?? null,
    llm_latency_ms: m.avg_llm_latency_ms ?? null,
    token_usage: {
      prompt_tokens: m.total_input_tokens ?? null,
      completion_tokens: m.total_output_tokens ?? null,
      total_tokens:
        m.total_input_tokens != null || m.total_output_tokens != null
          ? (m.total_input_tokens ?? 0) + (m.total_output_tokens ?? 0)
          : null,
    },
    estimated_cost_usd: m.estimated_cost_usd ?? null,
    risk_distribution: m.risk_distribution ?? null,
    evidence_coverage: m.evidence_coverage ?? null,
    confidence_score: m.avg_confidence_score ?? null,
    documents_processed: m.documents_processed ?? null,
  };
}
