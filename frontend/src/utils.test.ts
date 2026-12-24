import { describe, expect, it } from 'vitest';
import { formatLatency, sourceLabel, statusLabel, summarizeTrace } from './utils';

describe('formatLatency', () => {
  it('rounds sensibly', () => {
    expect(formatLatency(40)).toBe('0.1s');
    expect(formatLatency(840)).toBe('0.8s');
    expect(formatLatency(12_340)).toBe('12s');
    expect(formatLatency(-1)).toBe('—');
    expect(formatLatency(Number.NaN)).toBe('—');
  });
});

describe('statusLabel', () => {
  it('names the known statuses and falls back for the rest', () => {
    expect(statusLabel('PENDING_APPROVAL')).toBe('Pending approval');
    expect(statusLabel('APPROVED')).toBe('Approved');
    expect(statusLabel('APPLIED')).toBe('Applied');
    expect(statusLabel('SOMETHING_ELSE')).toBe('something else');
  });
});

describe('sourceLabel', () => {
  it('names the job sources', () => {
    expect(sourceLabel('live_api')).toBe('Live jobs API');
    expect(sourceLabel('mock_fallback')).toBe('Mock fallback');
    expect(sourceLabel('other_source')).toBe('other source');
  });
});

describe('summarizeTrace', () => {
  it('summarises search traces', () => {
    expect(
      summarizeTrace(
        { count: 5, query: 'python developer', source: 'live_api', cached: true },
        'search',
      ),
    ).toBe('Found 5 jobs for “python developer” — live api (cached)');
  });

  it('summarises draft, analyze and evaluate traces', () => {
    expect(summarizeTrace({ skills: ['python', 'sql'] }, 'draft')).toBe(
      'Drafted application — matched skills: python, sql',
    );
    expect(summarizeTrace({ skills: ['python', 'sql', 'git'] }, 'analyze')).toBe(
      'Analyzed resume — 3 skills detected',
    );
    expect(summarizeTrace({ score: 82 }, 'evaluate')).toBe(
      'Scored interview answer — 82/100',
    );
  });

  it('summarises interview questions and calendar exports', () => {
    expect(summarizeTrace({ goal: 'backend intern' }, 'question')).toBe(
      'Generated interview question - backend intern',
    );
    expect(summarizeTrace({ goal: '' }, 'start')).toBe('Generated interview question');
    expect(summarizeTrace({ deadline: '2026-12-01' }, 'export_ics')).toBe(
      'Exported deadline 2026-12-01 with 3-day and 1-day alarms',
    );
    expect(summarizeTrace({}, 'export_ics')).toBe('Exported deadline');
  });

  it('falls back to the AI / template flag or the raw output', () => {
    expect(summarizeTrace({ llm: { used: true } }, 'some_action')).toBe(
      'some_action (AI-assisted)',
    );
    expect(summarizeTrace({ llm: { used: false } }, 'whatever')).toBe(
      'whatever (template fallback)',
    );
    expect(summarizeTrace({ count: 3, page: 2 }, 'unknown_action')).toBe(
      'count: 3 · page: 2',
    );
  });
});
