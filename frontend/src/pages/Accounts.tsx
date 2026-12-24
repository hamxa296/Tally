import { Select } from '../components/Select';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight, Download, Mail, Plus, Scale } from 'lucide-react';
import { api } from '../api/client';
import type { Account } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { relative } from '../lib/dates';
import { useFeatures } from '../lib/features';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { Avatar, ErrorNote, PageHead, Sheet, Skeleton, useToast } from '../components/ui';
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
      if (adjust) { refresh('data'); toast(`Recorded ${pkr(r.difference.replace('-', ''))} adjustment`); setCheck(null); setAmount(''); }
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  const diff = check ? toPaisa(check.difference) : 0;

  return (
    <div className="stack">
      <label className="field">Account
        <Select className="input" value={acct} onChange={(e) => { setAcct(+e.target.value); setCheck(null); }}>
          {accounts.map((x) => <option key={x.id} value={x.id}>{x.name}{x.identifier ? ` ..${x.identifier}` : ''} · Tally shows {pkr(x.balance)}</option>)}
        </Select>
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
  const accounts = useLoad(api.accounts, [], 'accounts');
  return (
    <div className="page">
      <PageHead back eyebrow="Make sure Tally matches your bank" title="Check balance" />
      {accounts.data ? <CheckBalance accounts={accounts.data.filter((a) => !a.archived)} /> : <Skeleton h={160} />}
    </div>
  );
}

/** Rename, fix the last digits alerts are matched on, or archive an empty account. */
function EditAccountSheet({ account, onClose }: { account: Account; onClose: () => void }) {
  const toast = useToast();
  const [name, setName] = useState(account.name);
  const [digits, setDigits] = useState(account.identifier ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  async function save(patch: { name?: string; identifier?: string; archived?: boolean }, msg: string) {
    setError(undefined);
    setBusy(true);
    try {
      await api.updateAccount(account.id, patch);
      refresh('data');
      toast(msg);
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet title={account.name} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void save({ name: name.trim(), identifier: digits.trim() }, 'Saved.'); }}>
        <label className="field">Name<input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required /></label>
        {account.kind !== 'cash' && (
          <label className="field">Last digits of the account
            <input className="input" inputMode="numeric" value={digits} maxLength={20} onChange={(e) => setDigits(e.target.value.replace(/\s/g, ''))} />
            <span className="tiny muted">Alerts are matched to this account by these digits.</span>
          </label>
        )}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || !name.trim()}>Save</button>
        <button type="button" className="btn ghost block" disabled={busy}
          onClick={() => void save({ archived: true }, `${account.name} archived.`)}>Archive account</button>
      </form>
    </Sheet>
  );
}

const SUB: Record<string, string> = { meezan: 'Meezan Bank', nayapay: 'NayaPay', askari: 'Askari Bank', hbl: 'HBL', easypaisa: 'Easypaisa', other: 'Bank' };

export default function Accounts() {
  const bank = useFeatures().has('bank');
  const accounts = useLoad(api.accounts, [], 'accounts');
  const fwd = useLoad(api.forwarding, [], 'forwarding', { on: ['forwarding'], skip: !bank });
  const [sheet, setSheet] = useState<null | 'add' | 'csv'>(null);
  const [editing, setEditing] = useState<Account | null>(null);
  const list = (accounts.data ?? []).filter((a) => !a.archived);
  const total = list.reduce((s, a) => s + toPaisa(a.balance), 0);
  const fwdOn = fwd.data?.status === 'active';

  return (
    <div className="page">
      <PageHead back="/more" eyebrow={accounts.data ? `${pkr((total / 100).toFixed(2))} across ${list.length} account${list.length === 1 ? '' : 's'}` : ' '} title="Accounts"
        actions={<>
          <Link to="/check-balance" className="btn"><Scale size={17} /> Check balance</Link>
          <button className="btn desktop-only" onClick={() => setSheet('csv')}><Download size={17} /> Import CSV</button>
          <button className="btn primary" onClick={() => setSheet('add')}><Plus size={17} /> Add account</button>
        </>} />
      <ErrorNote error={accounts.error} />
      {!accounts.data ? <Skeleton h={180} /> : (
        <div className="split">
          <div className="stack">
            <div className="card list">
              {list.map((a) => (
                <button key={a.id} className="item" onClick={() => setEditing(a)} aria-label={`${a.name} options`}>
                  <Avatar name={a.name} light />
                  <span className="grow"><b>{a.name}</b>
                    <div className="sub">{a.identifier ? `..${a.identifier} · ` : ''}{a.kind === 'cash' ? 'Added by hand' : a.institution ? SUB[a.institution] ?? 'Bank' : a.kind === 'wallet' ? 'Wallet' : 'Bank'}</div></span>
                  {bank && a.institution && a.institution !== 'other' && <span className={`pill ${fwdOn ? 'ok' : ''} desktop-only`}>{fwdOn ? 'Email alerts' : 'Alerts not set up'}</span>}
                  <span className="amt" style={toPaisa(a.balance) < 0 ? { color: 'var(--danger)' } : undefined}>{pkr(a.balance)}</span>
                </button>
              ))}
              {list.length === 0 && (
                <button className="item" onClick={() => setSheet('add')}>
                  <span className="tile-icon"><Plus size={18} /></span>
                  <span className="grow"><b>Add your first account</b><div className="sub">Meezan, NayaPay, Askari, HBL, Easypaisa or cash</div></span>
                </button>
              )}
            </div>

            <h2>{bank ? 'How money gets in' : 'Add many at once'}</h2>
            <div className="grid cols-2">
              {bank && <Link to="/settings/forwarding" className="card item">
                <span className="tile-icon"><Mail size={18} /></span>
                <span className="grow"><b>Bank alert emails</b><div className="sub">{fwdOn ? `Last alert ${relative(fwd.data?.last_alert_at)}` : 'Not set up yet'}</div></span>
                <span className={`pill ${fwdOn ? 'ok' : 'warn'}`}>{fwdOn ? 'Working' : 'Set up'}</span>
              </Link>}
              <button className="card item" onClick={() => setSheet('csv')}>
                <span className="tile-icon"><Download size={18} /></span>
                <span className="grow"><b>Import a statement</b><div className="sub">CSV from your bank, any time</div></span>
                <ChevronRight size={18} className="muted" />
              </button>
            </div>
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
      {editing && <EditAccountSheet account={editing} onClose={() => setEditing(null)} />}
    </div>
  );
}
