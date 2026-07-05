import type { ReactNode } from 'react';
import { useApp } from '@/store/AppStore';
import { EmptyState, ErrorState, LoadingBlock, Spinner } from '@/components/common/Common';

/**
 * Wraps any analysis-dependent view. Handles the four states uniformly:
 * no documents, not-yet-run, in-flight, and error — otherwise renders children
 * with the resolved analysis result.
 */
export function AnalysisGate({
  children,
  requires = 'any',
}: {
  children: ReactNode;
  /** Optional stricter gate: require a specific slice to be present. */
  requires?: 'any';
}) {
  const { analysis, analysisLoading, analysisError, runAnalysis, documents } = useApp();
  void requires;

  if (documents.length === 0) {
    return (
      <EmptyState
        title="No documents to analyze"
        hint="Upload your data room first. Then run the analysis to generate risks, financials, and the investment recommendation."
        icon="📊"
      />
    );
  }

  if (analysisLoading && !analysis) {
    return <LoadingBlock label="Running due diligence analysis across your data room…" />;
  }

  if (analysisError && !analysis) {
    return <ErrorState message={analysisError.message} onRetry={() => void runAnalysis()} />;
  }

  if (!analysis) {
    return (
      <EmptyState
        title="Ready to analyze"
        hint={`${documents.length} document${documents.length > 1 ? 's' : ''} uploaded. Run the analysis to extract financials, assess risks, and produce an evidence-based recommendation.`}
        icon="🔍"
        action={
          <button className="btn btn-primary" onClick={() => void runAnalysis()}>
            Run analysis
          </button>
        }
      />
    );
  }

  return <>{children}</>;
}

/** Small inline control to re-run the analysis, shown in section headers. */
export function ReanalyzeButton() {
  const { runAnalysis, analysisLoading } = useApp();
  return (
    <button className="btn btn-sm" onClick={() => void runAnalysis()} disabled={analysisLoading}>
      {analysisLoading ? <Spinner size={13} /> : null}
      {analysisLoading ? 'Analyzing…' : 'Re-run'}
    </button>
  );
}
