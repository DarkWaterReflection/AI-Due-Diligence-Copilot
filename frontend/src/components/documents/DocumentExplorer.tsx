import { useMemo, useState } from 'react';
import { useApp } from '@/store/AppStore';
import { docTypeLabel, formatBytes, formatDate, titleCase, fileExtension } from '@/lib/format';
import { Badge, EmptyState } from '@/components/common/Common';
import type { DocumentMeta } from '@/types';
import './documents.css';

const STATUS_COLOR: Record<string, string> = {
  processed: 'var(--success)',
  processing: 'var(--info)',
  queued: 'var(--warning)',
  uploaded: 'var(--text-muted)',
  failed: 'var(--danger)',
};

function statusColor(status?: string): string {
  return STATUS_COLOR[String(status ?? '').toLowerCase()] ?? 'var(--text-muted)';
}

/** Data-room document list with metadata and a detail panel. */
export function DocumentExplorer() {
  const { documents } = useApp();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [filter, setFilter] = useState('');

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return documents;
    return documents.filter(
      (d) =>
        d.filename.toLowerCase().includes(q) ||
        docTypeLabel(d.doc_type).toLowerCase().includes(q),
    );
  }, [documents, filter]);

  const selected = documents.find((d) => d.id === selectedId) ?? null;

  if (documents.length === 0) {
    return (
      <EmptyState
        title="No documents yet"
        hint="Upload your data room on the Upload tab. Documents and their extracted metadata will appear here."
        icon="📁"
      />
    );
  }

  return (
    <div className="doc-explorer">
      <div className="doc-list-col">
        <input
          className="doc-filter"
          placeholder="Filter documents…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          aria-label="Filter documents"
        />
        <div className="doc-count muted">{filtered.length} of {documents.length} documents</div>
        <ul className="doc-list scroll-y">
          {filtered.map((d) => (
            <li key={d.id}>
              <button
                className={`doc-row ${selectedId === d.id ? 'active' : ''}`}
                onClick={() => setSelectedId(d.id)}
              >
                <span className="file-badge">{fileExtension(d.filename)}</span>
                <span className="doc-row-main">
                  <span className="doc-row-name" title={d.filename}>{d.filename}</span>
                  <span className="doc-row-sub faint">
                    {docTypeLabel(d.doc_type)}
                    {d.pages != null ? ` · ${d.pages}p` : ''}
                  </span>
                </span>
                <span className="doc-status-dot" style={{ background: statusColor(String(d.status)) }} title={String(d.status)} />
              </button>
            </li>
          ))}
        </ul>
      </div>

      <div className="doc-detail-col">
        {selected ? <DocumentDetail doc={selected} /> : (
          <div className="doc-detail-empty muted">Select a document to view its metadata.</div>
        )}
      </div>
    </div>
  );
}

function DocumentDetail({ doc }: { doc: DocumentMeta }) {
  const rows: [string, React.ReactNode][] = [
    ['Type', <Badge key="t">{docTypeLabel(doc.doc_type)}</Badge>],
    ['Status', <Badge key="s" color={statusColor(String(doc.status))}>{titleCase(String(doc.status))}</Badge>],
    ['Pages', doc.pages ?? doc.page_count ?? '—'],
    ['Words', doc.word_count != null ? doc.word_count.toLocaleString() : '—'],
    ['Size', formatBytes(doc.size_bytes)],
    ['Language', doc.language ? String(doc.language).toUpperCase() : '—'],
    ['Uploaded', formatDate(doc.uploaded_at)],
    ['Processed', formatDate(doc.processed_at)],
  ];

  return (
    <div className="doc-detail fade-in">
      <header className="doc-detail-head">
        <span className="file-badge lg">{fileExtension(doc.filename)}</span>
        <div>
          <h3 className="doc-detail-name">{doc.filename}</h3>
          <span className="mono faint" style={{ fontSize: 11 }}>{doc.id}</span>
        </div>
      </header>

      {doc.error && <div className="doc-error">{doc.error}</div>}

      <dl className="doc-facts">
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt className="muted">{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>

      {doc.entities && doc.entities.length > 0 && (
        <div className="doc-entities">
          <span className="muted" style={{ fontSize: 12, fontWeight: 600 }}>Extracted entities</span>
          <div className="doc-entity-chips">
            {doc.entities.slice(0, 40).map((e, i) => (
              <span key={i} className="badge">{e}</span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
