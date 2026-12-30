import type { Pot, Transaction } from '../api/types';

const PALETTE = ['#E07A5F', '#3D7EA6', '#E8A33D', '#7A5CC2', '#2A9D8F', '#C2577A', '#6B8E23', '#B5651D'];

export function potColor(pot: Pot | undefined, all: Pot[] = []): string {
  if (!pot) return '#CFCDC4';
  if (pot.kind === 'pending') return '#9AA19C';
  if (pot.kind === 'unallocated') return '#8A9A8C';
  const users = all.filter((p) => p.kind === 'user').sort((a, b) => a.id - b.id);
  const i = users.findIndex((p) => p.id === pot.id);
  return PALETTE[(i < 0 ? pot.id : i) % PALETTE.length];
}

/** What the user sees: the system pot for money in no pot is called "Not in a pot yet" (REQ-LED-16). */
export const potLabel = (p: Pot | undefined) => (p?.kind === 'unallocated' ? 'Not in a pot yet' : p?.name ?? '');

/** One payment that several pots paid for together (REQ-REV-15), as opposed to one split into different things. */
export const paidFromPots = (t: Transaction) => {
  const parts = t.parts ?? [];
  return t.direction === 'debit' && parts.length > 1 && parts.every((p) => p.intent === parts[0].intent && p.loan_id == null)
    && new Set(parts.map((p) => p.pot_id)).size === parts.length;
};

export const potSubtitle = (p: Pot) =>
  p.kind === 'pending' ? 'Waiting for review' : p.kind === 'unallocated' ? 'Not given a job yet' : p.protected ? 'Protected' : 'Spending pot';

export function initials(name: string | null | undefined): string {
  const words = (name || '?').replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/).filter(Boolean);
  if (!words.length) return '?';
  return (words.length === 1 ? words[0].slice(0, 2) : words[0][0] + words[1][0]).toUpperCase();
}

const AV = ['#E07A5F', '#3D7EA6', '#7A5CC2', '#2A9D8F', '#C2577A', '#B5651D', '#5E8C6A'];
export function avatarColor(seed: string | null | undefined): string {
  let h = 0;
  for (const c of seed || '') h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return AV[h % AV.length];
}

export const INTENT_LABEL: Record<string, string> = {
  purchase: 'Spending', own_transfer: 'Own transfer', reversal: 'Reversal', income: 'Income',
  loan_given: 'Loan', loan_repayment: 'Loan', other: 'Other',
};

export const SOURCE_LABEL: Record<string, string> = {
  manual: 'Added by hand', csv: 'CSV import', json: 'Import', reconciliation: 'Balance check',
};
export const sourceLabel = (s: string) => (s.startsWith('email') ? 'Email alert' : SOURCE_LABEL[s] ?? s);
