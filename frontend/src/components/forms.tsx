import { Select } from './Select';
import { LabelPicker } from './Labels';
import { useState, type FormEvent, useEffect } from 'react';
import { potColor, potLabel } from '../lib/pots';
import { useFeatures } from '../lib/features';
import { Lock } from 'lucide-react';
import { api, ApiError } from '../api/client';
import type { Account, Pot } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { nowLocalInput } from '../lib/dates';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { ErrorNote, InfoTip, Sheet, Slider, SwipeConfirm, useToast } from './ui';

function useSubmit(onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const run = async (e: FormEvent | null, fn: () => Promise<unknown>) => {
    e?.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      await fn();
      refresh('data');
      onDone();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, setError, run };
}

const BANKS = [
  { v: 'meezan', label: 'Meezan Bank', kind: 'bank' },
  { v: 'nayapay', label: 'NayaPay', kind: 'wallet' },
  { v: 'askari', label: 'Askari Bank', kind: 'bank' },
  { v: 'hbl', label: 'HBL', kind: 'bank' },
  { v: 'easypaisa', label: 'Easypaisa', kind: 'wallet' },
  { v: 'other', label: 'Other bank or wallet', kind: 'bank' },
  { v: 'cash', label: 'Cash', kind: 'cash' },
] as const;

export function AddAccountSheet({ onClose }: { onClose: () => void }) {
  const { has } = useFeatures();
  const toast = useToast();
  const [bank, setBank] = useState<(typeof BANKS)[number]['v']>('meezan');
  const [name, setName] = useState('');
  const [digits, setDigits] = useState('');
  const [balance, setBalance] = useState('');
  const { busy, error, setError, run } = useSubmit(() => { toast('Account added'); onClose(); });
  const meta = BANKS.find((b) => b.v === bank)!;

  return (
    <Sheet title="Add account" onClose={onClose}>
      <form className="stack" onSubmit={(e) => {
        const ob = balance.trim() === '' ? '0' : balance.trim() === '0' ? '0' : parseAmount(balance);
        if (ob === null) { e.preventDefault(); setError(new Error('Enter the balance as a number, like 30,100.')); return; }
        if (bank !== 'cash' && digits && !/^\d{3,6}$/.test(digits)) { e.preventDefault(); setError(new Error('Use only the last 3 to 6 digits of the account.')); return; }
        run(e, () => api.createAccount({
          name: name.trim() || meta.label, kind: meta.kind, opening_balance: ob,
          identifier: bank === 'cash' ? null : digits || null,
          institution: bank === 'cash' ? null : bank,
        }));
      }}>
        <div className="chips" role="radiogroup" aria-label="Bank">
          {BANKS.map((b) => (
            <button type="button" key={b.v} role="radio" aria-checked={bank === b.v} className={`chip${bank === b.v ? ' on' : ''}`} onClick={() => setBank(b.v)}>{b.label}</button>
          ))}
        </div>
        <label className="field">Name<input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={meta.label} maxLength={80} /></label>
        {bank !== 'cash' && (
          <label className="field">Last 4 digits of the account
            <input className="input" inputMode="numeric" value={digits} onChange={(e) => setDigits(e.target.value.replace(/\D/g, '').slice(0, 6))} placeholder="1234" />
            <span className="tiny">{has('bank') ? 'Matches bank alerts to this account. Never' : 'Optional, to tell your accounts apart. Never'} enter the full number.</span>
          </label>
        )}
        <label className="field">Balance right now (PKR)<input className="input" inputMode="decimal" value={balance} onChange={(e) => setBalance(e.target.value)} placeholder="0" /></label>
        {has('pots') && <p className="small muted" style={{ margin: 0 }}>This money starts as <b>not in a pot yet</b>. Move it into pots to give it a job.</p>}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy}>Add account</button>
      </form>
    </Sheet>
  );
}

export function HomeAccountField({ value, onChange }: { value: number | null; onChange: (v: number | null) => void }) {
  const accounts = useLoad(api.accounts, [], 'accounts');
  const list = (accounts.data ?? []).filter((a) => !a.archived);
  // REQ-LED-14: with one account a pot is kept there; with several the user chooses.
  useEffect(() => { if (value == null && list.length === 1) onChange(list[0].id); }, [value, list.length]); // eslint-disable-line react-hooks/exhaustive-deps
  if (list.length <= 1) return null;
  return (
    <label className="field">Kept in
      <Select className="input" required value={value ?? ''} onChange={(e) => onChange(e.target.value ? +e.target.value : null)}>
        <option value="" disabled>Choose an account</option>
        {list.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
      </Select>
      
    </label>
  );
}

export function NewPotSheet({ onClose, accountId = null }: { onClose: () => void; accountId?: number | null }) {
  const toast = useToast();
  const [name, setName] = useState('');
  const [prot, setProt] = useState(false);
  const [home, setHome] = useState<number | null>(accountId);
  const { busy, error, run } = useSubmit(() => { toast(`Pot "${name.trim()}" created`); onClose(); });
  return (
    <Sheet title="New pot" onClose={onClose}>
      <form className="stack" onSubmit={(e) => run(e, () => api.createPot(name.trim(), prot, home))}>
        <label className="field">Name<input className="input" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Mess, Transport, Eid…" maxLength={80} /></label>
        <HomeAccountField value={home} onChange={setHome} />
        <label className="check">
          <input type="checkbox" checked={prot} onChange={(e) => setProt(e.target.checked)} />
          <span>Protected<InfoTip>Tally asks you to confirm before money leaves it. Good for savings.</InfoTip></span>
        </label>
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || !name.trim() || home == null}>Create pot</button>
      </form>
    </Sheet>
  );
}

