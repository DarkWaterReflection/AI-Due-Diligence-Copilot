/**
 * Shared domain types for the AI Due Diligence Copilot frontend.
 *
 * These mirror the backend Pydantic models (backend/app/models/). Because the
 * two services are built in parallel, fields the backend has not finalised are
 * marked optional and the client tolerates their absence. Any divergence found
 * here should be reconciled with the backend `architect` agent's contracts.
 */

// ---------------------------------------------------------------------------
// Documents
// ---------------------------------------------------------------------------

export type DocumentStatus =
  | 'uploaded'
  | 'queued'
  | 'processing'
  | 'processed'
  | 'failed';

export type DocumentType =
  | 'pitch_deck'
  | 'financial_statement'
  | 'income_statement'
  | 'balance_sheet'
  | 'cash_flow'
  | 'customer_interview'
  | 'board_deck'
  | 'data_room'
  | 'product_doc'
  | 'market_research'
  | 'cap_table'
  | 'legal'
  | 'commercial_agreement'
  | 'technical_doc'
  | 'spreadsheet'
  | 'other';

export interface DocumentMeta {
  id: string;
  filename: string;
  doc_type: DocumentType | string;
  status: DocumentStatus | string;
  pages?: number | null;
  size_bytes?: number | null;
  uploaded_at?: string | null;
  processed_at?: string | null;
  language?: string | null;
  page_count?: number | null;
  word_count?: number | null;
  entities?: string[] | null;
  error?: string | null;
  /** Backend may return additional metadata; keep it addressable without loss. */
  [key: string]: unknown;
}

export interface UploadResponse {
  documents: DocumentMeta[];
}

// ---------------------------------------------------------------------------
// Chat & citations
// ---------------------------------------------------------------------------

export interface Citation {
  document_id: string;
  document_name: string;
  page?: number | null;
  slide?: number | null;
  section?: string | null;
  snippet: string;
  score?: number | null;
  chunk_id?: string | null;
}

export type ChatRole = 'user' | 'assistant';

export interface ChatTurn {
  role: ChatRole;
  content: string;
}

export interface ChatMessage extends ChatTurn {
  id: string;
  citations?: Citation[];
  pending?: boolean;
  error?: boolean;
  createdAt: number;
}

export interface ChatRequest {
  message: string;
  history: ChatTurn[];
}

export interface ChatResponse {
  answer: string;
  citations: Citation[];
}

// ---------------------------------------------------------------------------
// Financial analysis
// ---------------------------------------------------------------------------

export interface FinancialMetric {
  name: string;
  value?: number | string | null;
  unit?: string | null;
  period?: string | null;
  currency?: string | null;
  citations?: Citation[];
  /** Optional time-series for trend charts: [{ period, value }]. */
  series?: FinancialSeriesPoint[];
}

export interface FinancialSeriesPoint {
  period: string;
  value: number;
}

export interface FinancialSummary {
  metrics: FinancialMetric[];
  currency?: string | null;
  notes?: string | null;
  trends?: FinancialTrend[];
}

export interface FinancialTrend {
  metric: string;
  unit?: string | null;
  points: FinancialSeriesPoint[];
}

// ---------------------------------------------------------------------------
// Risk analysis
// ---------------------------------------------------------------------------

export type RiskSeverity = 'low' | 'moderate' | 'high' | 'critical';

export type RiskCategory =
  | 'market'
  | 'financial'
  | 'competitive'
  | 'operational'
  | 'execution'
  | 'regulatory'
  | 'technology'
  | 'cybersecurity'
  | 'customer_concentration'
  | 'supplier_concentration'
  | 'founder'
  | 'talent'
  | 'liquidity'
  | string;

export interface Risk {
  id?: string;
  title: string;
  category: RiskCategory;
  severity: RiskSeverity | string;
  description: string;
  likelihood?: string | null;
  impact?: string | null;
  mitigation?: string | null;
  citations?: Citation[];
}

// ---------------------------------------------------------------------------
// Missing information & diligence questions
// ---------------------------------------------------------------------------

export type MissingInfoPriority = 'low' | 'medium' | 'high' | 'critical';

export interface MissingInfoItem {
  id?: string;
  category: string;
  item: string;
  priority?: MissingInfoPriority | string;
  rationale?: string | null;
}

export interface DiligenceQuestion {
  id?: string;
  question: string;
  category?: string | null;
  priority?: MissingInfoPriority | string;
  rationale?: string | null;
}

// ---------------------------------------------------------------------------
// LLM analysis sections
// ---------------------------------------------------------------------------

export type EvidenceLevel = 'verified_fact' | 'inference' | 'assumption' | string;

export interface AnalysisClaim {
  statement: string;
  evidence_level: EvidenceLevel;
  citations?: Citation[];
}

export interface AnalysisSection {
  id?: string;
  title: string;
  summary?: string | null;
  body?: string | null;
  claims?: AnalysisClaim[];
  citations?: Citation[];
}

export type RecommendationVerdict =
  | 'strong_pursue'
  | 'pursue'
  | 'proceed_with_caution'
  | 'hold'
  | 'pass'
  | string;

export interface Recommendation {
  verdict: RecommendationVerdict;
  summary: string;
  rationale?: string | null;
  conditions?: string[];
  citations?: Citation[];
}

// ---------------------------------------------------------------------------
// Full analysis payload (POST /analyze)
// ---------------------------------------------------------------------------

export interface AnalysisResult {
  report_id?: string | null;
  financial_summary?: FinancialSummary | null;
  risks?: Risk[];
  missing_info?: MissingInfoItem[];
  questions?: DiligenceQuestion[];
  analysis_sections?: AnalysisSection[];
  recommendation?: Recommendation | null;
  confidence_score?: number | null;
  generated_at?: string | null;
}

// ---------------------------------------------------------------------------
// Investment report (GET /report/{id}) — 13 sections
// ---------------------------------------------------------------------------

export interface ReportSection {
  id?: string;
  title: string;
  body?: string | null;
  claims?: AnalysisClaim[];
  citations?: Citation[];
}

export interface InvestmentReport {
  id: string;
  company_name?: string | null;
  generated_at?: string | null;
  sections: ReportSection[];
  recommendation?: Recommendation | null;
  confidence_score?: number | null;
}

export type ExportFormat = 'pdf' | 'markdown' | 'html';

export interface ExportRequest {
  report_id: string;
  format: ExportFormat;
}

// ---------------------------------------------------------------------------
// Observability (GET /metrics, GET /health)
// ---------------------------------------------------------------------------

export interface HealthResponse {
  status: string;
  version?: string | null;
  [key: string]: unknown;
}

export interface Metrics {
  processing_time_ms?: number | null;
  retrieval_latency_ms?: number | null;
  llm_latency_ms?: number | null;
  token_usage?: TokenUsage | null;
  estimated_cost_usd?: number | null;
  risk_distribution?: Partial<Record<RiskSeverity, number>> | null;
  evidence_coverage?: number | null;
  confidence_score?: number | null;
  documents_processed?: number | null;
  [key: string]: unknown;
}

export interface TokenUsage {
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  total_tokens?: number | null;
}

// ---------------------------------------------------------------------------
// Client-side helpers
// ---------------------------------------------------------------------------

export interface ApiError {
  status: number;
  message: string;
  detail?: unknown;
}

export type AsyncState<T> = {
  data: T | null;
  loading: boolean;
  error: ApiError | null;
};
