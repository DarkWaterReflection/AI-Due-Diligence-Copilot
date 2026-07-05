import { useMemo } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useApp } from '@/store/AppStore';
import { AnalysisGate, ReanalyzeButton } from '@/components/analysis/AnalysisGate';
import { CitationList } from '@/components/evidence/CitationChip';
import { EmptyState } from '@/components/common/Common';
import { formatNumber } from '@/lib/format';
import type { FinancialMetric, FinancialTrend } from '@/types';
import './financial.css';

export function FinancialDashboard() {
  return (
    <AnalysisGate>
      <FinancialInner />
    </AnalysisGate>
  );
}

function FinancialInner() {
  const { analysis } = useApp();
  const summary = analysis?.financial_summary;
  const metrics = summary?.metrics ?? [];
  const trends = useMemo(() => resolveTrends(summary?.trends, metrics), [summary, metrics]);

  if (metrics.length === 0 && trends.length === 0) {
    return (
      <EmptyState
        title="No financial metrics extracted"
        hint="The analysis did not find financial statements or KPI tables in the uploaded documents."
        icon="💹"
      />
    );
  }

  return (
    <div className="fin-dash">
      <div className="fin-head">
        <h3>Financial overview</h3>
        <ReanalyzeButton />
      </div>

      {metrics.length > 0 && (
        <div className="fin-metrics">
          {metrics.map((m, i) => (
            <MetricCard key={`${m.name}-${i}`} metric={m} currency={summary?.currency ?? undefined} />
          ))}
        </div>
      )}

      {trends.length > 0 && (
        <div className="fin-trends">
          {trends.map((t) => (
            <TrendChart key={t.metric} trend={t} />
          ))}
        </div>
      )}

      {summary?.notes && <p className="fin-notes muted">{summary.notes}</p>}
    </div>
  );
}

function MetricCard({ metric, currency }: { metric: FinancialMetric; currency?: string }) {
  const display = formatMetricValue(metric, currency);
  const spark = metric.series && metric.series.length > 1 ? metric.series : null;
  return (
    <div className="fin-metric card">
      <span className="fin-metric-label muted">{metric.name}</span>
      <span className="fin-metric-value">{display}</span>
      {metric.period && <span className="fin-metric-period faint">{metric.period}</span>}
      {spark && (
        <div className="fin-spark">
          <ResponsiveContainer width="100%" height={36}>
            <AreaChart data={spark} margin={{ top: 2, bottom: 2, left: 0, right: 0 }}>
              <defs>
                <linearGradient id={`sp-${metric.name}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.5} />
                  <stop offset="100%" stopColor="var(--accent)" stopOpacity={0} />
                </linearGradient>
              </defs>
              <Area type="monotone" dataKey="value" stroke="var(--accent)" strokeWidth={1.5} fill={`url(#sp-${metric.name})`} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
      {metric.citations && metric.citations.length > 0 && <CitationList citations={metric.citations} />}
    </div>
  );
}

function TrendChart({ trend }: { trend: FinancialTrend }) {
  return (
    <div className="fin-trend card">
      <div className="fin-trend-head">
        <h4>{trend.metric}</h4>
        {trend.unit && <span className="muted">{trend.unit}</span>}
      </div>
      <ResponsiveContainer width="100%" height={200}>
        <LineChart data={trend.points} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
          <XAxis dataKey="period" tick={{ fontSize: 11, fill: 'var(--text-faint)' }} tickLine={false} axisLine={{ stroke: 'var(--border)' }} />
          <YAxis
            tick={{ fontSize: 11, fill: 'var(--text-faint)' }}
            tickLine={false}
            axisLine={false}
            width={48}
            tickFormatter={(v) => formatNumber(v, { notation: 'compact' })}
          />
          <Tooltip
            contentStyle={{
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-strong)',
              borderRadius: 8,
              fontSize: 12,
              color: 'var(--text)',
            }}
            labelStyle={{ color: 'var(--text-muted)' }}
            formatter={(v: number) => [formatNumber(v), trend.metric]}
          />
          <Line type="monotone" dataKey="value" stroke="var(--accent)" strokeWidth={2} dot={{ r: 3, fill: 'var(--accent)' }} activeDot={{ r: 5 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

// ---- helpers ----

function formatMetricValue(m: FinancialMetric, currency?: string): string {
  if (m.value == null || m.value === '') return '—';
  const unit = m.unit ?? '';
  if (typeof m.value === 'string') return m.value;
  const isPct = /%|percent/i.test(unit) || /margin|growth|churn|rate/i.test(m.name);
  if (isPct) return `${formatNumber(m.value, { maximumFractionDigits: 1 })}%`;
  const isMoney = /\$|usd|revenue|arr|mrr|ebitda|burn|cash|cac|ltv|capital|valuation/i.test(`${unit} ${m.name}`);
  if (isMoney) return formatNumber(m.value, { notation: 'compact', maximumFractionDigits: 1, style: 'currency', currency: currency ?? 'USD' });
  return `${formatNumber(m.value)}${unit ? ` ${unit}` : ''}`;
}

/** Prefer explicit trends; otherwise synthesise from metric series. */
function resolveTrends(trends: FinancialTrend[] | undefined, metrics: FinancialMetric[]): FinancialTrend[] {
  if (trends && trends.length) return trends.filter((t) => t.points && t.points.length > 1);
  return metrics
    .filter((m) => m.series && m.series.length > 1)
    .map((m) => ({ metric: m.name, unit: m.unit ?? undefined, points: m.series! }));
}
