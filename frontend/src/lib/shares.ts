/** Several pots paying for one payment together (REQ-REV-15). All amounts are paisa. */

/** `set` is what the user gave this pot by hand; null lets it cover whatever is still left, up to what it holds. */
export interface Share { pot: number; set: number | null }

/** What each pot pays: amounts set by hand stay as they are, and the other pots fill up the rest in the order they were picked. */
export function fill(shares: Share[], total: number, holds: (pot: number) => number): number[] {
  let left = total - shares.reduce((n, s) => n + (s.set ?? 0), 0);
  return shares.map((s) => {
    if (s.set != null) return s.set;
    const v = Math.max(0, Math.min(left, holds(s.pot)));
    left -= v;
    return v;
  });
}

/** Set one pot's amount. One other pot always stays free to make up the difference, so moving one moves the other. */
export function setShare(shares: Share[], pot: number, amount: number): Share[] {
  const next = shares.map((s) => (s.pot === pot ? { ...s, set: amount } : s));
  if (next.length < 2 || next.some((s) => s.set == null)) return next;
  const free = next.findIndex((s) => s.pot !== pot);
  return next.map((s, i) => (i === free ? { ...s, set: null } : s));
}

/** Pick a pot, or let go of it. Letting go frees the others to cover its share. */
export function toggleShare(shares: Share[], pot: number): Share[] {
  return shares.some((s) => s.pot === pot)
    ? shares.filter((s) => s.pot !== pot).map((s) => ({ ...s, set: null }))
    : [...shares, { pot, set: null }];
}
