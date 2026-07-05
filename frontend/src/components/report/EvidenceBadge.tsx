import { Badge } from '@/components/common/Common';
import { evidenceLabel, evidenceVar } from '@/lib/format';
import type { EvidenceLevel } from '@/types';

const ICON: Record<string, string> = {
  verified_fact: '✓',
  inference: '≈',
  assumption: '?',
};

/** Labels a claim as verified fact / inference / assumption. */
export function EvidenceBadge({ level }: { level?: EvidenceLevel | string | null }) {
  const key = String(level ?? '');
  return (
    <Badge color={evidenceVar(level)}>
      <span aria-hidden="true">{ICON[key] ?? '•'}</span>
      {evidenceLabel(level)}
    </Badge>
  );
}
