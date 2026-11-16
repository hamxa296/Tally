import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeftRight, CalendarClock, Check, Gauge, HandCoins, ChevronRight, CircleHelp, Inbox, Landmark, Layers, Mail, Plus, Scale } from 'lucide-react';
import { api } from '../api/client';
import { QuickCashSheet } from '../components/QuickCash';
import { MovesBanner } from '../components/Moves';
import { nextIncome, perDay, shortDate } from '../lib/allowance';
import { useLoad } from '../lib/data';
import { pkr, toPaisa } from '../lib/money';
import { potColor, potSubtitle, potLabel } from '../lib/pots';
import { useSession } from '../lib/session';
import { ErrorNote, Sheet, Skeleton } from '../components/ui';
import { dueLabel, todayISO } from './Plan';
import { AddAccountSheet, AddTransactionSheet, MoveMoneySheet, NewPotSheet } from '../components/forms';

const addDays = (n: number) => new Date(Date.now() + n * 86_400_000).toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' });

function greeting() {
  const h = Number(new Date().toLocaleString('en-US', { hour: 'numeric', hour12: false, timeZone: 'Asia/Karachi' }));
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

/** REQ-AFF-05: the day of the month the allowance or pay arrives. */
export function IncomeDaySheet({ day, onClose, onSave }: { day: number | null; onClose: () => void; onSave: (d: number) => Promise<void> }) {
  const [d, setD] = useState(day ?? 1);
  const [error, setError] = useState<unknown>();
  return (
    <Sheet title="When does your money arrive?" onClose={onClose}>
      <div className="stack">
        <p className="muted small" style={{ margin: 0 }}>The day your allowance or pay usually comes in. Tally spreads what is free to spend over the days until then.</p>
        <label className="field">Day of the month
          <select className="input" value={d} onChange={(e) => setD(+e.target.value)}>
            {Array.from({ length: 31 }, (_, k) => k + 1).map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <ErrorNote error={error} />
        <div className="row">
          {day != null && <button className="btn" onClick={() => onSave(0).catch(setError)}>Stop showing it</button>}
          <button className="btn primary grow" onClick={() => onSave(d).catch(setError)}>Save</button>
        </div>
      </div>
    </Sheet>
  );
}

export default function Home() {
  const { user, setUser } = useSession();
  const s = useLoad(api.summary);
  const pots = useLoad(api.pots);
  const accounts = useLoad(api.accounts);
  const pending = useLoad(() => api.transactions('pending', 500));
  const fwd = useLoad(api.forwarding);
  const limits = useLoad(api.limits);
  const bills = useLoad(() => api.commitments());
  const loans = useLoad(api.loans);
  const [sheet, setSheet] = useState<null | 'account' | 'pot' | 'move' | 'txn' | 'cash' | 'income'>(null);

  const first = user?.full_name?.split(' ')[0];
  const userPots = (pots.data ?? []).filter((p) => p.kind === 'user' && !p.archived);
  const toReview = (pending.data?.length ?? 0) + (s.data?.review_items ?? 0);
  const setup = [
    { done: (accounts.data?.length ?? 0) > 0, label: 'Add your bank accounts and cash', act: () => setSheet('account') },
    { done: userPots.length > 0, label: 'Create pots like Mess, Transport, Savings', act: () => setSheet('pot') },
    { done: fwd.data?.status === 'active', label: 'Forward bank alert emails to Tally', to: '/settings/forwarding' },
  ];
  const setupLeft = setup.filter((x) => !x.done).length;
  const loaded = s.data && pots.data && accounts.data;

  return (
    <div className="page">
      <header className="page-head">
        <div className="titles">
          <p className="eyebrow">{greeting()}{first ? `, ${first}` : ''}</p>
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
        <div className="split">
          <div className="stack">
            <section className="card pad" data-tour="home-balance">
              <p className="muted small" style={{ margin: 0 }}>Free to spend</p>
              <div className="big" style={{ fontSize: 34 }}>{pkr(s.data!.available)}</div>
              <p className="muted small" style={{ margin: '2px 0 14px' }}>of {pkr(s.data!.combined_balance)} across {accounts.data!.length} account{accounts.data!.length === 1 ? '' : 's'}</p>
              {(() => {
                // REQ-AFF-05: what that is per day until money next arrives.
                if (!user?.income_day) return <button className="small" style={{ all: 'unset', cursor: 'pointer', color: 'var(--primary)', fontSize: 13, display: 'block', marginBottom: 14, textDecoration: 'underline' }} onClick={() => setSheet('income')}>Set when your money arrives to see what you can spend per day</button>;
                const n = nextIncome(user.income_day);
                return (
                  <button aria-label="Daily amount" onClick={() => setSheet('income')} style={{ all: 'unset', cursor: 'pointer', display: 'block', boxSizing: 'border-box', width: '100%', marginBottom: 10, padding: '14px 16px', borderRadius: 'var(--radius)', background: 'var(--psoft)' }}>
                    <span className="small muted">Safe to spend each day</span>
                    <div className="amt">{pkr(perDay(toPaisa(s.data!.available), n.days))} a day</div>
                    <span className="tiny muted">for {n.days} day{n.days === 1 ? '' : 's'}, until your money arrives on {shortDate(n.date)}</span>
                  </button>
                );
              })()}
              <div className="grid cols-2" style={{ gridTemplateColumns: '1fr 1fr' }}>
                <div className="soft"><span className="small muted">Protected</span><div className="amt">{pkr(s.data!.reserved)}</div></div>
                <Link to="/review" className="warn"><span className="small muted">Waiting for a pot</span><div className="amt">{pending.data?.length ?? 0} transaction{pending.data?.length === 1 ? '' : 's'}</div></Link>
              </div>
            </section>

            <Link to="/loans" className="card pad" aria-label="Loans" data-tour="home-loans" style={{ display: 'block' }}>
              <div className="row" style={{ marginBottom: 10 }}>
                <span className="tile-icon"><HandCoins size={18} /></span>
                <b className="grow">Loans</b>
                <ChevronRight size={18} className="muted" />
              </div>
              <div className="grid cols-2" style={{ gridTemplateColumns: '1fr 1fr' }}>
                <div className="soft"><span className="small muted">You owe</span><div className="amt">{pkr(loans.data?.i_owe ?? '0')}</div></div>
                <div className="soft"><span className="small muted">To be returned to you</span><div className="amt in">{pkr(loans.data?.owed_to_me ?? '0')}</div></div>
              </div>
            </Link>

            {toReview > 0 && (
              <Link to="/review" className="card item" style={{ borderColor: 'var(--accent)' }}>
                <span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><Inbox size={19} /></span>
                <span className="grow"><b>{toReview} to review</b><div className="sub">Tell Tally which pot each one belongs to</div></span>
                <ChevronRight size={18} className="muted" />
              </Link>
            )}

            {(limits.data ?? []).filter((l) => l.level !== 'ok').map((l) => {
              const pot = pots.data?.find((p) => p.id === l.pot_id);
              const over = l.level === 'over';
              return (
                <Link key={l.id} to="/plan" className="card item" style={{ borderColor: over ? 'var(--danger)' : '#E8A33D' }}>
                  <span className="tile-icon" style={{ background: over ? 'var(--dsoft)' : 'var(--asoft)', color: over ? 'var(--danger)' : 'var(--accent)' }}><Gauge size={19} /></span>
                  <span className="grow"><b>{over ? 'Over' : `${Math.round(l.ratio * 100)}% of`} your {l.period === 'day' ? 'daily' : 'monthly'} {pot ? `${pot.name} ` : ''}limit</b>
                    <div className="sub">{pkr(l.spent)} of {pkr(l.limit)} {l.period === 'day' ? 'today' : 'this month'}</div></span>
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
                <div className="group-label">Get started · {3 - setupLeft} of 3 done</div>
                <div className="list">
                  {setup.map((x) => {
                    const inner = (<>
                      <span className={`step-num${x.done ? ' done' : ''}`}>{x.done ? <Check size={15} /> : null}</span>
                      <span className="grow" style={x.done ? { textDecoration: 'line-through', color: 'var(--muted)' } : undefined}>{x.label}</span>
                      {!x.done && <ChevronRight size={18} className="muted" />}
                    </>);
                    return x.to ? <Link key={x.label} to={x.to} className="item">{inner}</Link>
                      : <button key={x.label} className="item" onClick={x.act} disabled={x.done}>{inner}</button>;
                  })}
                </div>
              </section>
            )}

            <section data-tour="home-pots">
              <div className="row" style={{ margin: '14px 0 10px' }}>
                <h2 className="grow" style={{ margin: 0 }}>Your pots</h2>
                <Link to="/pots" className="small" style={{ color: 'var(--primary)', fontWeight: 600 }}>See all</Link>
              </div>
              <div className="card list">
                {(pots.data ?? []).filter((p) => !p.archived && (p.kind !== 'pending' || (pending.data?.length ?? 0) > 0)).map((p) => (
                  <Link key={p.id} to={p.kind === 'pending' ? '/review' : '/pots'} className="item">
                    <span className="pot-dot" style={{ background: potColor(p, pots.data), width: 34, height: 34 }} />
                    <span className="grow"><b>{potLabel(p)}</b><div className="sub">{potSubtitle(p)}</div></span>
                    {p.kind === 'pending'
                      ? <span className="pill warn">{pending.data?.length ?? 0} to review</span>
                      : <span className="amt" style={toPaisa(p.balance) < 0 ? { color: 'var(--danger)' } : undefined}>{pkr(p.balance)}</span>}
                  </Link>
                ))}
                {userPots.length === 0 && (
                  <button className="item" onClick={() => setSheet('pot')}>
                    <span className="tile-icon"><Plus size={18} /></span>
                    <span className="grow"><b>Create your first pot</b><div className="sub">Mess, Transport, Savings…</div></span>
                  </button>
                )}
              </div>
            </section>
          </div>

          <aside className="stack">
            <h2 className="mobile-only" style={{ marginBottom: 0 }}>Quick actions</h2>
            <div className="card list" data-tour="home-quick">
              <Link to="/afford" className="item"><span className="tile-icon"><CircleHelp size={19} /></span><span className="grow"><b>Can I afford it?</b><div className="sub">Check before you spend</div></span><ChevronRight size={18} className="muted" /></Link>
              <button className="item" onClick={() => setSheet('move')}><span className="tile-icon"><Layers size={19} /></span><span className="grow"><b>Move money</b><div className="sub">Between pots</div></span><ChevronRight size={18} className="muted" /></button>
              <button className="item" onClick={() => setSheet('cash')}><span className="tile-icon"><Plus size={19} /></span><span className="grow"><b>Add cash spending</b><div className="sub">Amount, then tap a pot</div></span><ChevronRight size={18} className="muted" /></button>
              <Link to="/check-balance" className="item"><span className="tile-icon"><Scale size={19} /></span><span className="grow"><b>Check a balance</b><div className="sub">Make Tally match your bank app</div></span><ChevronRight size={18} className="muted" /></Link>
              {fwd.data?.status !== 'active' && (
                <Link to="/settings/forwarding" className="item"><span className="tile-icon"><Mail size={19} /></span><span className="grow"><b>Email forwarding</b><div className="sub">Record bank alerts automatically</div></span><ChevronRight size={18} className="muted" /></Link>
              )}
              {accounts.data?.length === 0 && (
                <button className="item" onClick={() => setSheet('account')}><span className="tile-icon"><Landmark size={19} /></span><span className="grow"><b>Add an account</b></span><ChevronRight size={18} className="muted" /></button>
              )}
            </div>
          </aside>
        </div>
      )}

      {sheet === 'account' && <AddAccountSheet onClose={() => setSheet(null)} />}
      {sheet === 'pot' && <NewPotSheet onClose={() => setSheet(null)} />}
      {sheet === 'move' && pots.data && <MoveMoneySheet pots={pots.data} onClose={() => setSheet(null)} />}
      {sheet === 'txn' && accounts.data && <AddTransactionSheet accounts={accounts.data} onClose={() => setSheet(null)} />}
      {sheet === 'cash' && accounts.data && pots.data && <QuickCashSheet accounts={accounts.data} pots={pots.data} onClose={() => setSheet(null)} onMore={() => setSheet('txn')} />}
      {sheet === 'income' && user && <IncomeDaySheet day={user.income_day} onClose={() => setSheet(null)} onSave={async (d) => { setUser(await api.updateMe({ income_day: d })); setSheet(null); }} />}
    </div>
  );
}
