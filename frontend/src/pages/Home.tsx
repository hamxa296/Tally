import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowLeftRight, CalendarClock, Gauge, HandCoins, ChevronRight, Inbox, Layers, Mic, Plus } from 'lucide-react';
import { api } from '../api/client';
import { QuickCashSheet } from '../components/QuickCash';
import { AskTallySheet } from '../components/AskTally';
import { MovesBanner } from '../components/Moves';
import { nextIncomeFor, perDay, shortDate } from '../lib/allowance';
import { useHome } from '../lib/home';
import { refresh } from '../lib/data';
import type { HomeData } from '../api/types';
import { pkr, toPaisa } from '../lib/money';
import { potColor, potLabel } from '../lib/pots';
import { useSession } from '../lib/session';
import { ErrorNote, Sheet, Skeleton } from '../components/ui';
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

function WeekCard({ w }: { w: HomeData['week'] }) {
  const spent = toPaisa(w.spent);
  const before = toPaisa(w.previous);
  const change = before && spent ? Math.round(((spent - before) / before) * 100) : null;
  return (
    <Link to="/summaries?period=week" className="card pad stack week-card" aria-label="Spending this week" style={{ gap: 8 }}>
      <div className="row">
        <span className="grow"><span className="small muted">Spent this week</span>
          <div className="amt" style={{ fontSize: 22 }}>{pkr(w.spent)}</div></span>
        {change !== null && Math.abs(change) >= 1 && <span className={`tiny change ${change > 0 ? 'up' : 'down'}`}>{change > 0 ? '▲' : '▼'} {Math.abs(change)}% vs last week</span>}
        <ChevronRight size={18} className="muted" />
      </div>
      {w.by_label.length > 0 && (
        <>
          <div className="stackbar" aria-hidden>{w.by_label.map((x) => <span key={x.name} style={{ flex: toPaisa(x.amount), background: x.color }} />)}</div>
          <div className="week-labels">
            {w.by_label.slice(0, 3).map((x) => <span key={x.name}><span className="swatch" style={{ background: x.color }} />{x.name} <b>{pkr(x.amount)}</b></span>)}
          </div>
        </>
      )}
    </Link>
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
  const loans = { data: h?.loans };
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

  return (
    <div className="page">
      <header className="page-head">
        <div className="titles">
          <h1>Home</h1>
        </div>
        <div className="head-actions desktop-only">
          <button className="btn" onClick={() => setSheet('txn')}><Plus size={17} /> Add transaction</button>
          <button className="btn primary" onClick={() => setSheet('move')}><ArrowLeftRight size={17} /> Move money</button>
        </div>
      </header>

      <ErrorNote error={s.error} />
      <MovesBanner />
      {!loaded ? <Skeleton h={130} n={2} /> : (
        <div className="home-col">
          <div className="stack">
            <section className="card pad" data-tour="home-balance">
              <p className="muted small" style={{ margin: 0 }}>Free to spend</p>
              <div className="big" style={{ fontSize: 34 }}>{pkr(s.data!.available)}</div>
              {/* Only worth a line when something is held back; otherwise it repeats the number above. */}
              {toPaisa(s.data!.reserved) > 0
                ? <p className="muted small" style={{ margin: '2px 0 10px' }}>of {pkr(s.data!.combined_balance)} · {pkr(s.data!.reserved)} protected</p>
                : <div style={{ height: 10 }} />}
              {toPaisa(s.data!.unsorted_out ?? '0') > 0 && (
                // Unsorted payments are already taken off the figure above; say how much, and where to sort them.
                <Link to="/review" className="unsorted-note small">
                  <span className="grow">{pkr(s.data!.unsorted_out!)} spent, not sorted yet</span>
                  <ChevronRight size={16} />
                </Link>
              )}
              {(() => {
                // REQ-AFF-05: what that is per day until money next arrives.
                const n = user ? nextIncomeFor(user) : null;
                if (!n) return <button className="chip" onClick={() => setSheet('income')} aria-label="Set when your money arrives">Set payday for a daily amount</button>;
                return (
                  <button aria-label="Daily amount" onClick={() => setSheet('income')} style={{ all: 'unset', cursor: 'pointer', display: 'block', boxSizing: 'border-box', width: '100%', padding: '12px 14px', borderRadius: 'var(--radius)', background: 'var(--psoft)' }}>
                    <div className="amt">{pkr(perDay(toPaisa(s.data!.available), n.days))} a day</div>
                    <span className="tiny muted">{n.days} day{n.days === 1 ? '' : 's'} until money comes ({shortDate(n.date)})</span>
                  </button>
                );
              })()}
            </section>

            {ai.data?.available && (
              <div className="ask-bar">
                {/* New accounts have AI help off. The bar still shows; the first tap asks for the opt-in. */}
                <button className="ask-bar-text" onClick={() => setSheet(ai.data!.allowed ? 'ask' : 'aioptin')} aria-label="Ask Tally">Ask Tally or tell it what you spent</button>
                <button className="ask-bar-mic" onClick={() => setSheet(ai.data!.allowed ? 'voice' : 'aioptin')} aria-label="Speak to Tally"><Mic size={18} /></button>
              </div>
            )}

            <div className="quick-grid two" data-tour="home-quick">
              <button onClick={() => setSheet('cash')} aria-label="Add cash spending"><span className="tile-icon"><Plus size={19} /></span>Cash spending</button>
              <button onClick={() => setSheet('move')} aria-label="Move money"><span className="tile-icon"><Layers size={19} /></span>Move money</button>
            </div>

            {h && <WeekCard w={h.week} />}

            {toReview > 0 && (
              <Link to="/review" className="card item" style={{ borderColor: 'var(--accent)' }}>
                <span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><Inbox size={19} /></span>
                <b className="grow">{toReview} to review</b>
                <ChevronRight size={18} className="muted" />
              </Link>
            )}

            {(() => {
              const net = toPaisa(loans.data?.owed_to_me ?? '0') - toPaisa(loans.data?.i_owe ?? '0');
              return (
                <Link to="/loans" className="card item" aria-label="Loans" data-tour="home-loans">
                  <span className="tile-icon"><HandCoins size={18} /></span>
                  <b className="grow">Loans</b>
                  <span className={`amt${net > 0 ? ' in' : ''}`}>{net === 0 ? 'Settled' : net > 0 ? `Owed ${pkr((net / 100).toFixed(2))}` : `You owe ${pkr((-net / 100).toFixed(2))}`}</span>
                  <ChevronRight size={18} className="muted" />
                </Link>
              );
            })()}

            {(limits.data ?? []).filter((l) => l.level !== 'ok').map((l) => {
              const pot = pots.data?.find((p) => p.id === l.pot_id);
              const over = l.level === 'over';
              return (
                <Link key={l.id} to="/plan" className="card item" style={{ borderColor: over ? 'var(--danger)' : '#E8A33D' }}>
                  <span className="tile-icon" style={{ background: over ? 'var(--dsoft)' : 'var(--asoft)', color: over ? 'var(--danger)' : 'var(--accent)' }}><Gauge size={19} /></span>
                  <span className="grow"><b>{over ? 'Over' : `${Math.round(l.ratio * 100)}% of`} your {l.period === 'day' ? 'daily' : 'monthly'} {pot ? `${pot.name} ` : ''}limit</b>
                    <div className="sub">{pkr(l.spent)} of {pkr(l.limit)}</div></span>
                  <ChevronRight size={18} className="muted" />
                </Link>
              );
            })}

            {(bills.data ?? []).filter((c) => c.due_date <= addDays(7)).length > 0 && (
              <section className="card">
                <div className="group-label">Bills due this week</div>
                <div className="list">
                  {bills.data!.filter((c) => c.due_date <= addDays(7)).map((c) => (
                    <Link key={c.id} to="/plan" className="item">
                      <span className="tile-icon"><CalendarClock size={18} /></span>
                      <span className="grow"><b>{c.name}</b><div className="sub" style={c.due_date < todayISO() ? { color: 'var(--danger)' } : undefined}>{dueLabel(c.due_date)}</div></span>
                      <span className="amt">{pkr(c.amount)}</span>
                    </Link>
                  ))}
                </div>
              </section>
            )}

            {setupLeft > 0 && (
              <section className="card">
                <div className="group-label">Finish setting up</div>
                <div className="list">
                  {setup.filter((x) => !x.done).map((x) => {
                    const inner = (<><span className="grow">{x.label}</span><ChevronRight size={18} className="muted" /></>);
                    return x.to ? <Link key={x.label} to={x.to} className="item">{inner}</Link>
                      : <button key={x.label} className="item" onClick={x.act}>{inner}</button>;
                  })}
                </div>
              </section>
            )}

            <section data-tour="home-pots">
              <div className="row" style={{ margin: '6px 0 8px' }}>
                <h2 className="grow" style={{ margin: 0 }}>Pots</h2>
                <Link to="/pots" className="small" style={{ color: 'var(--primary)', fontWeight: 600 }}>See all</Link>
              </div>
              <div className="card list">
                {(pots.data ?? []).filter((p) => !p.archived && p.kind !== 'pending').map((p) => (
                  <Link key={p.id} to="/pots" className="item">
                    <span className="pot-dot" style={{ background: potColor(p, pots.data), width: 28, height: 28 }} />
                    <b className="grow">{potLabel(p)}</b>
                    <span className="amt" style={toPaisa(p.balance) < 0 ? { color: 'var(--danger)' } : undefined}>{pkr(p.balance)}</span>
                  </Link>
                ))}
                {userPots.length === 0 && (
                  <button className="item" onClick={() => setSheet('pot')}>
                    <span className="tile-icon"><Plus size={18} /></span>
                    <b className="grow">Create your first pot</b>
                  </button>
                )}
              </div>
            </section>
          </div>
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
