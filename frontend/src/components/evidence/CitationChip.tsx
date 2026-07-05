import type { Citation } from '@/types';
import { useApp } from '@/store/AppStore';
import './evidence.css';

/** A clickable citation reference that opens the shared evidence drawer. */
export function CitationChip({ citation, index }: { citation: Citation; index?: number }) {
  const { openEvidence } = useApp();
  const label = citation.document_name || citation.document_id;
  return (
    <button
      type="button"
      className="citation-chip"
      onClick={() => openEvidence(citation)}
      title={`${label}${citation.page != null ? ` · p.${citation.page}` : ''}`}
    >
      <svg width="11" height="11" viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M6 2h9l5 5v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinejoin="round"
        />
      </svg>
      <span className="citation-chip-label">
        {index != null && <span className="citation-chip-idx">{index}</span>}
        {label}
        {citation.page != null && <span className="citation-chip-page">p.{citation.page}</span>}
      </span>
    </button>
  );
}

export function CitationList({ citations }: { citations?: Citation[] }) {
  if (!citations || citations.length === 0) return null;
  return (
    <div className="citation-list">
      {citations.map((c, i) => (
        <CitationChip key={`${c.document_id}-${c.chunk_id ?? i}`} citation={c} index={i + 1} />
      ))}
    </div>
  );
}