export function MoveMoneySheet({ pots, from, to, amount: startAmount, note, onClose }: {
  pots: Pot[]; from?: number; to?: number; amount?: string; note?: string; onClose: () => void;
}) {
  const toast = useToast();
  const movable = pots.filter((p) => p.kind !== 'pending' && !p.archived);
  const unalloc = movable.find((p) => p.kind === 'unallocated');
  const [src, setSrc] = useState<number>(from ?? unalloc?.id ?? movable[0]?.id);
  const [dst, setDst] = useState<number>(to ?? movable.find((p) => p.id !== (from ?? unalloc?.id))?.id ?? movable[0]?.id);
  const [amount, setAmount] = useState(startAmount ?? '');
  const [confirm, setConfirm] = useState<string | null>(null);
  const { busy, error, setError, run } = useSubmit(() => { toast('Money moved'); onClose(); });
  useEffect(() => { if (dst === src) { const next = movable.find((p) => p.id !== src); if (next) setDst(next.id); } }, [src, dst, movable]);
  const source = movable.find((p) => p.id === src);
  const target = movable.find((p) => p.id === dst);
  const tooMuch = !!source && toPaisa(source.balance) < toPaisa(parseAmount(amount) ?? '0');

  const submit = (e: FormEvent, confirmed = false) => {
    e.preventDefault();
    const a = parseAmount(amount);
    if (!a) { setError(new Error('Enter an amount greater than zero.')); return; }
    if (src === dst) { setError(new Error('Choose two different pots.')); return; }
    run(null, async () => {
      try {
        await api.reallocate(src, dst, a, confirmed);
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          const left = (err.data as { balance_after_paisa?: number })?.balance_after_paisa;
          setConfirm(`${potLabel(source)} is protected.${left !== undefined ? ` It will have ${pkr((left / 100).toFixed(2))} left.` : ''}`);
          throw new Error('Confirm to move money out of a protected pot.');
        }
        throw err;
      }
    });
  };

  // Pots as tiles, not dropdowns: on a phone a dropdown opens the system picker under the keyboard.
  const tiles = (value: number, set: (id: number) => void, other: number, label: string) => (
    <div role="radiogroup" aria-label={label} className="quick-pots">
      {movable.map((p) => (
        <button key={p.id} type="button" role="radio" aria-checked={value === p.id} disabled={p.id === other}
          className={`quick-pot${value === p.id ? ' picked' : ''}`} onClick={() => { set(p.id); setConfirm(null); }}>
          <span className="swatch" style={{ background: potColor(p, pots) }} />
          <span className="grow" style={{ minWidth: 0 }}>
            <span className="ellipsis" style={{ display: 'block' }}>{potLabel(p)}</span>
            <span className="tiny muted" style={{ fontWeight: 400 }}>{pkr(p.balance)}</span>
          </span>
          {p.protected && <Lock size={13} aria-label="Protected" />}
        </button>
      ))}
    </div>
  );

  return (
    <Sheet title="Move money" onClose={onClose}>
      <form className="stack" onSubmit={(e) => submit(e, !!confirm)}>
        {note && <p className="small muted" style={{ margin: 0 }}>{note}</p>}
        <label className="field">How much?
          <input className="input money" inputMode="decimal" enterKeyHint="done" value={amount} placeholder="PKR 0"
            onChange={(e) => { setAmount(e.target.value); setConfirm(null); }} />
        </label>
        {source && toPaisa(source.balance) > 0 && (() => {
          const max = Math.floor(toPaisa(source.balance) / 100);
          const step = max > 20000 ? 500 : max > 2000 ? 50 : max > 200 ? 10 : 1;
          return (
            <div className="stack" style={{ gap: 6 }}>
              <Slider label="Amount slider" max={max} step={step} value={Math.floor(toPaisa(parseAmount(amount) ?? '0') / 100)}
                onChange={(v) => { setAmount(v >= max ? source.balance : String(v)); setConfirm(null); }} />
              <div className="slider-row"><span>PKR 0</span><button type="button" className="chip" onClick={() => setAmount(source.balance)}>All of it · {pkr(source.balance)}</button></div>
            </div>
          );
        })()}
        <div className="field">From{tiles(src, setSrc, -1, 'From')}</div>
        <div className="field">To{tiles(dst, setDst, src, 'To')}</div>
        {tooMuch && <div className="alert info">{potLabel(source)} has {pkr(source!.balance)}.</div>}
        {!tooMuch && source && target && source.account_id != null && target.account_id != null && source.account_id !== target.account_id && (
          <div className="alert info">Different accounts: Tally will remind you to move the money across.</div>
        )}
        {confirm ? <div className="warn small">{confirm}</div> : <ErrorNote error={error} />}
        <SwipeConfirm type="submit" disabled={busy || tooMuch || src === dst}>{confirm ? 'Yes, move it' : 'Move money'}</SwipeConfirm>
      </form>
    </Sheet>
  );
}

