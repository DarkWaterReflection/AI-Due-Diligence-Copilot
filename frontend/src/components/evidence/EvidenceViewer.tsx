import { useEffect } from 'react';
import { useApp } from '@/store/AppStore';
import { docTypeLabel, formatPercent } from '@/lib/format';
import './evidence.css';

/**
 * Slide-in drawer showing the source snippet behind a citation: document name,
 * type, page, retrieval score, and the exact supporting text. Opened globally
 * from any CitationChip via the app store.
 */
export function EvidenceViewer() {
  const { activeCitation, closeEvidence, documents } = useApp();

  useEffect(() => {
    if (!activeCitation) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeEvidence();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeCitation, closeEvidence]);

  if (!activeCitation) return null;

  const doc = documents.find((d) => d.id === activeCitation.document_id);
  const name = activeCitation.document_name || doc?.filename || activeCitation.document_id;

  return (
    <div className="evidence-overlay" onClick={closeEvidence}>
      <aside
        className="evidence-drawer fade-in"
        role="dialog"
        aria-modal="true"
        aria-label="Source evidence"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="evidence-head">
          <div>
            <span className="evidence-eyebrow muted">Source evidence</span>
            <h3 className="evidence-title">{name}</h3>
          </div>
          <button className="btn btn-ghost btn-sm" onClick={closeEvidence} aria-label="Close">
            ✕
          </button>
        </header>

        <div className="evidence-meta">
          {doc && <span className="badge">{docTypeLabel(doc.doc_type)}</span>}
          {activeCitation.page != null && <span className="badge">Page {activeCitation.page}</span>}
          {activeCitation.score != null && (
            <span className="badge" title="Retrieval relevance">
              Relevance {formatPercent(activeCitation.score, 0)}
            </span>
          )}
        </div>

        <div className="evidence-body scroll-y">
          <span className="evidence-eyebrow muted">Cited passage</span>
          <blockquote className="evidence-snippet">{activeCitation.snippet || 'No snippet provided.'}</blockquote>

          <dl className="evidence-facts">
            <div>
              <dt>Document ID</dt>
              <dd className="mono">{activeCitation.document_id}</dd>
            </div>
            {activeCitation.chunk_id && (
              <div>
                <dt>Chunk</dt>
                <dd className="mono">{activeCitation.chunk_id}</dd>
              </div>
            )}
            {doc?.pages != null && (
              <div>
                <dt>Total pages</dt>
                <dd>{doc.pages}</dd>
              </div>
            )}
          </dl>
        </div>
      </aside>
    </div>
  );
}
