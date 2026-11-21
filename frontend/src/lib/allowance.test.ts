import { describe, expect, it } from 'vitest';
import { nextIncome, nextIncomeFor, perDay } from './allowance';

const at = (iso: string) => new Date(iso);

describe('days until money arrives (REQ-AFF-05)', () => {
  it('uses this month when the day is still ahead', () => {
    const r = nextIncome(25, at('2026-11-15T06:00:00Z'));
    expect(r.days).toBe(10);
    expect(r.date.toISOString().slice(0, 10)).toBe('2026-11-25');
  });
  it('rolls to next month on or after the day, across the year end', () => {
    expect(nextIncome(1, at('2026-11-15T06:00:00Z')).days).toBe(16);
    expect(nextIncome(15, at('2026-11-15T06:00:00Z')).date.toISOString().slice(0, 10)).toBe('2026-12-15');
    expect(nextIncome(5, at('2026-12-20T06:00:00Z')).date.toISOString().slice(0, 10)).toBe('2027-01-05');
  });
  it('treats a day the month lacks as its last day', () => {
    expect(nextIncome(31, at('2027-02-10T06:00:00Z')).date.toISOString().slice(0, 10)).toBe('2027-02-28');
  });
  it('goes by the date in Pakistan, not UTC', () => {
    expect(nextIncome(16, at('2026-11-15T20:30:00Z')).date.toISOString().slice(0, 10)).toBe('2026-12-16'); // already the 16th in PK
  });
  it('divides what is free into whole rupees and never goes negative', () => {
    expect(perDay(1_585_000, 16)).toBe(990);
    expect(perDay(-5000, 3)).toBe(0);
    expect(perDay(10_000, 0)).toBe(100);
  });
});

describe('money that is not monthly (REQ-AFF-06)', () => {
  it('uses the date given while it is ahead, then payday again', () => {
    const u = { income_day: 5, next_income_on: '2027-02-01' };
    expect(nextIncomeFor(u, at('2026-11-15T06:00:00Z'))!.days).toBe(78);
    expect(nextIncomeFor(u, at('2027-02-01T06:00:00Z'))!.date.toISOString().slice(0, 10)).toBe('2027-02-05');
  });
  it('is nothing when neither is set, and the date alone works', () => {
    expect(nextIncomeFor({ income_day: null }, at('2026-11-15T06:00:00Z'))).toBeNull();
    expect(nextIncomeFor({ income_day: null, next_income_on: '2026-11-20' }, at('2026-11-15T06:00:00Z'))!.days).toBe(5);
  });
});
