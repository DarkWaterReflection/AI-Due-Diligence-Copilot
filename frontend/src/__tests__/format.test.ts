import { describe, expect, it } from 'vitest';
import {
  docTypeLabel,
  evidenceLabel,
  fileExtension,
  formatBytes,
  formatCurrency,
  formatPercent,
  severityRank,
  titleCase,
} from '@/lib/format';

describe('format helpers', () => {
  it('formats byte sizes with units', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(1024)).toBe('1.0 KB');
    expect(formatBytes(5 * 1024 * 1024)).toBe('5.0 MB');
    expect(formatBytes(null)).toBe('—');
  });

  it('abbreviates currency and parses formatted strings', () => {
    expect(formatCurrency(4_200_000)).toBe('$4.2M');
    expect(formatCurrency(5_000_000_000)).toBe('$5.0B');
    expect(formatCurrency('$1,800,000')).toBe('$1.8M');
    expect(formatCurrency(-2_000_000)).toBe('-$2.0M');
    expect(formatCurrency(null)).toBe('—');
  });

  it('treats percentages as ratio or absolute', () => {
    expect(formatPercent(0.72)).toBe('72%');
    expect(formatPercent(72)).toBe('72%');
    expect(formatPercent(null)).toBe('—');
  });

  it('ranks risk severities most-severe first', () => {
    expect(severityRank('critical')).toBeLessThan(severityRank('high'));
    expect(severityRank('high')).toBeLessThan(severityRank('low'));
    expect(severityRank('unknown')).toBe(4);
  });

  it('labels document and evidence types', () => {
    expect(docTypeLabel('pitch_deck')).toBe('Pitch Deck');
    expect(docTypeLabel(null)).toBe('Unknown');
    expect(evidenceLabel('verified_fact')).toBe('Verified fact');
  });

  it('derives extensions and title case', () => {
    expect(fileExtension('deck.pdf')).toBe('PDF');
    expect(fileExtension('noext')).toBe('FILE');
    expect(titleCase('customer_interview')).toBe('Customer Interview');
  });
});
