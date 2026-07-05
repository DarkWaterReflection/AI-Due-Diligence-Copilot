/** Small presentational primitives shared across features. */

import type { ReactNode } from 'react';
import './common.css';

export function Spinner({ size = 16, label }: { size?: number; label?: string }) {
  return (
    <span className="spinner-wrap" role="status" aria-live="polite">
      <svg className="spin" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeOpacity="0.2" strokeWidth="3" />
        <path d="M21 12a9 9 0 0 0-9-9" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      </svg>
      {label && <span className="muted">{label}</span>}
    </span>
  );
}

export function LoadingBlock({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="state-block">
      <Spinner size={22} />
      <p className="muted">{label}</p>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  hint,
  action,
}: {
  icon?: ReactNode;
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="state-block fade-in">
      {icon && <div className="state-icon" aria-hidden="true">{icon}</div>}
      <h3>{title}</h3>
      {hint && <p className="muted" style={{ maxWidth: 380 }}>{hint}</p>}
      {action}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="state-block fade-in" role="alert">
      <div className="state-icon error" aria-hidden="true">!</div>
      <h3>Something went wrong</h3>
      <p className="muted" style={{ maxWidth: 420 }}>{message}</p>
      {onRetry && (
        <button className="btn btn-sm" onClick={onRetry}>Retry</button>
      )}
    </div>
  );
}

export function Card({
  title,
  subtitle,
  actions,
  children,
  className = '',
  padded = true,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  padded?: boolean;
}) {
  return (
    <section className={`card ui-card ${className}`}>
      {(title || actions) && (
        <header className="ui-card-head">
          <div>
            {title && <h3 className="ui-card-title">{title}</h3>}
            {subtitle && <p className="ui-card-sub muted">{subtitle}</p>}
          </div>
          {actions && <div className="ui-card-actions">{actions}</div>}
        </header>
      )}
      <div className={padded ? 'ui-card-body' : ''}>{children}</div>
    </section>
  );
}

export function Badge({
  children,
  color,
  soft = true,
}: {
  children: ReactNode;
  color?: string;
  soft?: boolean;
}) {
  const style = color
    ? soft
      ? { color, background: `color-mix(in srgb, ${color} 16%, transparent)`, borderColor: `color-mix(in srgb, ${color} 32%, transparent)` }
      : { color: 'var(--accent-text)', background: color, borderColor: color }
    : undefined;
  return (
    <span className="badge" style={style}>
      {children}
    </span>
  );
}

export function StatTile({
  label,
  value,
  sub,
  accent,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  accent?: string;
}) {
  return (
    <div className="stat-tile card">
      <span className="stat-label muted">{label}</span>
      <span className="stat-value" style={accent ? { color: accent } : undefined}>{value}</span>
      {sub && <span className="stat-sub faint">{sub}</span>}
    </div>
  );
}

export function ConfidenceMeter({ score }: { score?: number | null }) {
  if (score == null) return <span className="muted">—</span>;
  const pct = Math.max(0, Math.min(100, score <= 1 ? score * 100 : score));
  const color = pct >= 70 ? 'var(--success)' : pct >= 45 ? 'var(--warning)' : 'var(--danger)';
  return (
    <div className="confidence" title={`Confidence ${pct.toFixed(0)}%`}>
      <div className="confidence-track">
        <div className="confidence-fill" style={{ width: `${pct}%`, background: color }} />
      </div>
      <span className="confidence-val" style={{ color }}>{pct.toFixed(0)}%</span>
    </div>
  );
}
