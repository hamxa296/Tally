import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight, Download, Mail, Plus, Scale } from 'lucide-react';
import { api } from '../api/client';
import type { Account } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { relative } from '../lib/dates';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { Avatar, ErrorNote, PageHead, Skeleton, useToast } from '../components/ui';
import { AddAccountSheet, ImportCsvSheet } from '../components/forms';
import type { Reconciliation } from '../api/types';

export function CheckBalance({ accounts, initial }: { accounts: Account[]; initial?: number }) {
  const toast = useToast();
  const [acct, setAcct] = useState(initial ?? accounts[0]?.id);
  const [amount, setAmount] = useState('');
  const [check, setCheck] = useState<Reconciliation | null>(null);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const a = accounts.find((x) => x.id === acct);
  if (!accounts.length) return <p className="muted">Add an account first.</p>;

  const run = async (adjust: boolean) => {
    const v = amount.trim() === '0' ? '0' : parseAmount(amount);
    if (v === null) { setError(new Error('Enter the balance your bank app shows.')); return; }
    setBusy(true); setError(undefined);
    try {
      const r = await api.reconcile(acct, v, adjust);
      setCheck(r);
      if (adjust) { refresh(); toast(`Recorded ${pkr(r.difference.replace('-', ''))} adjustment`); setCheck(null); setAmount(''); }
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  const diff = check ? toPaisa(check.difference) : 0;

  return (
    <div className="stack">
      <label className="field">Account
        <select className="input" value={acct} onChange={(e) => { setAcct(+e.target.value); setCheck(null); }}>
          {accounts.map((x) => <option key={x.id} value={x.id}>{x.name}{x.identifier ? ` ..${x.identifier}` : ''} · Tally shows {pkr(x.balance)}</option>)}
        </select>
      </label>
      <label className="field">What does your bank app show?
        <input className="input money" inputMode="decimal" value={amount} placeholder="PKR 0" onChange={(e) => { setAmount(e.target.value); setCheck(null); }} />
      </label>
      {!check && <button className="btn primary block" disabled={busy || !amount} onClick={() => run(false)}>Compare</button>}
      {check && (
        <>
          <div className="card pad stack" style={{ gap: 6, background: 'var(--bg)' }}>
            <div className="row small"><span className="grow muted">Tally shows</span><b>{pkr(check.recorded_balance)}</b></div>
            <div className="row small"><span className="grow muted">Bank app shows</span><b>{pkr(check.confirmed_balance)}</b></div>
            <div className="row" style={{ borderTop: '1px solid var(--line)', paddingTop: 10, marginTop: 4 }}>
              <b className="grow">Difference</b>
              {diff === 0 ? <span className="pill ok">They match</span>
                : <span className="pill bad">{pkr(check.difference.replace('-', ''))} {diff < 0 ? 'less' : 'more'} in bank</span>}
            </div>
            {diff !== 0 && <p className="tiny muted" style={{ margin: 0 }}>Usually a bank fee or a cash spend that wasn’t logged.</p>}
          </div>
          {diff === 0 ? <div className="alert info">All good. {a?.name} is in sync.</div> : (
            <>
              <button className="btn primary block" disabled={busy} onClick={() => run(true)}>Record {pkr(check.difference.replace('-', ''))} adjustment</button>
              <Link to="/transactions" className="btn block">Look into it first</Link>
            </>
          )}
        </>
      )}
      <ErrorNote error={error} />
    </div>
  );
}

export function CheckBalancePage() {
  const accounts = useLoad(api.accounts);
  return (
    <div className="page" style={{ maxWidth: 560 }}>
      <PageHead back eyebrow="Make sure Tally matches your bank" title="Check balance" />
      {accounts.data ? <CheckBalance accounts={accounts.data.filter((a) => !a.archived)} /> : <Skeleton h={160} />}
    </div>
  );
}

const SUB: Record<string, string> = { meezan: 'Meezan Bank', nayapay: 'NayaPay', askari: 'Askari Bank', other: 'Bank' };

export default function Accounts() {
  const accounts = useLoad(api.accounts);
  const fwd = useLoad(api.forwarding);
  const [sheet, setSheet] = useState<null | 'add' | 'csv'>(null);
  const list = (accounts.data ?? []).filter((a) => !a.archived);
  const total = list.reduce((s, a) => s + toPaisa(a.balance), 0);
  const fwdOn = fwd.data?.status === 'active';

  return (
    <div className="page">
      <PageHead eyebrow={accounts.data ? `${pkr((total / 100).toFixed(2))} across ${list.length} account${list.length === 1 ? '' : 's'}` : ' '} title="Accounts"
        actions={<>
          <button className="btn desktop-only" onClick={() => setSheet('csv')}><Download size={17} /> Import CSV</button>
          <button className="btn primary" onClick={() => setSheet('add')}><Plus size={17} /> Add account</button>
        </>} />
      <ErrorNote error={accounts.error} />
      {!accounts.data ? <Skeleton h={180} /> : (
        <div className="split">
          <div className="stack">
            <div className="card list">
              {list.map((a) => (
                <div key={a.id} className="item">
                  <Avatar name={a.name} light />
                  <span className="grow"><b>{a.name}</b>
                    <div className="sub">{a.identifier ? `..${a.identifier} · ` : ''}{a.kind === 'cash' ? 'Added by hand' : SUB[a.institution ?? 'other'] ?? 'Bank'}</div></span>
                  {a.institution && a.institution !== 'other' && <span className={`pill ${fwdOn ? 'ok' : ''} desktop-only`}>{fwdOn ? 'Email alerts' : 'Alerts not set up'}</span>}
                  <span className="amt" style={toPaisa(a.balance) < 0 ? { color: 'var(--danger)' } : undefined}>{pkr(a.balance)}</span>
                </div>
              ))}
              {list.length === 0 && (
                <button className="item" onClick={() => setSheet('add')}>
                  <span className="tile-icon"><Plus size={18} /></span>
                  <span className="grow"><b>Add your first account</b><div className="sub">Meezan, NayaPay, Askari or cash</div></span>
                </button>
              )}
            </div>

            <h2>How money gets in</h2>
            <div className="grid cols-2">
              <Link to="/settings/forwarding" className="card item">
                <span className="tile-icon"><Mail size={18} /></span>
                <span className="grow"><b>Bank alert emails</b><div className="sub">{fwdOn ? `Last alert ${relative(fwd.data?.last_alert_at)}` : 'Not set up yet'}</div></span>
                <span className={`pill ${fwdOn ? 'ok' : 'warn'}`}>{fwdOn ? 'Working' : 'Set up'}</span>
              </Link>
              <button className="card item" onClick={() => setSheet('csv')}>
                <span className="tile-icon"><Download size={18} /></span>
                <span className="grow"><b>Import a statement</b><div className="sub">CSV from your bank, any time</div></span>
                <ChevronRight size={18} className="muted" />
              </button>
            </div>
            <Link to="/check-balance" className="btn block mobile-only"><Scale size={17} /> Check a balance</Link>
          </div>
          <aside className="card pad desktop-only">
            <h3 style={{ fontSize: 18 }}>Check balance</h3>
            <p className="small muted" style={{ margin: '2px 0 14px' }}>Make sure Tally matches your bank app</p>
            <CheckBalance accounts={list} />
          </aside>
        </div>
      )}
      {sheet === 'add' && <AddAccountSheet onClose={() => setSheet(null)} />}
      {sheet === 'csv' && <ImportCsvSheet onClose={() => setSheet(null)} />}
    </div>
  );
}
