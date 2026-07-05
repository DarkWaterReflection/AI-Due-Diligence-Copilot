/** Formatting and display helpers shared across feature components. */

import type { DocumentType, EvidenceLevel, RiskSeverity } from '@/types';

export function formatBytes(bytes?: number | null): string {
  if (bytes == null || Number.isNaN(bytes)) return '—';
  if (bytes === 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

export function formatNumber(value?: number | string | null, opts?: Intl.NumberFormatOptions): string {
  if (value == null || value === '') return '—';
  const n = typeof value === 'string' ? Number(value.replace(/[, $%]/g, '')) : value;
  if (Number.isNaN(n)) return String(value);
  return new Intl.NumberFormat('en-US', opts).format(n);
}

export function formatCurrency(value?: number | string | null, currency = 'USD'): string {
  if (value == null || value === '') return '—';
  const n = typeof value === 'string' ? Number(value.replace(/[, $]/g, '')) : value;
  if (Number.isNaN(n)) return String(value);
  const abs = Math.abs(n);
  if (abs >= 1_000_000_000) return `${sign(n)}$${(abs / 1e9).toFixed(1)}B`;
  if (abs >= 1_000_000) return `${sign(n)}$${(abs / 1e6).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign(n)}$${(abs / 1e3).toFixed(1)}K`;
  return new Intl.NumberFormat('en-US', { style: 'currency', currency, maximumFractionDigits: 0 }).format(n);
}

function sign(n: number): string {
  return n < 0 ? '-' : '';
}

export function formatPercent(value?: number | null, fractionDigits = 0): string {
  if (value == null || Number.isNaN(value)) return '—';
  // Accept both 0–1 and 0–100 conventions; treat <=1 as a ratio.
  const pct = Math.abs(value) <= 1 ? value * 100 : value;
  return `${pct.toFixed(fractionDigits)}%`;
}

export function formatDate(value?: string | null): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' });
}

export function formatMs(value?: number | null): string {
  if (value == null || Number.isNaN(value)) return '—';
  if (value >= 1000) return `${(value / 1000).toFixed(2)} s`;
  return `${Math.round(value)} ms`;
}

export function titleCase(value: string): string {
  return value
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .trim();
}

export const DOC_TYPE_LABELS: Record<string, string> = {
  pitch_deck: 'Pitch Deck',
  financial_statement: 'Financials',
  income_statement: 'Income Statement',
  balance_sheet: 'Balance Sheet',
  cash_flow: 'Cash Flow',
  customer_interview: 'Customer Interview',
  board_deck: 'Board Deck',
  data_room: 'Data Room',
  product_doc: 'Product',
  market_research: 'Market Research',
  cap_table: 'Cap Table',
  legal: 'Legal',
  commercial_agreement: 'Commercial',
  technical_doc: 'Technical',
  spreadsheet: 'Spreadsheet',
  other: 'Other',
};

export function docTypeLabel(t?: DocumentType | string | null): string {
  if (!t) return 'Unknown';
  return DOC_TYPE_LABELS[t] ?? titleCase(String(t));
}

export const SEVERITY_ORDER: Record<string, number> = {
  critical: 0,
  high: 1,
  moderate: 2,
  low: 3,
};

export function severityRank(s?: RiskSeverity | string | null): number {
  return SEVERITY_ORDER[String(s ?? '').toLowerCase()] ?? 4;
}

export function severityVar(s?: RiskSeverity | string | null): string {
  const key = String(s ?? '').toLowerCase();
  const map: Record<string, string> = {
    low: 'var(--sev-low)',
    moderate: 'var(--sev-moderate)',
    medium: 'var(--sev-moderate)',
    high: 'var(--sev-high)',
    critical: 'var(--sev-critical)',
  };
  return map[key] ?? 'var(--text-faint)';
}

export const EVIDENCE_LABELS: Record<string, string> = {
  verified_fact: 'Verified fact',
  inference: 'Inference',
  assumption: 'Assumption',
};

export function evidenceLabel(level?: EvidenceLevel | string | null): string {
  if (!level) return 'Unlabeled';
  return EVIDENCE_LABELS[level] ?? titleCase(String(level));
}

export function evidenceVar(level?: EvidenceLevel | string | null): string {
  const map: Record<string, string> = {
    verified_fact: 'var(--ev-verified)',
    inference: 'var(--ev-inference)',
    assumption: 'var(--ev-assumption)',
  };
  return map[String(level ?? '')] ?? 'var(--text-faint)';
}

export function fileExtension(name: string): string {
  const m = /\.([a-z0-9]+)$/i.exec(name);
  return m ? m[1].toUpperCase() : 'FILE';
}
