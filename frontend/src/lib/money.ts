/** Money crosses the API as PKR strings like "249.50". Never parse to float for arithmetic. */

/** "12000.00" -> "PKR 12,000"; "249.5" -> "PKR 249.50"; signed variant adds -/+ */
export function pkr(amount: string | number, opts: { sign?: '-' | '+' | '' } = {}): string {
  const s = String(amount).trim();
  const neg = s.startsWith('-');
  const [whole, frac = ''] = s.replace(/^[-+]/, '').split('.');
  const grouped = whole.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const cents = frac.padEnd(2, '0').slice(0, 2);
  const body = cents === '00' ? grouped : `${grouped}.${cents}`;
  const sign = opts.sign ?? (neg ? '-' : '');
  return `${sign}PKR ${body}`;
}

/** Integer paisa from a PKR string, for comparisons and progress bars only. */
export function toPaisa(amount: string): number {
  const s = amount.trim();
  const neg = s.startsWith('-');
  const [whole, frac = ''] = s.replace(/^[-+]/, '').split('.');
  const v = Number(whole || '0') * 100 + Number(frac.padEnd(2, '0').slice(0, 2));
  return neg ? -v : v;
}

/** Validates what a user typed ("3,500", "PKR 3500.5") and returns the API string, or null. */
export function parseAmount(input: string): string | null {
  const s = input.replace(/pkr/i, '').replace(/[,\s]/g, '');
  if (!/^\d{1,10}(\.\d{1,2})?$/.test(s)) return null;
  if (Number(s) <= 0) return null;
  return s;
}
