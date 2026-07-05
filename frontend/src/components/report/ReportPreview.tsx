import { useMemo } from 'react';
import { useApp } from '@/store/AppStore';
import { AnalysisGate, ReanalyzeButton } from '@/components/analysis/AnalysisGate';
import { CitationList } from '@/components/evidence/CitationChip';
import { ConfidenceMeter } from '@/components/common/Common';
import { EvidenceBadge } from './EvidenceBadge';
import { ExportButton } from './ExportButton';
import { titleCase } from '@/lib/format';
import type { AnalysisClaim, AnalysisSection, Recommendation } from '@/types';
import './report.css';

const VERDICT_COLOR: Record<string, string> = {
  strong_pursue: 'var(--success)',
  pursue: 'var(--success)',
  proceed_with_caution: 'var(--warning)',
  hold: 'var(--warning)',
  pass: 'var(--danger)',
};

/** Investment Committee report preview with per-claim evidence-level badges. */
export function ReportPreview() {
  return (
    <AnalysisGate>
      <ReportInner />
    </AnalysisGate>
  );
}

function ReportInner() {
  const { analysis } = useApp();
  const sections = analysis?.analysis_sections ?? [];
  const recommendation = analysis?.recommendation ?? null;
  const reportId = analysis?.report_id ?? null;

  const evidenceStats = useMemo(() => countEvidence(sections), [sections]);

  return (
    <div className="report">
      <header className="report-toolbar">
        <div className="report-toolbar-left">
          <h3>Investment report</h3>
          <span className="muted">{sections.length} section{sections.length === 1 ? '' : 's'}</span>
        </div>
        <div className="report-toolbar-right">
          <ReanalyzeButton />
          <ExportButton reportId={reportId} />
        </div>
      </header>

      {recommendation && <RecommendationCard rec={recommendation} confidence={analysis?.confidence_score} />}

      {evidenceStats.total > 0 && (
        <div className="report-legend">
          <span className="muted">Evidence basis:</span>
          <span className="report-legend-item"><EvidenceBadge level="verified_fact" /> {evidenceStats.verified_fact}</span>
          <span className="report-legend-item"><EvidenceBadge level="inference" /> {evidenceStats.inference}</span>
          <span className="report-legend-item"><EvidenceBadge level="assumption" /> {evidenceStats.assumption}</span>
        </div>
      )}

      <div className="report-sections">
        {sections.length === 0 ? (
          <p className="muted">No narrative sections were produced. Try re-running the analysis.</p>
        ) : (
          sections.map((s, i) => <ReportSectionView key={s.id ?? i} index={i + 1} section={s} />)
        )}
      </div>
    </div>
  );
}

function RecommendationCard({ rec, confidence }: { rec: Recommendation; confidence?: number | null }) {
  const color = VERDICT_COLOR[String(rec.verdict).toLowerCase()] ?? 'var(--accent)';
  return (
    <div className="report-rec card" style={{ borderColor: color }}>
      <div className="report-rec-head">
        <div className="report-rec-verdict" style={{ background: color }}>
          {titleCase(String(rec.verdict))}
        </div>
        {confidence != null && (
          <div className="report-rec-confidence">
            <span className="muted">Confidence</span>
            <ConfidenceMeter score={confidence} />
          </div>
        )}
      </div>
      <p className="report-rec-summary">{rec.summary}</p>
      {rec.rationale && <p className="report-rec-rationale muted">{rec.rationale}</p>}
      {rec.conditions && rec.conditions.length > 0 && (
        <div className="report-rec-conditions">
          <span className="muted" style={{ fontSize: 12, fontWeight: 600 }}>Conditions</span>
          <ul>
            {rec.conditions.map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </div>
      )}
      <CitationList citations={rec.citations} />
    </div>
  );
}

function ReportSectionView({ section, index }: { section: AnalysisSection; index: number }) {
  return (
    <article className="report-section card">
      <header className="report-section-head">
        <span className="report-section-num">{String(index).padStart(2, '0')}</span>
        <h4>{section.title}</h4>
      </header>
      {section.summary && <p className="report-section-summary">{section.summary}</p>}
      {section.body && <p className="report-section-body">{section.body}</p>}
      {section.claims && section.claims.length > 0 && (
        <ul className="report-claims">
          {section.claims.map((claim, i) => <ClaimRow key={i} claim={claim} />)}
        </ul>
      )}
      <CitationList citations={section.citations} />
    </article>
  );
}

function ClaimRow({ claim }: { claim: AnalysisClaim }) {
  return (
    <li className="report-claim">
      <div className="report-claim-head">
        <EvidenceBadge level={claim.evidence_level} />
      </div>
      <div className="report-claim-body">
        <span className="report-claim-text">{claim.statement}</span>
        <CitationList citations={claim.citations} />
      </div>
    </li>
  );
}

function countEvidence(sections: AnalysisSection[]) {
  const stats = { verified_fact: 0, inference: 0, assumption: 0, total: 0 };
  for (const s of sections) {
    for (const c of s.claims ?? []) {
      const key = String(c.evidence_level) as keyof typeof stats;
      if (key in stats && key !== 'total') {
        stats[key] += 1;
        stats.total += 1;
      }
    }
  }
  return stats;
}
