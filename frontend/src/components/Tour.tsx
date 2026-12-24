import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import type { Part } from '../api/types';
import { shows, useFeatures } from '../lib/features';
import { useSession } from '../lib/session';

/** One stop on the guided tour: the page to be on, what to highlight there, and what to say about it.
 * A step about a screen that isn't in this person's Tally is left out; `needs` says so for the rest. */
interface Step { route: string; target?: string; title: string; body: string[]; needs?: Part }

const nav = (to: string) => `.tabbar a[href="${to}"], .sidebar a[href="${to}"]`;

/** Loans only: five stops, because that is all there is. */
const LOANS_TOUR: Step[] = [
  { route: '/loans', title: 'Welcome to Tally', body: ['Tally remembers who owes who, so nobody has to. Here is a quick look around.'] },
  { route: '/loans', target: '[data-tour="loans-balance"]', title: 'Where you stand', body: ['Everything you’re owed, less everything you owe.'] },
  { route: '/loans', target: '[data-tour="loans-new"]', title: 'Add a loan', body: ['Say who, how much and which way. It lands on that person’s card, where you also record what’s been paid back.'] },
  { route: '/loans', title: 'Friends on Tally', body: ['Open a person, tap Manage and send them a link. After that, loans and repayments between you show up on both phones for the other to confirm.'] },
  { route: '/more', target: nav('/more'), title: 'Your Tally', body: ['Settings are here. If you ever want your own money, pots or bills in Tally too, turn them on in Your Tally.'] },
];

const TOUR: Step[] = [
  { route: '/', title: 'Welcome to Tally', needs: 'pots', body: [
    'Tally keeps two things in step: your accounts (where your money is) and your pots (what it is for).',
    'This tour walks through every part of the app. It takes about two minutes, and you can skip it and replay it later from Settings.'] },
  { route: '/', target: '[data-tour="home-balance"]', title: 'Free to spend', needs: 'pots', body: [
    'The big number is what you can spend without touching money you have protected, such as rent or someone else’s funds.',
    'Tell Tally when your allowance arrives and it shows what you can spend per day until then. The bar splits your money across your pots.'] },
  { route: '/', target: '[data-tour="home-pots"]', title: 'Your pots', needs: 'pots', body: [
    'A pot is money set aside for one purpose: food, fees, savings, a trip home. Your pots always add up to exactly what is in your accounts.'] },
  { route: '/', target: '[data-tour="home-quick"]', title: 'Quick actions', needs: 'pots', body: [
    'Shortcuts for the things you do most: add cash spending, ask Tally, and move money between pots.'] },
  { route: '/', target: nav('/review'), title: 'Review', needs: 'pots', body: [
    'Every new transaction lands here first. The number shows how many are waiting for you.'] },
  { route: '/review', target: '.page-head', title: 'Sorting a transaction', needs: 'pots', body: [
    'One payment at a time: say what it was (spending, income, a transfer between your own accounts) and which pot it belongs to. Skip any you are not sure about.',
    'Tally suggests an answer from how you sorted similar ones before. “Save as rule” saves it, so next time it is sorted for you.',
    'Transfers between your own accounts ask for the other account, so nothing is half recorded.'] },
  { route: '/pots', target: '.head-actions, .page-head', title: 'Pots', body: [
    'Create a pot for anything you want to set money aside for, and move money between pots whenever plans change. Moving money between pots never touches your bank.'] },
  { route: '/pots', target: '.pot-card, .pot-new', title: 'A pot', body: [
    'Each pot shows what is in it and what you spent from it this month. A lock means it is protected: Tally asks before spending from it and rules cannot touch it.',
    'A pot can be kept in one bank account, so you can see which account holds which money.'] },
  { route: '/accounts', target: '.head-actions, .page-head', title: 'Accounts', body: [
    'Add every bank account, wallet and your cash. Tally only records balances and transactions; it can never move your money.'] },
  { route: '/accounts', target: 'a.card[href="/settings/forwarding"]', title: 'How money gets in', needs: 'bank', body: [
    'Set up bank alert emails once and Tally records your transactions within seconds. You can also import a statement, or add things by hand.'] },
  { route: '/transactions', target: '.page-head', title: 'Transactions', body: [
    'Everything Tally has recorded. Search, filter by month, tap any transaction to change how it was sorted, or add one the bank did not email you about.'] },
  { route: '/loans', target: '.head-actions, .page-head', title: 'Loans', body: [
    'Record money you borrowed or lent, even from before you used Tally. Add repayments as they happen and see what is still owed.',
    'When a matching amount arrives from the same person, Tally suggests it as a repayment for you to confirm.'] },
  { route: '/plan', target: '.head-actions, .page-head', title: 'Bills and limits', body: [
    'Add upcoming bills so they are counted before you spend, and set daily or monthly spending limits, overall or for one kind of spending.'] },
  { route: '/rules', target: '.head-actions, .page-head', title: 'Rules', needs: 'pots', body: [
    'Rules sort transactions for you: “anything from this shop goes to Food”. The first matching rule wins, and you can switch any rule off.'] },
  { route: '/summaries', target: '.page-head', title: 'Spending', body: [
    'Where your money went today, this week or this month: by label and by shop, and compared with the period before.',
    'Choose to get it as a notification every evening, every Sunday or at the end of the month.'] },
  { route: '/settings/forwarding', target: '.page-head', title: 'Email forwarding', body: [
    'Three guided steps connect your bank’s alert emails. Only transaction alerts are forwarded; codes and passwords are thrown away unread.'] },
  { route: '/settings', target: '.page-head', title: 'Settings and privacy', body: [
    'Choose which parts of Tally you see, install it on your phone, turn on notifications, manage your labels, choose how much Tally decides by itself, see what Tally keeps, delete your data, or replay this tour (at the bottom).'] },
  { route: '/', title: 'That’s everything', needs: 'pots', body: [
    'Start by adding your bank accounts and a couple of pots. Then set up email forwarding so new transactions arrive by themselves.'] },
];

