import { useState } from 'react';
import { api, downloadBlob, isApiError } from '@/api/client';
import { Spinner } from '@/components/common/Common';
import type { ExportFormat } from '@/types';

const FORMATS: { format: ExportFormat; label: string; ext: string }[] = [
  { format: 'pdf', label: 'PDF', ext: 'pdf' },
  { format: 'markdown', label: 'Markdown', ext: 'md' },
  { format: 'html', label: 'HTML', ext: 'html' },
];

/** Export the investment report in the chosen format, triggering a download. */
export function ExportButton({ reportId }: { reportId?: string | null }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<ExportFormat | null>(null);
  const [error, setError] = useState<string | null>(null);

  const disabled = !reportId;

  const doExport = async (fmt: ExportFormat, ext: string) => {
    if (!reportId) return;
    setBusy(fmt);
    setError(null);
    try {
      const result = await api.exportReport(reportId, fmt);
      const filename = result.filename || `investment-report-${reportId}.${ext}`;
      if (result.blob) {
        downloadBlob(result.blob, filename);
      } else if (result.downloadUrl) {
        window.open(result.downloadUrl, '_blank', 'noopener');
      } else {
        throw new Error('Export returned no content');
      }
      setOpen(false);
    } catch (err) {
      setError(isApiError(err) ? err.message : 'Export failed');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="export-wrap" style={{ position: 'relative' }}>
      <button
        className="btn btn-primary btn-sm"
        onClick={() => setOpen((v) => !v)}
        disabled={disabled}
        title={disabled ? 'Run analysis to generate an exportable report' : 'Export report'}
      >
        Export report ▾
      </button>
      {open && !disabled && (
        <div className="export-menu card fade-in" role="menu">
          {FORMATS.map((f) => (
            <button
              key={f.format}
              className="export-menu-item"
              role="menuitem"
              onClick={() => void doExport(f.format, f.ext)}
              disabled={busy !== null}
            >
              {busy === f.format ? <Spinner size={13} /> : <span className="export-dot" />}
              {f.label}
            </button>
          ))}
          {error && <div className="export-error">{error}</div>}
        </div>
      )}
    </div>
  );
}
