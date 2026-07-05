import { useMemo, useState } from 'react';
import { useApp } from '@/store/AppStore';
import { AnalysisGate, ReanalyzeButton } from '@/components/analysis/AnalysisGate';
import { CitationList } from '@/components/evidence/CitationChip';
import { Badge, EmptyState } from '@/components/common/Common';
import { severityRank, severityVar, titleCase } from '@/lib/format';
import type { Risk, RiskSeverity } from '@/types';
import './risk.css';

const SEVERITIES: RiskSeverity[] = ['critical', 'high', 'moderate', 'low'];

export function RiskDashboard() {
  return (
    <AnalysisGate>
      <RiskDashboardInner />
    </AnalysisGate>
  );
}

function RiskDashboardInner() {
  const { analysis } = useApp();
  const risks = useMemo(
    () => [...(analysis?.risks ?? [])].sort((a, b) => severityRank(a.severity) - severityRank(b.severity)),
    [analysis],
  );
  const [severityFilter, setSeverityFilter] = useState<string | null>(null);

  const counts = useMemo(() => {
    const c: Record<string, number> = { critical: 0, high: 0, moderate: 0, low: 0 };
    for (const r of risks) {
      const key = String(r.severity).toLowerCase();
      c[key] = (c[key] ?? 0) + 1;
    }
    return c;
  }, [risks]);

  const byCategory = useMemo(() => {
    const map = new Map<string, Risk[]>();
    for (const r of risks) {
      if (severityFilter && String(r.severity).toLowerCase() !== severityFilter) continue;
      const key = String(r.category);
      map.set(key, [...(map.get(key) ?? []), r]);
    }
    return Array.from(map.entries()).sort((a, b) => severityRank(a[1][0]?.severity) - severityRank(b[1][0]?.severity));
  }, [risks, severityFilter]);

  if (risks.length === 0) {
    return <EmptyState title="No risks identified" hint="The analysis did not surface any material risks in the data room." icon="✓" />;
  }

  return (
    <div className="risk-dash">
      <div className="risk-summary">
        {SEVERITIES.map((sev) => (
          <button
            key={sev}
            className={`risk-stat ${severityFilter === sev ? 'active' : ''}`}
            style={{ '--sev': severityVar(sev) } as React.CSSProperties}
            onClick={() => setSeverityFilter(severityFilter === sev ? null : sev)}
          >
            <span className="risk-stat-count">{counts[sev] ?? 0}</span>
            <span className="risk-stat-label">{titleCase(sev)}</span>
          </button>
        ))}
        <div className="risk-summary-actions">
          {severityFilter && (
            <button className="btn btn-sm btn-ghost" onClick={() => setSeverityFilter(null)}>Clear filter</button>
          )}
          <ReanalyzeButton />
        </div>
      </div>

      <div className="risk-categories">
        {byCategory.map(([category, items]) => (
          <div key={category} className="risk-category">
            <div className="risk-category-head">
              <h4>{titleCase(category)}</h4>
              <span className="muted">{items.length}</span>
            </div>
            <div className="risk-cards">
              {items.map((r, i) => (
                <RiskCard key={r.id ?? `${category}-${i}`} risk={r} />
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function RiskCard({ risk }: { risk: Risk }) {
  const [open, setOpen] = useState(false);
  const color = severityVar(risk.severity);
  return (
    <article className="risk-card" style={{ borderLeftColor: color }}>
      <header className="risk-card-head" onClick={() => setOpen((v) => !v)}>
        <div className="risk-card-title">
          <Badge color={color} soft={false}>{titleCase(String(risk.severity))}</Badge>
          <h5>{risk.title}</h5>
        </div>
        <button className="btn btn-ghost btn-sm" aria-expanded={open} aria-label="Toggle details">
          {open ? '−' : '+'}
        </button>
      </header>
      <p className="risk-card-desc">{risk.description}</p>
      {open && (
        <div className="risk-card-detail fade-in">
          {risk.impact && <DetailRow label="Impact" value={risk.impact} />}
          {risk.likelihood && <DetailRow label="Likelihood" value={risk.likelihood} />}
          {risk.mitigation && <DetailRow label="Mitigation" value={risk.mitigation} />}
          <CitationList citations={risk.citations} />
        </div>
      )}
    </article>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="risk-detail-row">
      <span className="muted">{label}</span>
      <span>{value}</span>
    </div>
  );
}