/** What the full tour says differently to someone whose Tally has no pots. */
const NO_POTS_TOUR: Step[] = [
  { route: '/', title: 'Welcome to Tally', body: ['Tally keeps track of your money: what you have, and where it goes. Here is a quick look around.'] },
  { route: '/', target: '[data-tour="home-balance"]', title: 'Your money', body: ['All your accounts added up. Set your payday to see what that is per day until money next arrives.'] },
  { route: '/', target: '[data-tour="home-quick"]', title: 'Add a payment', body: ['Tap + for anything you spend or get. It comes off your balance straight away.'] },
  { route: '/review', target: '.page-head', title: 'Review', needs: 'bank', body: ['Payments from your bank land here first. Say what each one was, once: Tally learns, and suggests the same next time.'] },
];

/** The stops for the parts this person has on, in order. */
export function tourFor(parts: ReadonlySet<Part>): Step[] {
  if (!parts.has('money')) return LOANS_TOUR;
  const mine = (s: Step) => shows(parts, s.route) && (!s.needs || parts.has(s.needs));
  if (parts.has('pots')) return TOUR.filter(mine);
  return [...NO_POTS_TOUR, ...TOUR.map((s) => (s.route === '/transactions' ? { ...s, title: 'Payments' } : s))].filter(mine);   // that screen's name without pots
}

const doneKey = (id: number) => `tally.tour.${id}`;
/** Ask the tour to start (used by the “Replay the tour” button). */
export const startTour = () => window.dispatchEvent(new Event('tally:tour'));

/** The first candidate (in the order written) that is actually on screen: phone and desktop show different controls. */
function visible(sel: string): HTMLElement | null {
  for (const one of sel.split(', ')) {
    for (const el of document.querySelectorAll<HTMLElement>(one)) {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden') return el;
    }
  }
  return null;
}

