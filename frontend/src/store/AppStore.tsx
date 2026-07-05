/**
 * Central application store. Holds cross-tab state (session, documents,
 * analysis, metrics, backend health) and the async actions that mutate it.
 * Feature components read from `useApp()` rather than fetching independently,
 * so a document uploaded on one tab is instantly visible on every other tab.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { api, isApiError, type UploadResult } from '@/api/client';
import type { AnalysisResult, ApiError, Citation, DocumentMeta, Metrics } from '@/types';

type Health = 'unknown' | 'ok' | 'down';

interface AppState {
  sessionId: string | null;
  documents: DocumentMeta[];
  analysis: AnalysisResult | null;
  analysisError: ApiError | null;
  analysisLoading: boolean;
  metrics: Metrics | null;
  health: Health;

  // Evidence viewer (shared drawer, opened from any citation chip)
  activeCitation: Citation | null;

  applyUpload: (result: UploadResult) => void;
  removeDocument: (id: string) => void;
  runAnalysis: () => Promise<void>;
  refreshMetrics: () => Promise<void>;
  openEvidence: (c: Citation) => void;
  closeEvidence: () => void;
}

const AppContext = createContext<AppState | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [documents, setDocuments] = useState<DocumentMeta[]>([]);
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [analysisError, setAnalysisError] = useState<ApiError | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [health, setHealth] = useState<Health>('unknown');
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const analysisInFlight = useRef(false);
  const sessionRef = useRef<string | null>(null);

  const applyUpload = useCallback((result: UploadResult) => {
    if (result.sessionId) {
      sessionRef.current = result.sessionId;
      setSessionId(result.sessionId);
    }
    setDocuments((prev) => {
      const byId = new Map(prev.map((d) => [d.id, d]));
      for (const d of result.documents) byId.set(d.id, { ...byId.get(d.id), ...d });
      return Array.from(byId.values());
    });
  }, []);

  const removeDocument = useCallback((id: string) => {
    setDocuments((prev) => prev.filter((d) => d.id !== id));
  }, []);

  const refreshMetrics = useCallback(async () => {
    try {
      const m = await api.metrics();
      setMetrics(m);
      setHealth('ok');
    } catch (err) {
      // Metrics are best-effort; a network failure only downgrades health.
      if (isApiError(err) && err.status === 0) setHealth('down');
    }
  }, []);

  const runAnalysis = useCallback(async () => {
    if (analysisInFlight.current) return;
    const sid = sessionRef.current;
    if (!sid) {
      setAnalysisError({ status: 400, message: 'Upload documents before running analysis.' });
      return;
    }
    analysisInFlight.current = true;
    setAnalysisLoading(true);
    setAnalysisError(null);
    try {
      const result = await api.analyze({ sessionId: sid });
      setAnalysis(result);
      void refreshMetrics();
    } catch (err) {
      setAnalysisError(isApiError(err) ? err : { status: 0, message: 'Analysis failed' });
    } finally {
      setAnalysisLoading(false);
      analysisInFlight.current = false;
    }
  }, [refreshMetrics]);

  const openEvidence = useCallback((c: Citation) => setActiveCitation(c), []);
  const closeEvidence = useCallback(() => setActiveCitation(null), []);

  // Initial + periodic health/metrics poll.
  useEffect(() => {
    let cancelled = false;
    const probe = async () => {
      try {
        await api.health();
        if (!cancelled) setHealth('ok');
        void refreshMetrics();
      } catch {
        if (!cancelled) setHealth('down');
      }
    };
    void probe();
    const id = window.setInterval(probe, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [refreshMetrics]);

  const value = useMemo<AppState>(
    () => ({
      sessionId,
      documents,
      analysis,
      analysisError,
      analysisLoading,
      metrics,
      health,
      activeCitation,
      applyUpload,
      removeDocument,
      runAnalysis,
      refreshMetrics,
      openEvidence,
      closeEvidence,
    }),
    [
      sessionId,
      documents,
      analysis,
      analysisError,
      analysisLoading,
      metrics,
      health,
      activeCitation,
      applyUpload,
      removeDocument,
      runAnalysis,
      refreshMetrics,
      openEvidence,
      closeEvidence,
    ],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppState {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used within <AppProvider>');
  return ctx;
}
