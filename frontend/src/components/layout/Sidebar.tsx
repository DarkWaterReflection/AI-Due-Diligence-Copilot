import { useApp } from '@/store/AppStore';
import { TABS, TAB_GROUPS, type TabId } from './tabs';

function TabIcon({ path }: { path: string }) {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={path} />
    </svg>
  );
}

/** Left navigation rail grouped by workflow stage, with contextual badges. */
export function Sidebar({ active, onSelect }: { active: TabId; onSelect: (id: TabId) => void }) {
  const { documents, analysis } = useApp();

  const badge = (id: TabId): number | null => {
    switch (id) {
      case 'documents':
        return documents.length || null;
      case 'risk':
        return analysis?.risks?.length ?? null;
      case 'checklist':
        return analysis?.missing_info?.length ?? null;
      case 'questions':
        return analysis?.questions?.length ?? null;
      default:
        return null;
    }
  };

  return (
    <nav className="sidebar" aria-label="Primary">
      <div className="sidebar-brand">
        <span className="sidebar-logo" aria-hidden="true">DD</span>
        <div className="sidebar-brand-text">
          <span className="sidebar-brand-name">DD Copilot</span>
          <span className="sidebar-brand-sub faint">Investment analysis</span>
        </div>
      </div>

      <div className="sidebar-groups scroll-y">
        {TAB_GROUPS.map((group) => (
          <div key={group} className="sidebar-group">
            <span className="sidebar-group-label">{group}</span>
            {TABS.filter((t) => t.group === group).map((tab) => {
              const count = badge(tab.id);
              return (
                <button
                  key={tab.id}
                  className={`sidebar-item ${active === tab.id ? 'active' : ''}`}
                  onClick={() => onSelect(tab.id)}
                  aria-current={active === tab.id ? 'page' : undefined}
                >
                  <TabIcon path={tab.icon} />
                  <span className="sidebar-item-label">{tab.label}</span>
                  {count != null && <span className="sidebar-item-badge">{count}</span>}
                </button>
              );
            })}
          </div>
        ))}
      </div>
    </nav>
  );
}
