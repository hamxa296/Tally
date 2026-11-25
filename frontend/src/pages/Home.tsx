import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowLeftRight, CalendarClock, Gauge, ChevronRight, Mic, Plus, Search } from 'lucide-react';
import { api } from '../api/client';
import { QuickCashSheet } from '../components/QuickCash';
import { AskTallySheet } from '../components/AskTally';
import { MovesBanner } from '../components/Moves';
import { nextIncomeFor, perDay, shortDate } from '../lib/allowance';
import { useHome } from '../lib/home';
import { refresh } from '../lib/data';
import { pkr, toPaisa } from '../lib/money';
import { potColor, potLabel } from '../lib/pots';
import { useSession } from '../lib/session';
import { ErrorNote, Money, Sheet, Skeleton, TallyMark } from '../components/ui';
import { dueLabel, todayISO } from './Plan';
import { AddAccountSheet, AddTransactionSheet, MoveMoneySheet, NewPotSheet } from '../components/forms';

const addDays = (n: number) => new Date(Date.now() + n * 86_400_000).toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' });

/** REQ-AFF-05: the day of the month the allowance or pay arrives. */
type IncomePatch = { income_day?: number; next_income_on?: string | null };
const tomorrow = () => { const d = new Date(Date.now() + 86_400_000); return d.toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' }); };

/** REQ-AFF-05, -06: monthly payday, or the date money that isn't monthly (a scholarship) next comes. */
export function IncomeDaySheet({ day, on, onClose, onSave }: { day: number | null; on?: string | null; onClose: () => void; onSave: (p: IncomePatch) => Promise<void> }) {
  const live = on && on >= tomorrow() ? on : null;
  const [mode, setMode] = useState<'month' | 'date'>(live ? 'date' : 'month');
  const [d, setD] = useState(day ?? 1);
  const [date, setDate] = useState(live ?? '');
  const [error, setError] = useState<unknown>();
  const save = () => onSave(mode === 'month' ? { income_day: d, next_income_on: null } : { next_income_on: date }).catch(setError);
  return (
    <Sheet title="When does your money arrive?" onClose={onClose}>
      <div className="stack">
        <div className="seg" role="tablist" aria-label="How often">
          <button role="tab" aria-selected={mode === 'month'} className={mode === 'month' ? 'on' : ''} onClick={() => setMode('month')}>Every month</button>
          <button role="tab" aria-selected={mode === 'date'} className={mode === 'date' ? 'on' : ''} onClick={() => setMode('date')}>On a date</button>
        </div>
        {mode === 'month' ? (
          <label className="field">Day of the month
            <select className="input" value={d} onChange={(e) => setD(+e.target.value)}>
              {Array.from({ length: 31 }, (_, k) => k + 1).map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
        ) : (
          <label className="field">Next money comes on
            <input className="input" type="date" min={tomorrow()} value={date} onChange={(e) => setDate(e.target.value)} />
          </label>
        )}
        <ErrorNote error={error} />
        <div className="row">
          {(day != null || live) && <button className="btn" onClick={() => onSave({ income_day: 0, next_income_on: null }).catch(setError)}>Stop showing it</button>}
          <button className="btn primary grow" disabled={mode === 'date' && !date} onClick={save}>Save</button>
        </div>
      </div>
    </Sheet>
  );
}

/** This week at a glance: what was spent and on what, with a way into the full review (SRS 4.20). */
/** First tap on Ask Tally with AI help off: say what the AI sees, then turn it on (REQ-AI-01 opt-in). */
function AiOptInSheet({ onClose, onOn }: { onClose: () => void; onOn: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  return (
    <Sheet title="Turn on AI help?" onClose={onClose}>
      <div className="stack">
        <p style={{ margin: 0 }}>Ask Tally turns a sentence like "paid 450 for lunch" into a draft you check and save.</p>
        <p className="small muted" style={{ margin: 0 }}>The AI sees your words and the names of your accounts, pots and people. It never sees balances, account numbers or emails. Nothing is saved until you confirm. You can turn this off any time in Settings.</p>
        <ErrorNote error={err} />
        <button className="btn primary" disabled={busy} onClick={async () => { setBusy(true); setErr(null); try { await onOn(); } catch (e) { setErr(e); setBusy(false); } }}>Turn on AI help</button>
        <button className="btn" onClick={onClose}>Not now</button>
      </div>
    </Sheet>
  );
}

export default function Home() {
  const { user, setUser } = useSession();
  // One request for the whole screen, shown from the last visit while it loads (NFR-PRF-04).
  const home = useHome();
  const h = home.data;
  const s = { data: h?.summary, error: home.error };
  const pots = { data: h?.pots };
  const accounts = { data: h?.accounts };
  const limits = { data: h?.limits };
  const bills = { data: h?.bills };
  const [sheet, setSheet] = useState<null | 'account' | 'pot' | 'move' | 'txn' | 'cash' | 'income' | 'ask' | 'voice' | 'aioptin'>(null);
  // Home-screen shortcuts of the installed app (REQ-PWA-01): /?open=ask or /?open=cash
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    const o = params.get('open');
    if (o === 'ask' || o === 'cash') { setSheet(o); params.delete('open'); setParams(params, { replace: true }); }
  }, [params, setParams]);
  const ai = { data: h?.assistant };

  const userPots = (pots.data ?? []).filter((p) => p.kind === 'user' && !p.archived);
  const toReview = h?.to_review ?? 0;
  const setup = [
    { done: (accounts.data?.length ?? 0) > 0, label: 'Add an account', act: () => setSheet('account') },
    { done: userPots.length > 0, label: 'Create a pot', act: () => setSheet('pot') },
    { done: h?.forwarding_status === 'active', label: 'Turn on email forwarding', to: '/settings/forwarding' },
  ];
  const setupLeft = setup.filter((x) => !x.done).length;
  const loaded = s.data && pots.data && accounts.data;

  const greeting = (() => {
    const h24 = Number(new Date().toLocaleString('en-GB', { hour: 'numeric', hour12: false, timeZone: 'Asia/Karachi' }));
    const part = h24 < 5 ? 'Evening' : h24 < 12 ? 'Morning' : h24 < 17 ? 'Afternoon' : 'Evening';
    const first = user?.full_name?.trim().split(/\s+/)[0];
    return first ? `${part}, ${first}` : `Good ${part.toLowerCase()}`;
  })();
  const today = new Date().toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'Asia/Karachi' });
  const live = (pots.data ?? []).filter((p) => !p.archived && p.kind !== 'pending');
  const inPots = userPots.filter((p) => toPaisa(p.balance) > 0);
  const unplanned = live.find((p) => p.kind === 'unallocated');
  const potTotal = inPots.reduce((a, p) => a + toPaisa(p.balance), 0);
  const askOpen = (voice?: boolean) => setSheet(ai.data!.allowed ? (voice ? 'voice' : 'ask') : 'aioptin');
  const alerts = (limits.data ?? []).filter((l) => l.level !== 'ok');
  const dueSoon = (bills.data ?? []).filter((c) => c.due_date <= addDays(7));
  const topPots = [...userPots].sort((a, b) => toPaisa(b.balance) - toPaisa(a.balance)).slice(0, 3);

  return (
    <div className="page home">
      <h1 className="sr-only">Home</h1>
      <header className="home-head">
        <TallyMark size={28} />
        <div className="grow">
          <div className="eyebrow-caps">{today}</div>
          <div className="home-hello">{greeting}</div>
        </div>
        <Link to="/transactions" className="round-btn mobile-only" aria-label="Search payments"><Search size={19} /></Link>
        <div className="head-actions desktop-only">
          <button className="btn" onClick={() => setSheet('txn')}><Plus size={17} /> Add transaction</button>
          <button className="btn primary" onClick={() => setSheet('move')}><ArrowLeftRight size={17} /> Move money</button>
        </div>
      </header>

      <ErrorNote error={s.error} />
      <MovesBanner />
      {!loaded ? <Skeleton h={190} n={2} /> : (
        <div className="home-col stack" style={{ gap: 28 }}>
          <section className="balance-card" data-tour="home-balance">
            <div className="stack" style={{ gap: 6 }}>
              <div className="bc-label">Free to spend</div>
              <Money value={s.data!.available} className="bc-amount" />
              {(() => {
                // REQ-AFF-05: what that is per day until money next arrives.
                const n = user ? nextIncomeFor(user) : null;
                if (!n) return <button className="bc-line" aria-label="Set when your money arrives" onClick={() => setSheet('income')}>Set your payday to see a daily amount</button>;
                return (
                  <button className="bc-line" aria-label="Daily amount" onClick={() => setSheet('income')}>
                    <b>{pkr(perDay(toPaisa(s.data!.available), n.days))}</b> a day for {n.days} day{n.days === 1 ? '' : 's'} <span className="bc-dim">· money comes {shortDate(n.date)}</span>
                  </button>
                );
              })()}
            </div>
            {(potTotal > 0 || toPaisa(s.data!.reserved) > 0) && (
              <div className="stack" style={{ gap: 10 }}>
                <div className="bc-split" aria-hidden>
                  {inPots.map((p) => <span key={p.id} style={{ flex: toPaisa(p.balance), background: potColor(p, pots.data) }} />)}
                  {unplanned && toPaisa(unplanned.balance) > 0 && <span style={{ flex: toPaisa(unplanned.balance), background: 'rgba(237, 230, 214, .18)' }} />}
                </div>
                <div className="bc-foot">
                  <span>{inPots.length} pot{inPots.length === 1 ? '' : 's'} · {pkr((potTotal / 100).toFixed(2))}</span>
                  {toPaisa(s.data!.reserved) > 0
                    ? <span>{pkr(s.data!.reserved)} protected</span>
                    : unplanned && <span>Unplanned {pkr(unplanned.balance)}</span>}
                </div>
              </div>
            )}
          </section>

          <div className={`home-actions${ai.data?.available ? '' : ' two'}`} data-tour="home-quick">
            <button onClick={() => setSheet('cash')} aria-label="Add cash spending"><span className="ha-icon cta"><Plus size={24} strokeWidth={2.2} /></span>Add spending</button>
            {ai.data?.available && <button onClick={() => askOpen()} aria-label="Ask Tally"><span className="ha-icon"><Mic size={22} /></span>Ask Tally</button>}
            <button onClick={() => setSheet('move')}><span className="ha-icon"><ArrowLeftRight size={22} /></span>Move money</button>
          </div>

          {(toReview > 0 || alerts.length > 0 || dueSoon.length > 0 || setupLeft > 0) && (
            <div className="stack" style={{ gap: 10 }}>
              {toReview > 0 && (
                <Link to="/review" className="nudge">
                  <span className="nudge-dot" />
                  <span className="grow"><b>{toReview} payment{toReview === 1 ? '' : 's'}</b> <span className="muted">to sort</span></span>
                  {toPaisa(s.data!.unsorted_out ?? '0') > 0 && <span className="muted num">{pkr(s.data!.unsorted_out!)}</span>}
                  <ChevronRight size={16} className="muted" />
                </Link>
              )}
              {alerts.map((l) => {
                const pot = pots.data?.find((p) => p.id === l.pot_id);
                const over = l.level === 'over';
                return (
                  <Link key={l.id} to="/plan" className={`nudge${over ? ' bad' : ''}`}>
                    <Gauge size={16} className="nudge-icon" />
                    <span className="grow"><b>{over ? 'Over' : `${Math.round(l.ratio * 100)}% of`}</b> <span className="muted">your {l.period === 'day' ? 'daily' : 'monthly'} {pot ? `${pot.name} ` : ''}limit</span></span>
                    <span className="muted num">{pkr(l.spent)}</span>
                    <ChevronRight size={16} className="muted" />
                  </Link>
                );
              })}
              {dueSoon.length > 0 && <div className="eyebrow-caps" style={{ marginTop: 6 }}>Bills due this week</div>}
              {dueSoon.map((c) => (
                <Link key={c.id} to="/plan" className="nudge">
                  <CalendarClock size={16} className="nudge-icon" />
                  <span className="grow"><b>{c.name}</b> <span className="muted" style={c.due_date < todayISO() ? { color: 'var(--danger)' } : undefined}>{dueLabel(c.due_date).toLowerCase()}</span></span>
                  <span className="muted num">{pkr(c.amount)}</span>
                  <ChevronRight size={16} className="muted" />
                </Link>
              ))}
              {setupLeft > 0 && setup.filter((x) => !x.done).map((x) => {
                const inner = (<><span className="nudge-dot off" /><span className="grow">{x.label}</span><ChevronRight size={16} className="muted" /></>);
                return x.to ? <Link key={x.label} to={x.to} className="nudge">{inner}</Link>
                  : <button key={x.label} className="nudge" onClick={x.act}>{inner}</button>;
              })}
            </div>
          )}

          <section data-tour="home-pots">
            <div className="section-head">
              <span className="eyebrow-caps">Pots</span>
              <Link to="/pots" className="link-btn">See all</Link>
            </div>
            <div className="plain-list">
              {topPots.map((p) => (
                <Link key={p.id} to="/pots" className="plain-row">
                  <span className="dot8" style={{ background: potColor(p, pots.data) }} />
                  <span className="grow">{potLabel(p)}</span>
                  <span className="num" style={toPaisa(p.balance) < 0 ? { color: 'var(--danger)' } : undefined}>{pkr(p.balance).replace('PKR ', '')}</span>
                </Link>
              ))}
              {userPots.length === 0 && (
                <button className="plain-row" onClick={() => setSheet('pot')}>
                  <Plus size={16} />
                  <span className="grow">Create your first pot</span>
                </button>
              )}
            </div>
          </section>

          {h && toPaisa(h.week.spent) > 0 && (
            <Link to="/summaries?period=week" className="plain-row week-row" aria-label="Spending this week">
              <span className="grow"><span className="muted">Spent this week</span>
                {(() => {
                  const top = h.week.by_label.find((x) => x.name !== 'No label');
                  return top && <span className="muted small"> · mostly <span className="swatch" style={{ background: top.color, width: 8, height: 8 }} /> {top.name}</span>;
                })()}</span>
              <span className="num">{pkr(h.week.spent)}</span>
              <ChevronRight size={16} className="muted" />
            </Link>
          )}
        </div>
      )}

      {sheet === 'account' && <AddAccountSheet onClose={() => setSheet(null)} />}
      {sheet === 'pot' && <NewPotSheet onClose={() => setSheet(null)} />}
      {sheet === 'move' && pots.data && <MoveMoneySheet pots={pots.data} onClose={() => setSheet(null)} />}
      {sheet === 'txn' && accounts.data && <AddTransactionSheet accounts={accounts.data} onClose={() => setSheet(null)} />}
      {(sheet === 'ask' || sheet === 'voice') && accounts.data && pots.data && <AskTallySheet accounts={accounts.data} pots={pots.data} voice={sheet === 'voice'} onClose={() => setSheet(null)} />}
      {sheet === 'aioptin' && <AiOptInSheet onClose={() => setSheet(null)} onOn={async () => { setUser(await api.updateMe({ llm_opt_in: true })); refresh('data'); setSheet('ask'); }} />}
      {sheet === 'cash' && accounts.data && pots.data && <QuickCashSheet accounts={accounts.data} pots={pots.data} onClose={() => setSheet(null)} onMore={() => setSheet('txn')} />}
      {sheet === 'income' && user && <IncomeDaySheet day={user.income_day} on={user.next_income_on ?? null} onClose={() => setSheet(null)} onSave={async (p) => { setUser(await api.updateMe(p)); setSheet(null); }} />}
    </div>
  );
}