export default function Tour() {
  const { user } = useSession();
  const { parts } = useFeatures();
  const steps = useMemo(() => tourFor(parts), [parts]);
  const go = useNavigate();
  const { pathname } = useLocation();
  const [i, setI] = useState<number | null>(null);
  const [box, setBox] = useState<DOMRect | null>(null);
  const card = useRef<HTMLDivElement>(null);
  const [cardH, setCardH] = useState(0);
  const step = i === null ? null : steps[i];

  // First visit on this device: start by itself. `tally.tour.off` lets automated tests opt out.
  useEffect(() => {
    if (!user) return;
    let seen = true;
    try { seen = !!localStorage.getItem(doneKey(user.id)) || !!localStorage.getItem('tally.tour.off'); } catch { /* storage blocked: don't nag */ }
    if (!seen) setI(0);
  }, [user?.id]);
  useEffect(() => {
    const on = () => setI(0);
    window.addEventListener('tally:tour', on);
    return () => window.removeEventListener('tally:tour', on);
  }, []);

  const end = useCallback(() => {
    if (user) try { localStorage.setItem(doneKey(user.id), '1'); } catch { /* ignore */ }
    setI(null); setBox(null);
  }, [user]);
  const move = useCallback((d: number) => setI((n) => {
    if (n === null) return n;
    const next = n + d;
    return next < 0 ? 0 : next;
  }), []);
  useEffect(() => { if (i !== null && i >= steps.length) { end(); go('/'); } }, [i, end, go, steps]);

  // Go to the step's page, then keep the highlight on its target while the page loads, scrolls or resizes.
  useEffect(() => { if (step && pathname !== step.route) go(step.route); }, [step, pathname, go]);
  // Follow the target every frame (the page fades in, scrolls and loads under the tour), so the
  // highlight never lags behind or jumps in steps. Between steps the old highlight stays put
  // until the new target is on screen, then glides there: no flash of the full dark overlay.
  const [glide, setGlide] = useState(false);
  useEffect(() => {
    if (!step) return;
    if (!step.target) setBox(null);
    setGlide(true);
    const off = setTimeout(() => setGlide(false), 320);
    let scrolled = false, frame = 0;
    const since = performance.now();
    const tick = () => {
      frame = requestAnimationFrame(tick);
      if (!step.target) return;
      const el = window.location.pathname === step.route ? visible(step.target) : null;
      // Give a new page a moment to show its target before falling back to a centred card.
      if (!el) { if (performance.now() - since > 900) setBox(null); return; }
      if (!scrolled) {
        scrolled = true;
        const r0 = el.getBoundingClientRect();
        if (r0.top < 72 || r0.bottom > window.innerHeight - 96) el.scrollIntoView({ block: 'center', behavior: 'auto' });
      }
      const r = el.getBoundingClientRect();
      setBox((b) => (b && Math.abs(b.top - r.top) < .5 && Math.abs(b.left - r.left) < .5 && b.width === r.width && b.height === r.height ? b : r));
    };
    tick();
    return () => { cancelAnimationFrame(frame); clearTimeout(off); };
  }, [step]);

  useEffect(() => {
    if (!step) return;
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') end();
      else if (e.key === 'ArrowRight') move(1);
      else if (e.key === 'ArrowLeft') move(-1);
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [step, end, move]);
  useLayoutEffect(() => { if (card.current) setCardH(card.current.offsetHeight); }, [i, box]);

  if (!step || i === null) return null;
  const vw = window.innerWidth, vh = window.innerHeight;
  const w = Math.min(360, vw - 24);
  const pad = 6;
  let style: React.CSSProperties;
  if (box) {
    const below = vh - box.bottom, above = box.top;
    const left = Math.max(12, Math.min(box.left + box.width / 2 - w / 2, vw - w - 12));
    const fitsBelow = below >= cardH + 24, fitsAbove = above >= cardH + 24;
    if (fitsBelow || (!fitsAbove && below >= above)) style = { left, top: Math.min(box.bottom + pad + 10, Math.max(12, vh - cardH - 12)), width: w };
    else style = { left, top: Math.max(12, box.top - pad - 10 - cardH), width: w };
  } else style = { left: (vw - w) / 2, top: Math.max(12, (vh - cardH) / 2), width: w };
  const last = i === steps.length - 1;

  return (
    <div className={`tour${glide ? ' gliding' : ''}`} role="dialog" aria-modal="true" aria-label={`Tour, step ${i + 1} of ${steps.length}: ${step.title}`}>
      <div className={`tour-block${box ? '' : ' dim'}`} />
      {box && <div className="tour-spot" style={{ top: box.top - pad, left: box.left - pad, width: box.width + pad * 2, height: box.height + pad * 2 }} />}
      <div className="tour-card" ref={card} style={style}>
        <div className="tiny muted">Step {i + 1} of {steps.length}</div>
        <h2>{step.title}</h2>
        {step.body.map((b) => <p key={b}>{b}</p>)}
        <div className="row tour-actions" style={{ gap: 8, marginTop: 14 }}>
          {!last && <button className="tour-skip" onClick={end}>Skip tour</button>}
          <span className="grow" />
          {i > 0 && <button className="btn sm" onClick={() => move(-1)}>Back</button>}
          <button className="btn sm primary" autoFocus onClick={() => move(1)}>{last ? 'Start using Tally' : i === 0 ? 'Show me around' : 'Next'}</button>
        </div>
      </div>
    </div>
  );
}
