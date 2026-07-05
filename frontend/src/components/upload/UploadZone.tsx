import { useCallback, useRef, useState } from 'react';
import { api, isApiError } from '@/api/client';
import { useApp } from '@/store/AppStore';
import { formatBytes, fileExtension } from '@/lib/format';
import { Spinner } from '@/components/common/Common';
import './upload.css';

const ACCEPT =
  '.pdf,.pptx,.ppt,.doc,.docx,.xls,.xlsx,.csv,.md,.txt,.png,.jpg,.jpeg,.tiff';

type QueueStatus = 'ready' | 'uploading' | 'done' | 'error';

interface QueueItem {
  id: string;
  file: File;
  status: QueueStatus;
  error?: string;
}

let seq = 0;
const nextId = () => `q-${Date.now()}-${seq++}`;

/** Drag-and-drop multi-document uploader with per-file progress and type badges. */
export function UploadZone() {
  const { applyUpload, sessionId } = useApp();
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const enqueue = useCallback((files: FileList | File[]) => {
    const items = Array.from(files).map((file) => ({ id: nextId(), file, status: 'ready' as QueueStatus }));
    if (items.length) setQueue((prev) => [...prev, ...items]);
  }, []);

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      if (e.dataTransfer.files?.length) enqueue(e.dataTransfer.files);
    },
    [enqueue],
  );

  const removeItem = useCallback((id: string) => {
    setQueue((prev) => prev.filter((q) => q.id !== id));
  }, []);

  const uploadAll = useCallback(async () => {
    const pending = queue.filter((q) => q.status === 'ready' || q.status === 'error');
    if (!pending.length) return;
    setBusy(true);
    setQueue((prev) =>
      prev.map((q) => (q.status === 'ready' || q.status === 'error' ? { ...q, status: 'uploading', error: undefined } : q)),
    );
    try {
      const res = await api.upload(pending.map((q) => q.file), sessionId);
      applyUpload(res);
      setQueue((prev) => prev.map((q) => (pending.some((p) => p.id === q.id) ? { ...q, status: 'done' } : q)));
    } catch (err) {
      const message = isApiError(err) ? err.message : 'Upload failed';
      setQueue((prev) =>
        prev.map((q) => (pending.some((p) => p.id === q.id) ? { ...q, status: 'error', error: message } : q)),
      );
    } finally {
      setBusy(false);
    }
  }, [queue, applyUpload, sessionId]);

  const clearDone = useCallback(() => setQueue((prev) => prev.filter((q) => q.status !== 'done')), []);

  const pendingCount = queue.filter((q) => q.status === 'ready' || q.status === 'error').length;

  return (
    <div className="upload-zone-wrap">
      <div
        className={`dropzone ${dragging ? 'dragging' : ''}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && inputRef.current?.click()}
        aria-label="Upload documents"
      >
        <div className="dropzone-icon" aria-hidden="true">
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
            <path d="M12 16V4m0 0 4 4m-4-4-4 4" strokeLinecap="round" strokeLinejoin="round" />
            <path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" strokeLinecap="round" />
          </svg>
        </div>
        <p className="dropzone-title">Drop your data room here</p>
        <p className="muted">
          or <span className="link-like">browse files</span> — PDF, PPTX, DOCX, XLSX, CSV, images
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          className="sr-only"
          onChange={(e) => {
            if (e.target.files?.length) enqueue(e.target.files);
            e.target.value = '';
          }}
        />
      </div>

      {queue.length > 0 && (
        <div className="upload-queue card">
          <header className="upload-queue-head">
            <span className="muted">{queue.length} file{queue.length > 1 ? 's' : ''} in queue</span>
            <div className="upload-queue-actions">
              {queue.some((q) => q.status === 'done') && (
                <button className="btn btn-sm btn-ghost" onClick={clearDone} disabled={busy}>
                  Clear completed
                </button>
              )}
              <button className="btn btn-sm btn-primary" onClick={uploadAll} disabled={busy || pendingCount === 0}>
                {busy ? <Spinner size={13} /> : null}
                {busy ? 'Uploading…' : `Upload ${pendingCount || ''}`.trim()}
              </button>
            </div>
          </header>
          <ul className="upload-list">
            {queue.map((q) => (
              <li key={q.id} className={`upload-item status-${q.status}`}>
                <span className="file-badge">{fileExtension(q.file.name)}</span>
                <div className="upload-item-main">
                  <span className="upload-item-name" title={q.file.name}>{q.file.name}</span>
                  <span className="upload-item-meta faint">
                    {formatBytes(q.file.size)}
                    {q.error ? ` · ${q.error}` : ''}
                  </span>
                </div>
                <UploadStatusIcon status={q.status} />
                {q.status !== 'uploading' && (
                  <button
                    className="btn btn-ghost btn-sm upload-item-remove"
                    onClick={() => removeItem(q.id)}
                    aria-label={`Remove ${q.file.name}`}
                  >
                    ✕
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function UploadStatusIcon({ status }: { status: QueueStatus }) {
  if (status === 'uploading') return <Spinner size={14} />;
  if (status === 'done') return <span className="status-dot done" title="Uploaded">✓</span>;
  if (status === 'error') return <span className="status-dot error" title="Failed">!</span>;
  return <span className="status-dot ready" title="Ready" />;
}
