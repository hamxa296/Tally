import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useSession } from '../lib/session';

/** One stop on the guided tour: the page to be on, what to highlight there, and what to say about it. */
interface Step { route: string; target?: string; title: string; body: string[] }

const nav = (to: string) => `.tabbar a[href="${to}"], .sidebar a[href="${to}"]`;

export const TOUR: Step[] = [
  { route: '/', title: 'Welcome to Tally', body: [
    'Tally keeps two things in step: your accounts (where your money is) and your pots (what it is for).',
    'This tour walks through every part of the app. It takes about two minutes, and you can skip it and replay it later from Settings.'] },
  { route: '/', target: '[data-tour="home-balance"]', title: 'Free to spend', body: [
    'The big number is what you can spend without touching money you have protected, such as rent or someone else’s funds.',
    'Below it: the total across all your accounts, how much is protected, and how many transactions are waiting to be sorted. Tell Tally when your allowance arrives and it also shows what you can spend per day until then.'] },
  { route: '/', target: '[data-tour="home-loans"]', title: 'Loans at a glance', body: [
    'What you owe other people and what is to be returned to you. Tap it to open the full loans list.'] },
  { route: '/', target: '[data-tour="home-pots"]', title: 'Your pots', body: [
    'A pot is money set aside for one purpose: food, fees, savings, a trip home. Your pots always add up to exactly what is in your accounts.'] },
  { route: '/', target: '[data-tour="home-quick"]', title: 'Quick actions', body: [
    'Shortcuts for the things you do most: check if you can afford something, move money between pots, add cash spending, and check that Tally matches your bank app.'] },
  { route: '/', target: nav('/review'), title: 'Review', body: [
    'Every new transaction lands here first. The number shows how many are waiting for you.'] },
  { route: '/review', target: '.page-head', title: 'Sorting a transaction', body: [
    'For each one, say what it was (a purchase, income, a loan, a transfer between your own accounts) and which pot it belongs to.',
    'Tally suggests an answer from how you sorted similar ones before. “Always” saves it as a rule, so next time it is sorted for you.',
    'Transfers between your own accounts ask for the other account, and loans ask who and how much, so nothing is half recorded.'] },
  { route: '/pots', target: '.head-actions, .page-head', title: 'Pots', body: [
    'Create a pot for anything you want to set money aside for, and move money between pots whenever plans change. Moving money between pots never touches your bank.'] },
  { route: '/pots', target: '.pot-card, .pot-new', title: 'A pot', body: [
    'Each pot shows what is in it and what you spent from it this month. A lock means it is protected: Tally asks before spending from it and rules cannot touch it.',
    'A pot can be kept in one bank account, so you can see which account holds which money.'] },
  { route: '/accounts', target: '.head-actions, .page-head', title: 'Accounts', body: [
    'Add every bank account, wallet and your cash. Tally only records balances and transactions; it can never move your money.'] },
  { route: '/accounts', target: 'a.card[href="/settings/forwarding"]', title: 'How money gets in', body: [
    'Set up bank alert emails once and Tally records your transactions within seconds. You can also import a statement, or add things by hand.'] },
  { route: '/transactions', target: '.page-head', title: 'Transactions', body: [
    'Everything Tally has recorded. Search, filter by month, tap any transaction to change how it was sorted, or add one the bank did not email you about.'] },
  { route: '/loans', target: '.head-actions, .page-head', title: 'Loans', body: [
    'Record money you borrowed or lent, even from before you used Tally. Add repayments as they happen and see what is still owed.',
    'When a matching amount arrives from the same person, Tally suggests it as a repayment for you to confirm.'] },
  { route: '/plan', target: '.head-actions, .page-head', title: 'Bills and limits', body: [
    'Add upcoming bills so they are counted before you spend, and set daily or monthly spending limits, overall or per pot.'] },
  { route: '/rules', target: '.head-actions, .page-head', title: 'Rules', body: [
    'Rules sort transactions for you: “anything from this shop goes to Food”. The first matching rule wins, and you can switch any rule off.'] },
  { route: '/summaries', target: '.page-head', title: 'Summaries', body: [
    'Where your money went each month: by pot, by person or shop, and compared with the month before.'] },
  { route: '/afford', target: '.page-head', title: 'Can I afford it?', body: [
    'Type an amount and pick a pot. Tally tells you what would be left, and whether it would break a limit or eat into a bill. Nothing moves.'] },
  { route: '/settings/forwarding', target: '.page-head', title: 'Email forwarding', body: [
    'Three guided steps connect your bank’s alert emails. Only transaction alerts are forwarded; codes and passwords are thrown away unread.'] },
  { route: '/settings', target: '[data-tour="replay"], .page-head', title: 'Settings and privacy', body: [
    'Choose how much Tally decides by itself, set when your money arrives, see what Tally keeps, delete all your data, or replay this tour.'] },
  { route: '/', title: 'That’s everything', body: [
    'Start by adding your bank accounts and a couple of pots. Then set up email forwarding so new transactions arrive by themselves.'] },
];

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
  const go = useNavigate();
  const { pathname } = useLocation();
  const [i, setI] = useState<number | null>(null);
  const [box, setBox] = useState<DOMRect | null>(null);
  const card = useRef<HTMLDivElement>(null);
  const [cardH, setCardH] = useState(0);
  const step = i === null ? null : TOUR[i];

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
  useEffect(() => { if (i !== null && i >= TOUR.length) { end(); go('/'); } }, [i, end, go]);

  // Go to the step's page, then keep the highlight on its target while the page loads, scrolls or resizes.
  useEffect(() => { if (step && pathname !== step.route) go(step.route); }, [step, pathname, go]);
  useEffect(() => {
    if (!step) return;
    setBox(null);
    let scrolled = false;
    const tick = () => {
      if (!step.target || window.location.pathname !== step.route) return setBox(null);
      const el = visible(step.target);
      if (!el) return setBox(null);
      if (!scrolled) { scrolled = true; el.scrollIntoView({ block: 'center', behavior: 'auto' }); }
      const r = el.getBoundingClientRect();
      setBox((b) => (b && b.top === r.top && b.left === r.left && b.width === r.width && b.height === r.height ? b : r));
    };
    tick();
    const t = setInterval(tick, 200);
    window.addEventListener('resize', tick);
    window.addEventListener('scroll', tick, true);
    return () => { clearInterval(t); window.removeEventListener('resize', tick); window.removeEventListener('scroll', tick, true); };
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
  const last = i === TOUR.length - 1;

  return (
    <div className="tour" role="dialog" aria-modal="true" aria-label={`Tour, step ${i + 1} of ${TOUR.length}: ${step.title}`}>
      <div className={`tour-block${box ? '' : ' dim'}`} />
      {box && <div className="tour-spot" style={{ top: box.top - pad, left: box.left - pad, width: box.width + pad * 2, height: box.height + pad * 2 }} />}
      <div className="tour-card" ref={card} style={style}>
        <div className="tiny muted">Step {i + 1} of {TOUR.length}</div>
        <h2>{step.title}</h2>
        {step.body.map((b) => <p key={b}>{b}</p>)}
        <div className="row" style={{ gap: 8, marginTop: 14 }}>
          {!last && <button className="btn sm" style={{ border: 0, background: 'none', paddingLeft: 0 }} onClick={end}>Skip tour</button>}
          <span className="grow" />
          {i > 0 && <button className="btn sm" onClick={() => move(-1)}>Back</button>}
          <button className="btn sm primary" autoFocus onClick={() => move(1)}>{last ? 'Start using Tally' : i === 0 ? 'Show me around' : 'Next'}</button>
        </div>
      </div>
    </div>
  );
}
