/**
 * Wire types — an exact mirror of the backend Pydantic models
 * (backend/app/models/*.py). These describe what the API sends and receives on
 * the network. They are adapted into the friendlier view-models in
 * `types/index.ts` by `lib/adapt.ts`, so UI components never touch wire shapes
 * directly. Keep this file in lock-step with the backend contract.
 */

// --- chunk.py ---------------------------------------------------------------

export interface WireCitation {
  document_id: string;
  document_name: string;
  page?: number | null;
  slide?: number | null;
  section?: string | null;
  snippet: string;
  chunk_id?: string | null;
}

// --- document.py ------------------------------------------------------------

export interface WireDocumentMetadata {
  document_id: string;
  filename: string;
  source_format?: string;
  document_type?: string;
  title?: string | null;
  author?: string | null;
  company?: string | null;
  created_date?: string | null;
  page_count?: number | null;
  size_bytes?: number | null;
  language?: string | null;
  content_hash?: string | null;
  entities?: string[];
  tags?: string[];
  uploaded_at?: string | null;
  extra?: Record<string, unknown>;
}

// --- api.py (upload) --------------------------------------------------------

export interface WireUploadedDocument {
  document_id: string;
  filename: string;
  document_type: string;
  status: string; // 'ingested' | 'duplicate' | 'failed'
  metadata?: WireDocumentMetadata | null;
  error?: string | null;
}

export interface WireUploadResponse {
  session_id: string;
  documents: WireUploadedDocument[];
  ingested_count: number;
  failed_count: number;
}

// --- chat.py ----------------------------------------------------------------

export interface WireChatMessage {
  id?: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  citations?: WireCitation[];
  created_at?: string;
}

export interface WireChatRequest {
  session_id?: string | null;
  message: string;
  history: WireChatMessage[];
  top_k?: number;
}

export interface WireChatResponse {
  answer: string;
  citations: WireCitation[];
  session_id?: string | null;
  message_id?: string;
}

// --- financial.py -----------------------------------------------------------

export interface WireFinancialMetric {
  name: string;
  value?: number | null;
  display_value?: string | null;
  unit?: string;
  period?: string | null;
  currency?: string;
  source?: WireCitation | null;
  extraction_method?: string;
  confidence?: number;
  notes?: string | null;
}

export interface WireFinancialTrend {
  name: string;
  unit?: string;
  points: WireFinancialMetric[];
  cagr?: number | null;
  direction?: string | null;
  commentary?: string | null;
}

export interface WireFinancialSummary {
  metrics: WireFinancialMetric[];
  trends: WireFinancialTrend[];
  currency?: string;
  as_of_period?: string | null;
  highlights?: string[];
  concerns?: string[];
}

// --- risk.py ----------------------------------------------------------------

export interface WireRiskAssessment {
  id?: string;
  category: string;
  severity: string;
  title: string;
  rationale: string;
  evidence?: WireCitation[];
  confidence?: number;
  mitigations?: string[];
  likelihood?: string | null;
}

export interface WireRiskProfile {
  assessments: WireRiskAssessment[];
  overall_severity?: string | null;
  summary?: string | null;
}

// --- missing_info.py --------------------------------------------------------

export interface WireMissingInfoItem {
  id?: string;
  category: string;
  priority?: string; // P0..P3
  title: string;
  description: string;
  rationale?: string | null;
  related_risk?: string | null;
}

export interface WireDiligenceQuestion {
  id?: string;
  question: string;
  category: string;
  priority?: string;
  rationale?: string | null;
  related_item_id?: string | null;
}

export interface WireMissingInfoReport {
  items: WireMissingInfoItem[];
  questions: WireDiligenceQuestion[];
  coverage_score?: number | null;
}

// --- analysis.py ------------------------------------------------------------

export interface WireClaim {
  id?: string;
  statement: string;
  evidence_level: string; // verified_fact | reasonable_inference | open_assumption
  citations?: WireCitation[];
  confidence?: number;
}

export interface WireAnalysisSection {
  name: string;
  content: string;
  claims?: WireClaim[];
  citations?: WireCitation[];
}

export interface WireSWOTItem {
  text: string;
  citations?: WireCitation[];
}

export interface WireSWOT {
  strengths: WireSWOTItem[];
  weaknesses: WireSWOTItem[];
  opportunities: WireSWOTItem[];
  threats: WireSWOTItem[];
}

export interface WireInvestmentRecommendation {
  verdict: string; // strong_yes | yes | conditional | no | strong_no
  confidence_score: number; // 0..100
  rationale: string;
  key_reasons?: string[];
  conditions?: string[];
  citations?: WireCitation[];
}

export interface WireFullAnalysis {
  analysis_id: string;
  company_name?: string | null;
  sections: WireAnalysisSection[];
  swot?: WireSWOT | null;
  financial_summary?: WireFinancialSummary | null;
  risk_profile?: WireRiskProfile | null;
  missing_info?: WireMissingInfoReport | null;
  recommendation?: WireInvestmentRecommendation | null;
}

export interface WireUsageStats {
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  estimated_cost_usd?: number;
  latency_ms?: number;
  model?: string | null;
}

export interface WireAnalyzeRequest {
  session_id: string;
  company_name?: string | null;
  focus_areas?: string[];
}

export interface WireAnalyzeResponse {
  session_id: string;
  analysis: WireFullAnalysis;
  report_id?: string | null;
  usage?: WireUsageStats;
}

// --- report.py --------------------------------------------------------------

export interface WireReportSection {
  name: string;
  heading: string;
  content: string;
  citations?: WireCitation[];
  order?: number;
}

export interface WireInvestmentReport {
  report_id: string;
  analysis_id?: string | null;
  company_name?: string | null;
  title?: string;
  generated_at?: string | null;
  sections: WireReportSection[];
  recommendation?: WireInvestmentRecommendation | null;
  confidence_score?: number | null;
}

export interface WireReportResponse {
  report: WireInvestmentReport;
}

export type WireExportFormat = 'pdf' | 'markdown' | 'html';

export interface WireExportRequest {
  report_id: string;
  format: WireExportFormat;
}

export interface WireExportResponse {
  report_id: string;
  format: WireExportFormat;
  filename: string;
  download_url?: string | null;
  content_base64?: string | null;
}

// --- api.py (health / metrics) ---------------------------------------------

export interface WireHealthResponse {
  status: 'ok' | 'degraded' | 'down' | string;
  version?: string;
  timestamp?: string;
  components?: Record<string, string>;
}

export interface WireMetricsResponse {
  documents_processed?: number;
  avg_processing_ms?: number;
  avg_retrieval_latency_ms?: number;
  avg_llm_latency_ms?: number;
  total_input_tokens?: number;
  total_output_tokens?: number;
  estimated_cost_usd?: number;
  risk_distribution?: Record<string, number>;
  evidence_coverage?: number | null;
  avg_confidence_score?: number | null;
  uptime_seconds?: number;
}
