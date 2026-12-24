import { useMemo } from 'react';
import type { LucideIcon } from 'lucide-react';
import { ArrowLeftRight, CircleUser, HandCoins, Home, Inbox, Layers } from 'lucide-react';
import { api } from '../api/client';
import type { Part, User } from '../api/types';
import { refresh } from './data';
import { useSession } from './session';

/*
 * Each person's own Tally. They pick the parts they want in a short questionnaire (pages/Welcome.tsx) and
 * can change them in You, Your Tally (pages/YourTally.tsx); everything else stays out of sight. The choice
 * lives on the server (users.features); ask about it only through this file.
 */
export const ALL_PARTS: readonly Part[] = ['loans', 'money', 'pots', 'plan', 'bank'];
/** These work on your accounts, so they go when "my own money" goes. */
const NEEDS_MONEY: readonly Part[] = ['pots', 'plan', 'bank'];

/** The parts this person has on. A user saved on this phone before the questionnaire existed has none
 * listed: they keep everything until the server says otherwise. */
export function partsOf(user: Pick<User, 'features'> | null | undefined): ReadonlySet<Part> {
  return new Set(user?.features ?? ALL_PARTS);
}

/** Turn a part on or off, keeping the set sensible: anything that needs your accounts leaves with them and
 * brings them back. Null when it would leave an empty app. */
export function toggled(parts: ReadonlySet<Part>, part: Part, on: boolean): Part[] | null {
  const next = new Set(parts);
  if (on) { next.add(part); if (NEEDS_MONEY.includes(part)) next.add('money'); }
  else { next.delete(part); if (part === 'money') NEEDS_MONEY.forEach((p) => next.delete(p)); }
  return next.has('loans') || next.has('money') ? ALL_PARTS.filter((p) => next.has(p)) : null;
}

export function useFeatures() {
  const { user } = useSession();
  const key = user?.features?.join();
  return useMemo(() => {
    const parts = partsOf(user);
    return { parts, has: (p: Part) => parts.has(p) };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
}

export const PART_NAME: Record<Part, string> = {
  loans: 'Loans', money: 'My own money', pots: 'Pots', plan: 'Bills and limits', bank: 'Bank alert emails',
};

/** The part a screen belongs to, or null for the ones everybody has. */
const SCREENS: [string, Part][] = [
  ['/settings/forwarding', 'bank'], ['/pots', 'pots'], ['/plan', 'plan'], ['/afford', 'plan'], ['/loans', 'loans'],
  ['/review', 'money'], ['/accounts', 'money'], ['/transactions', 'money'], ['/rules', 'money'], ['/summaries', 'money'], ['/check-balance', 'money'],
];
export function partOfScreen(path: string): Part | null {
  return SCREENS.find(([to]) => path === to || path.startsWith(`${to}/`))?.[1] ?? null;
}
/** Payments wait in Review when they come from the bank or need a pot. Someone who types their own in and
 * has no pots has nothing to sort, so Review and Rules stay off their menus. */
const sorts = (parts: ReadonlySet<Part>) => parts.has('pots') || parts.has('bank');

/** Does that screen belong on this person's menus, links and tour? */
export function shows(parts: ReadonlySet<Part>, path: string): boolean {
  if (path === '/') return parts.has('money');   // without accounts, Loans is the front page
  if (path === '/review' || path === '/rules') return sorts(parts);
  const p = partOfScreen(path);
  return p === null || parts.has(p);
}

export interface Tab { to: string; label: string; icon: LucideIcon; end?: boolean; badge?: boolean; also?: string[] }

/** The phone's tab bar for these parts. Everything on gives the full bar; loans only gives two tabs.
 * Without pots, the list of payments takes the pots' place. */
export function tabsFor(parts: ReadonlySet<Part>): Tab[] {
  const money = parts.has('money'), pots = parts.has('pots'), review = sorts(parts);
  const under = ['/accounts', '/transactions', '/rules', '/summaries', '/plan', '/afford', '/settings'];
  return [
    money && { to: '/', label: 'Home', icon: Home, end: true, also: review ? undefined : ['/review'] },
    money && review && { to: '/review', label: 'Review', icon: Inbox, badge: true },
    pots && { to: '/pots', label: 'Pots', icon: Layers },
    money && !pots && { to: '/transactions', label: 'Payments', icon: ArrowLeftRight },
    parts.has('loans') && { to: '/loans', label: 'Loans', icon: HandCoins },
    { to: '/more', label: 'You', icon: CircleUser, also: under },
  ].filter((t) => !!t) as Tab[];
}

/** Save the parts, then reload what's on screen: balances and lists follow the choice. */
export function useSaveParts() {
  const { setUser } = useSession();
  return async (features: Part[]) => { setUser(await api.updateMe({ features })); refresh(); };
}
