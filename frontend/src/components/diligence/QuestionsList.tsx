import { useMemo, useState } from 'react';
import { useApp } from '@/store/AppStore';
import { AnalysisGate, ReanalyzeButton } from '@/components/analysis/AnalysisGate';
import { Badge, EmptyState } from '@/components/common/Common';
import { titleCase } from '@/lib/format';
import './diligence.css';

const PRIORITY_ORDER: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };
function priorityColor(p?: string): string {
  const map: Record<string, string> = {
    critical: 'var(--sev-critical)',
    high: 'var(--sev-high)',
    medium: 'var(--sev-moderate)',
    low: 'var(--sev-low)',
  };
  return map[String(p ?? '').toLowerCase()] ?? 'var(--text-faint)';
}

/** Generated follow-up questions for management / the deal team. */
export function QuestionsList() {
  return (
    <AnalysisGate>
      <QuestionsInner />
    </AnalysisGate>
  );
}

function QuestionsInner() {
  const { analysis } = useApp();
  const questions = analysis?.questions ?? [];
  const [copied, setCopied] = useState(false);

  const sorted = useMemo(
    () =>
      [...questions].sort(
        (a, b) => (PRIORITY_ORDER[String(a.priority).toLowerCase()] ?? 9) - (PRIORITY_ORDER[String(b.priority).toLowerCase()] ?? 9),
      ),
    [questions],
  );

  if (questions.length === 0) {
    return <EmptyState title="No questions generated" hint="Run or re-run the analysis to generate management questions." icon="❔" />;
  }

  const copyAll = async () => {
    const text = sorted.map((q, i) => `${i + 1}. ${q.question}`).join('\n');
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* clipboard unavailable — no-op */
    }
  };

  return (
    <div className="dd-checklist">
      <div className="dd-head">
        <div>
          <h3>Recommended follow-up questions</h3>
          <span className="muted">{questions.length} questions for management</span>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="btn btn-sm" onClick={copyAll}>{copied ? 'Copied!' : 'Copy all'}</button>
          <ReanalyzeButton />
        </div>
      </div>

      <ol className="q-list">
        {sorted.map((q, i) => (
          <li key={q.id ?? i} className="q-item">
            <span className="q-num">{i + 1}</span>
            <div className="q-main">
              <div className="q-row">
                <span className="q-text">{q.question}</span>
                {q.priority && <Badge color={priorityColor(q.priority)}>{titleCase(String(q.priority))}</Badge>}
              </div>
              <div className="q-meta">
                {q.category && <span className="badge">{titleCase(q.category)}</span>}
                {q.rationale && <span className="muted q-rationale">{q.rationale}</span>}
              </div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