export function AddTransactionSheet({ accounts, onClose }: { accounts: Account[]; onClose: () => void }) {
  const toast = useToast();
  const active = accounts.filter((a) => !a.archived);
  const [acct, setAcct] = useState(active.find((a) => a.kind === 'cash')?.id ?? active[0]?.id);
  const [dir, setDir] = useState<'debit' | 'credit'>('debit');
  const [amount, setAmount] = useState('');
  const [who, setWho] = useState('');
  const [label, setLabel] = useState<number | null>(null);
  const [when, setWhen] = useState(nowLocalInput());
  const withPots = useFeatures().has('pots');
  const { busy, error, setError, run } = useSubmit(() => onClose());

  if (!active.length) {
    return <Sheet title="Add transaction" onClose={onClose}><p className="muted">Add an account first (Cash works for cash spending).</p></Sheet>;
  }
  return (
    <Sheet title="Add transaction" onClose={onClose}>
      <form className="stack" onSubmit={(e) => {
        const a = parseAmount(amount);
        if (!a) { e.preventDefault(); setError(new Error('Enter an amount greater than zero.')); return; }
        run(e, async () => {
          const r = await api.addTransaction({ account_id: acct, amount: a, direction: dir, occurred_at: `${when}:00+05:00`, counterparty: who.trim() || undefined, label_id: dir === 'debit' ? label : null });
          toast(r.duplicate ? 'Already recorded, so nothing was added.' : r.transaction.status === 'assigned' ? 'Added and sorted by a rule.' : withPots ? 'Added. Give it a pot in Review.' : 'Added');
          // Without pots there is nothing left to ask, so it doesn't wait in Review.
          if (!withPots && !r.duplicate && r.transaction.status === 'pending') await api.assign(r.transaction.id, dir === 'debit' ? 'purchase' : 'income', null);
        });
      }}>
        <div className="chips">
          <button type="button" className={`chip${dir === 'debit' ? ' on' : ''}`} onClick={() => setDir('debit')}>Money out</button>
          <button type="button" className={`chip${dir === 'credit' ? ' on' : ''}`} onClick={() => setDir('credit')}>Money in</button>
        </div>
        <label className="field">Amount<input className="input money" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="PKR 0" /></label>
        <label className="field">{dir === 'debit' ? 'Paid to' : 'Received from'}<input className="input" value={who} onChange={(e) => setWho(e.target.value)} placeholder="Chai and samosa" maxLength={200} /></label>
        <label className="field">Account
          <Select className="input" value={acct} onChange={(e) => setAcct(+e.target.value)}>
            {active.map((a) => <option key={a.id} value={a.id}>{a.name}{a.identifier ? ` ..${a.identifier}` : ''}</option>)}
          </Select>
        </label>
        <label className="field">When<input className="input" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></label>
        {dir === 'debit' && <LabelPicker value={label} onChange={setLabel} title="Label (optional)" />}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy}>Add</button>
      </form>
    </Sheet>
  );
}

export function ImportCsvSheet({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const [text, setText] = useState('');
  const { busy, error, run } = useSubmit(() => {});
  const [result, setResult] = useState<string | null>(null);
  return (
    <Sheet title="Import a statement" onClose={onClose}>
      <div className="stack">
        <p className="small muted" style={{ margin: 0 }}>
          CSV with the header <code className="mono">date,amount,direction,account,counterparty,reference</code>. Direction is debit or credit; account is the last digits.
          Duplicates are skipped automatically.
        </p>
        <label className="btn block" style={{ cursor: 'pointer' }}>
          Choose a .csv file
          <input type="file" accept=".csv,text/csv" className="sr-only" onChange={async (e) => {
            const f = e.target.files?.[0];
            if (f) setText(await f.text());
          }} />
        </label>
        <textarea className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder={'date,amount,direction,account,counterparty,reference\n2026-11-10T13:05:00,450,debit,1234,Cafe,FT001'} aria-label="CSV text" />
        <ErrorNote error={error} />
        {result && <div className="alert info">{result}</div>}
        <button className="btn primary block" disabled={busy || !text.trim()} onClick={() => run(null, async () => {
          const r = await api.importCsv(text);
          const msg = `${r.posted} added, ${r.duplicates} duplicates skipped, ${r.sent_to_review} sent to review`;
          setResult(msg);
          toast(msg);
        })}>Import</button>
      </div>
    </Sheet>
  );
}
