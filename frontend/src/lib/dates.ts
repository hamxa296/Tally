const TZ = 'Asia/Karachi';

/** API times are UTC; SQLite (local dev) drops the offset, so treat offset-less times as UTC. */
export const toDate = (iso: string) => new Date(/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);
export const monthKey = (iso: string) => toDate(iso).toLocaleDateString('en-CA', { timeZone: TZ }).slice(0, 7);
export const monthName = (k: string) => new Date(`${k}-15T12:00:00Z`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: TZ });
export const thisMonth = () => monthKey(new Date().toISOString());

export const time = (iso: string) =>
  toDate(iso).toLocaleTimeString('en-PK', { hour: 'numeric', minute: '2-digit', timeZone: TZ }).toLowerCase();

export function dayLabel(iso: string, now = new Date()): string {
  const key = (d: Date) => d.toLocaleDateString('en-CA', { timeZone: TZ });
  const d = toDate(iso);
  if (key(d) === key(now)) return 'Today';
  const y = new Date(now.getTime() - 86_400_000);
  if (key(d) === key(y)) return 'Yesterday';
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: TZ });
}

export function relative(iso: string | null | undefined): string {
  if (!iso) return 'never';
  const mins = Math.round((Date.now() - toDate(iso).getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  const h = Math.round(mins / 60);
  if (h < 24) return `${h} hour${h === 1 ? '' : 's'} ago`;
  const d = Math.round(h / 24);
  return `${d} day${d === 1 ? '' : 's'} ago`;
}

/** Local datetime-input value (Pakistan time) for "now". */
export function nowLocalInput(): string {
  const d = new Date(Date.now() + 5 * 3600_000);
  return d.toISOString().slice(0, 16);
}
