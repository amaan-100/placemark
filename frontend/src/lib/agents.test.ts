import { describe, expect, it } from 'vitest';
import type { Trace } from '../api/types';
import { AGENT_META, toAgentId, traceLabel } from './agents';
import { STEPS } from './steps';

function trace(action: string): Trace {
  return {
    id: 1,
    agent: 'document',
    action,
    status: 'ok',
    latency_ms: 12,
    output: {},
    created_at: '2026-12-10T10:00:00Z',
  };
}

describe('agents', () => {
  it('maps known agents and falls back to system', () => {
    expect(toAgentId('document')).toBe('document');
    expect(toAgentId('unknown-agent')).toBe('system');
    expect(AGENT_META.system.name).toBe('Session');
  });

  it('labels trace actions, known and unknown', () => {
    expect(traceLabel(trace('export_drafts'))).toBe('Drafts exported');
    expect(traceLabel(trace('export_ics'))).toBe('Calendar file generated');
    expect(traceLabel(trace('new_action'))).toBe('new action');
  });
});

describe('steps', () => {
  it('defines the four steps in order with a known agent each', () => {
    expect(STEPS.map((step) => step.n)).toEqual([1, 2, 3, 4]);
    expect(STEPS.map((step) => step.name)).toEqual([
      'Profile',
      'Matches',
      'Approve',
      'Practice',
    ]);
    for (const step of STEPS) {
      expect(AGENT_META[step.agent]).toBeDefined();
    }
  });
});
