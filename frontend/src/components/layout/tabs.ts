/** Tab registry — single source of truth for navigation and routing. */

export type TabId =
  | 'upload'
  | 'documents'
  | 'chat'
  | 'financial'
  | 'risk'
  | 'checklist'
  | 'questions'
  | 'report'
  | 'metrics';

export interface TabDef {
  id: TabId;
  label: string;
  group: 'Data room' | 'Analysis' | 'Report';
  icon: string; // inline SVG path data (24x24 viewBox)
}

export const TABS: TabDef[] = [
  { id: 'upload', label: 'Upload', group: 'Data room', icon: 'M12 16V4m0 0 4 4m-4-4-4 4M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3' },
  { id: 'documents', label: 'Documents', group: 'Data room', icon: 'M7 3h7l5 5v13H7zM14 3v5h5M9 13h6M9 17h6' },
  { id: 'chat', label: 'Chat', group: 'Data room', icon: 'M4 5h16v11H9l-4 4V16H4z' },
  { id: 'financial', label: 'Financials', group: 'Analysis', icon: 'M4 20V4M4 20h16M8 16v-5M12 16V8M16 16v-8' },
  { id: 'risk', label: 'Risks', group: 'Analysis', icon: 'M12 3 2 20h20L12 3zM12 10v5M12 17.5v.5' },
  { id: 'checklist', label: 'Checklist', group: 'Analysis', icon: 'M4 6h16M4 12h16M4 18h16M2 6l.5.5M2 12l.5.5M2 18l.5.5' },
  { id: 'questions', label: 'Questions', group: 'Analysis', icon: 'M9 9a3 3 0 1 1 4 2.8c-.8.4-1 .9-1 1.7M12 17v.5M4 4h16v13H9l-4 4z' },
  { id: 'report', label: 'Report', group: 'Report', icon: 'M7 3h10v18H7zM10 7h4M10 11h4M10 15h2' },
  { id: 'metrics', label: 'Metrics', group: 'Report', icon: 'M4 20V10M9 20V4M14 20v-7M19 20V8' },
];

export const TAB_GROUPS: TabDef['group'][] = ['Data room', 'Analysis', 'Report'];
