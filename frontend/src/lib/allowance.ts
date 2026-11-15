/** REQ-AFF-05: what is free to spend, spread over the days until money next arrives. */
const TZ = 'Asia/Karachi';

/** Today's calendar date in Pakistan, as a UTC-midnight Date so day arithmetic is exact. */
function today(now: Date): Date {
  const [y, m, d] = now.toLocaleDateString('en-CA', { timeZone: TZ }).split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

/** The next date the allowance arrives: this month if still ahead, else next month. A day the month doesn't have (31 in a 30-day month) means its last day. */
export function nextIncome(day: number, now = new Date()): { date: Date; days: number } {
  const t = today(now);
  const on = (y: number, m: number) => new Date(Date.UTC(y, m, Math.min(day, new Date(Date.UTC(y, m + 1, 0)).getUTCDate())));
  let date = on(t.getUTCFullYear(), t.getUTCMonth());
  if (date <= t) date = on(t.getUTCFullYear(), t.getUTCMonth() + 1);
  return { date, days: Math.round((date.getTime() - t.getTime()) / 86_400_000) };
}

/** Whole rupees per day; never negative. */
export function perDay(freePaisa: number, days: number): number {
  return Math.max(0, Math.floor(freePaisa / 100 / Math.max(1, days)));
}

export const shortDate = (d: Date) => d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
