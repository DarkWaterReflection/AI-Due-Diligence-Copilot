import { useMemo, useState } from 'react';
import { useApp } from '@/store/AppStore';
import { AnalysisGate, ReanalyzeButton } from '@/components/analysis/AnalysisGate';
import { Badge, EmptyState } from '@/components/common/Common';
import { titleCase } from '@/lib/format';
import type { MissingInfoItem } from '@/types';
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

/** Diligence request list built from the analysis' missing-information detection. */
export function DueDiligenceChecklist() {
  return (
    <AnalysisGate>
      <ChecklistInner />
    </AnalysisGate>
  );
}

function ChecklistInner() {
  const { analysis } = useApp();
  const items = analysis?.missing_info ?? [];
  const [checked, setChecked] = useState<Record<string, boolean>>({});

  const grouped = useMemo(() => {
    const map = new Map<string, MissingInfoItem[]>();
    const sorted = [...items].sort(
      (a, b) => (PRIORITY_ORDER[String(a.priority).toLowerCase()] ?? 9) - (PRIORITY_ORDER[String(b.priority).toLowerCase()] ?? 9),
    );
    for (const it of sorted) {
      const key = it.category || 'General';
      map.set(key, [...(map.get(key) ?? []), it]);
    }
    return Array.from(map.entries());
  }, [items]);

  if (items.length === 0) {
    return <EmptyState title="No gaps detected" hint="The data room appears complete — no missing information was flagged." icon="✓" />;
  }

  const doneCount = Object.values(checked).filter(Boolean).length;

  return (
    <div className="dd-checklist">
      <div className="dd-head">
        <div>
          <h3>Diligence request list</h3>
          <span className="muted">{doneCount} of {items.length} addressed</span>
        </div>
        <ReanalyzeButton />
      </div>

      <div className="dd-progress">
        <div className="dd-progress-fill" style={{ width: `${items.length ? (doneCount / items.length) * 100 : 0}%` }} />
      </div>

      {grouped.map(([category, list]) => (
        <div key={category} className="dd-group">
          <h4 className="dd-group-title">{titleCase(category)}</h4>
          <ul className="dd-items">
            {list.map((it, i) => {
              const key = it.id ?? `${category}-${i}`;
              const isChecked = Boolean(checked[key]);
              return (
                <li key={key} className={`dd-item ${isChecked ? 'checked' : ''}`}>
                  <label className="dd-item-check">
                    <input
                      type="checkbox"
                      checked={isChecked}
                      onChange={(e) => setChecked((prev) => ({ ...prev, [key]: e.target.checked }))}
                    />
                    <span className="dd-checkbox" aria-hidden="true" />
                  </label>
                  <div className="dd-item-main">
                    <div className="dd-item-row">
                      <span className="dd-item-text">{it.item}</span>
                      {it.priority && (
                        <Badge color={priorityColor(it.priority)}>{titleCase(String(it.priority))}</Badge>
                      )}
                    </div>
                    {it.rationale && <span className="dd-item-rationale muted">{it.rationale}</span>}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}
