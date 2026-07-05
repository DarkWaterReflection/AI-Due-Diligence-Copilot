/**
 * Application shell: left navigation rail, contextual top bar, and the active
 * feature view. All feature components read shared state from <AppProvider>,
 * so navigating between tabs never refetches — a document uploaded on one tab
 * is instantly reflected in the badges and analysis of every other tab.
 *
 * Analysis-dependent views (financials, risk, checklist, questions, report) are
 * wrapped in <AnalysisGate>, which uniformly handles the no-documents /
 * not-run / in-flight / error states before rendering their content.
 */

import { useState } from 'react';
import './App.css';

import { AppProvider, useApp } from '@/store/AppStore';
import { useTheme } from '@/hooks/useTheme';
import { Sidebar } from '@/components/layout/Sidebar';
import { TABS, type TabId } from '@/components/layout/tabs';
import { AnalysisGate, ReanalyzeButton } from '@/components/analysis/AnalysisGate';
import { EvidenceViewer } from '@/components/evidence/EvidenceViewer';

import { UploadZone } from '@/components/upload/UploadZone';
import { DocumentExplorer } from '@/components/documents/DocumentExplorer';
import { ChatInterface } from '@/components/chat/ChatInterface';
import { FinancialDashboard } from '@/components/financial/FinancialDashboard';
import { RiskDashboard } from '@/components/risk/RiskDashboard';
import { DueDiligenceChecklist } from '@/components/diligence/DueDiligenceChecklist';
import { QuestionsList } from '@/components/diligence/QuestionsList';
import { ReportPreview } from '@/components/report/ReportPreview';
import { MetricsPanel } from '@/components/metrics/MetricsPanel';

// Tabs whose content only makes sense once an analysis has been produced.
const ANALYSIS_TABS: ReadonlySet<TabId> = new Set<TabId>([
  'financial',
  'risk',
  'checklist',
  'questions',
  'report',
]);

function TabView({ tab }: { tab: TabId }) {
  switch (tab) {
    case 'upload':
      return <UploadZone />;
    case 'documents':
      return <DocumentExplorer />;
    case 'chat':
      return <ChatInterface />;
    case 'financial':
      return <FinancialDashboard />;
    case 'risk':
      return <RiskDashboard />;
    case 'checklist':
      return <DueDiligenceChecklist />;
    case 'questions':
      return <QuestionsList />;
    case 'report':
      return <ReportPreview />;
    case 'metrics':
      return <MetricsPanel />;
    default:
      return null;
  }
}

const HEALTH_LABEL: Record<string, string> = {
  ok: 'Backend online',
  down: 'Backend unreachable',
  unknown: 'Checking backend…',
};

function TopBar({ tab }: { tab: TabId }) {
  const { health } = useApp();
  const { theme, toggle } = useTheme();
  const def = TABS.find((t) => t.id === tab);

  return (
    <header className="topbar">
      <div className="topbar-heading">
        <h1 className="topbar-title">{def?.label ?? 'Due Diligence'}</h1>
        <span className="topbar-group faint">{def?.group}</span>
      </div>

      <div className="topbar-actions">
        {ANALYSIS_TABS.has(tab) && <ReanalyzeButton />}
        <span className={`health-dot health-${health}`} title={HEALTH_LABEL[health]}>
          <span className="health-blip" aria-hidden="true" />
          <span className="health-text faint">{HEALTH_LABEL[health]}</span>
        </span>
        <button
          className="btn btn-ghost btn-sm theme-toggle"
          onClick={toggle}
          aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
          title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
        >
          {theme === 'dark' ? '☀' : '☾'}
        </button>
      </div>
    </header>
  );
}

function Shell() {
  const [active, setActive] = useState<TabId>('upload');
  const gated = ANALYSIS_TABS.has(active);

  return (
    <div className="app-layout">
      <Sidebar active={active} onSelect={setActive} />

      <div className="workspace">
        <TopBar tab={active} />
        <main className="view scroll-y" key={active}>
          <div className="view-inner fade-in">
            {gated ? (
              <AnalysisGate>
                <TabView tab={active} />
              </AnalysisGate>
            ) : (
              <TabView tab={active} />
            )}
          </div>
        </main>
      </div>

      {/* Global evidence drawer — opened from any citation chip in any view. */}
      <EvidenceViewer />
    </div>
  );
}

export default function App() {
  return (
    <AppProvider>
      <Shell />
    </AppProvider>
  );
}
