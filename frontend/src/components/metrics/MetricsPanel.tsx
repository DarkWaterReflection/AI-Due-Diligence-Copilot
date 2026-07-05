import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import { useApp } from '@/store/AppStore';
import { StatTile, EmptyState } from '@/components/common/Common';
import { formatMs, formatNumber, formatPercent, severityVar, titleCase } from '@/lib/format';
import './metrics.css';

/** Observability panel: latencies, token usage, cost, evidence coverage, risk mix. */
export function MetricsPanel() {
  const { metrics, refreshMetrics, health } = useApp();

  if (!metrics) {
    return (
      <EmptyState
        title="No metrics available"
        hint={
          health === 'down'
            ? 'The backend is unreachable. Metrics will appear once it is online.'
            : 'Run an analysis to populate processing metrics.'
        }
        icon="📈"
        action={<button className="btn btn-sm" onClick={() => void refreshMetrics()}>Refresh</button>}
      />
    );
  }

  const tokens = metrics.token_usage;
  const riskDist = metrics.risk_distribution ?? {};
  const riskData = Object.entries(riskDist)
    .filter(([, v]) => (v ?? 0) > 0)
    .map(([k, v]) => ({ name: titleCase(k), value: v as number, color: severityVar(k) }));

  return (
    <div className="metrics-panel">
      <div className="metrics-head">
        <h3>Observability</h3>
        <button className="btn btn-sm" onClick={() => void refreshMetrics()}>Refresh</button>
      </div>

      <div className="metrics-grid">
        <StatTile label="Processing time" value={formatMs(metrics.processing_time_ms)} />
        <StatTile label="Retrieval latency" value={formatMs(metrics.retrieval_latency_ms)} />
        <StatTile label="LLM latency" value={formatMs(metrics.llm_latency_ms)} />
        <StatTile
          label="Estimated cost"
          value={metrics.estimated_cost_usd != null ? `$${formatNumber(metrics.estimated_cost_usd, { maximumFractionDigits: 4 })}` : '—'}
          accent="var(--success)"
        />
        <StatTile
          label="Evidence coverage"
          value={formatPercent(metrics.evidence_coverage)}
          accent="var(--info)"
        />
        <StatTile
          label="Confidence"
          value={formatPercent(metrics.confidence_score)}
          accent="var(--accent)"
        />
        {metrics.documents_processed != null && (
          <StatTile label="Documents processed" value={formatNumber(metrics.documents_processed)} />
        )}
      </div>

      <div className="metrics-lower">
        {tokens && (
          <div className="metrics-tokens card">
            <h4>Token usage</h4>
            <div className="token-rows">
              <TokenRow label="Prompt" value={tokens.prompt_tokens} />
              <TokenRow label="Completion" value={tokens.completion_tokens} />
              <TokenRow label="Total" value={tokens.total_tokens} strong />
            </div>
          </div>
        )}

        {riskData.length > 0 && (
          <div className="metrics-risk card">
            <h4>Risk distribution</h4>
            <div className="metrics-risk-body">
              <ResponsiveContainer width={140} height={140}>
                <PieChart>
                  <Pie data={riskData} dataKey="value" nameKey="name" innerRadius={38} outerRadius={64} paddingAngle={2}>
                    {riskData.map((d) => (
                      <Cell key={d.name} fill={d.color} stroke="var(--bg-panel)" strokeWidth={2} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      background: 'var(--bg-elevated)',
                      border: '1px solid var(--border-strong)',
                      borderRadius: 8,
                      fontSize: 12,
                      color: 'var(--text)',
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
              <ul className="metrics-risk-legend">
                {riskData.map((d) => (
                  <li key={d.name}>
                    <span className="metrics-risk-swatch" style={{ background: d.color }} />
                    {d.name}
                    <span className="muted">{d.value}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function TokenRow({ label, value, strong }: { label: string; value?: number | null; strong?: boolean }) {
  return (
    <div className={`token-row ${strong ? 'strong' : ''}`}>
      <span className="muted">{label}</span>
      <span className="mono">{value != null ? formatNumber(value) : '—'}</span>
    </div>
  );
}
