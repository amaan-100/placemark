import { describe, expect, it } from 'vitest';
import { daysUntil, deadlineState, isDueSoon, parseDeadline } from './deadlines';

// 10 Dec 2026, local time.
const NOW = new Date(2026, 11, 10, 9, 30);

describe('parseDeadline', () => {
  it('returns null for missing or unparseable values', () => {
    expect(parseDeadline(null)).toBeNull();
    expect(parseDeadline(undefined)).toBeNull();
    expect(parseDeadline('   ')).toBeNull();
    expect(parseDeadline('not a date')).toBeNull();
  });

  it('treats a date-only string as local noon', () => {
    const date = parseDeadline('2026-12-15');
    expect(date).not.toBeNull();
    expect(date!.getFullYear()).toBe(2026);
    expect(date!.getMonth()).toBe(11);
    expect(date!.getDate()).toBe(15);
    expect(date!.getHours()).toBe(12);
  });
});

describe('daysUntil', () => {
  it('counts whole calendar days', () => {
    expect(daysUntil('2026-12-10', NOW)).toBe(0);
    expect(daysUntil('2026-12-15', NOW)).toBe(5);
    expect(daysUntil('2026-12-09', NOW)).toBe(-1);
    expect(daysUntil(null, NOW)).toBeNull();
  });
});

describe('deadlineState', () => {
  it('describes no deadline', () => {
    expect(deadlineState(null, NOW)).toMatchObject({
      kind: 'none',
      days: null,
      label: 'No deadline noted',
    });
  });

  it('describes today, soon and overdue deadlines', () => {
    expect(deadlineState('2026-12-10', NOW)).toMatchObject({
      kind: 'today',
      days: 0,
      label: 'Due today',
    });
    expect(deadlineState('2026-12-11', NOW)).toMatchObject({
      kind: 'soon',
      days: 1,
      label: 'Due in 1 day',
    });
    expect(deadlineState('2026-12-17', NOW)).toMatchObject({ kind: 'soon', days: 7 });
    expect(deadlineState('2026-12-09', NOW)).toMatchObject({
      kind: 'overdue',
      days: -1,
      label: 'Overdue by 1 day',
    });
    expect(deadlineState('2026-12-01', NOW)).toMatchObject({
      kind: 'overdue',
      days: -9,
      label: 'Overdue by 9 days',
    });
  });

  it('formats later deadlines as a date', () => {
    const state = deadlineState('2027-01-20', NOW);
    expect(state.kind).toBe('later');
    expect(state.days).toBe(41);
    expect(state.label).toMatch(/^Apply by /);
  });
});

describe('isDueSoon', () => {
  it('is true only for today and the next seven days', () => {
    expect(isDueSoon('2026-12-10', 7, NOW)).toBe(true);
    expect(isDueSoon('2026-12-17', 7, NOW)).toBe(true);
    expect(isDueSoon('2026-12-18', 7, NOW)).toBe(false);
    expect(isDueSoon('2026-12-09', 7, NOW)).toBe(false);
    expect(isDueSoon(null, 7, NOW)).toBe(false);
  });
});
