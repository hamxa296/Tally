import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeftRight, Check, ChevronRight, CircleHelp, Inbox, Landmark, Layers, Mail, Plus, Scale } from 'lucide-react';
import { api } from '../api/client';
import { useLoad } from '../lib/data';
import { pkr, toPaisa } from '../lib/money';
import { potColor, potSubtitle } from '../lib/pots';
import { useSession } from '../lib/session';
import { ErrorNote, Skeleton } from '../components/ui';
import { AddAccountSheet, AddTransactionSheet, MoveMoneySheet, NewPotSheet } from '../components/forms';

function greeting() {
  const h = Number(new Date().toLocaleString('en-US', { hour: 'numeric', hour12: false, timeZone: 'Asia/Karachi' }));
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

export default function Home() {
  const { user } = useSession();
  const s = useLoad(api.summary);
  const pots = useLoad(api.pots);
  const accounts = useLoad(api.accounts);
  const pending = useLoad(() => api.transactions('pending', 500));
  const fwd = useLoad(api.forwarding);
  const [sheet, setSheet] = useState<null | 'account' | 'pot' | 'move' | 'txn'>(null);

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
      {!loaded ? <Skeleton h={130} n={2} /> : (
        <div className="split">
          <div className="stack">
            <section className="card pad">
              <p className="muted small" style={{ margin: 0 }}>Free to spend</p>
              <div className="big" style={{ fontSize: 34 }}>{pkr(s.data!.available)}</div>
              <p className="muted small" style={{ margin: '2px 0 14px' }}>of {pkr(s.data!.combined_balance)} across {accounts.data!.length} account{accounts.data!.length === 1 ? '' : 's'}</p>
              <div className="grid cols-2" style={{ gridTemplateColumns: '1fr 1fr' }}>
                <div className="soft"><span className="small muted">Protected</span><div className="amt">{pkr(s.data!.reserved)}</div></div>
                <Link to="/review" className="warn"><span className="small muted">Waiting for a pot</span><div className="amt">{pending.data?.length ?? 0} transaction{pending.data?.length === 1 ? '' : 's'}</div></Link>
              </div>
            </section>

            {toReview > 0 && (
              <Link to="/review" className="card item" style={{ borderColor: 'var(--accent)' }}>
                <span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><Inbox size={19} /></span>
                <span className="grow"><b>{toReview} to review</b><div className="sub">Tell Tally which pot each one belongs to</div></span>
                <ChevronRight size={18} className="muted" />
              </Link>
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

            <section>
              <div className="row" style={{ margin: '14px 0 10px' }}>
                <h2 className="grow" style={{ margin: 0 }}>Your pots</h2>
                <Link to="/pots" className="small" style={{ color: 'var(--primary)', fontWeight: 600 }}>See all</Link>
              </div>
              <div className="card list">
                {(pots.data ?? []).filter((p) => !p.archived && (p.kind !== 'pending' || (pending.data?.length ?? 0) > 0)).map((p) => (
                  <Link key={p.id} to={p.kind === 'pending' ? '/review' : '/pots'} className="item">
                    <span className="pot-dot" style={{ background: potColor(p, pots.data), width: 34, height: 34 }} />
                    <span className="grow"><b>{p.name}</b><div className="sub">{potSubtitle(p)}</div></span>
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
            <div className="card list">
              <Link to="/afford" className="item"><span className="tile-icon"><CircleHelp size={19} /></span><span className="grow"><b>Can I afford it?</b><div className="sub">Check before you spend</div></span><ChevronRight size={18} className="muted" /></Link>
              <button className="item" onClick={() => setSheet('move')}><span className="tile-icon"><Layers size={19} /></span><span className="grow"><b>Move money</b><div className="sub">Between pots</div></span><ChevronRight size={18} className="muted" /></button>
              <button className="item" onClick={() => setSheet('txn')}><span className="tile-icon"><Plus size={19} /></span><span className="grow"><b>Add cash spending</b><div className="sub">Or anything the bank didn't email</div></span><ChevronRight size={18} className="muted" /></button>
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
    </div>
  );
}
