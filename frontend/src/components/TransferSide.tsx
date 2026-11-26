import { Select } from './Select';
import { useState } from 'react';
import { ArrowLeftRight, Check } from 'lucide-react';
import { api } from '../api/client';
import type { Account, Transaction } from '../api/types';
import { refresh } from '../lib/data';
import { dayLabel, time } from '../lib/dates';
import { pkr } from '../lib/money';
import { ErrorNote, useToast } from './ui';

/** REQ-CPY-09: a transfer between your own accounts always has both sides. */
export function OtherAccountField({ t, accounts, value, onChange }: { t: Transaction; accounts: Account[]; value: number | null; onChange: (v: number | null) => void }) {
  const out = t.direction === 'debit';
  const others = accounts.filter((a) => a.id !== t.account_id && !a.archived);
  return (
    <div className="stack" style={{ gap: 8 }}>
      <label className="field">{out ? 'Which account did it go to?' : 'Which account did it come from?'}
        <Select className="input" value={value ?? ''} onChange={(e) => onChange(e.target.value ? +e.target.value : null)}>
          <option value="">Choose account</option>
          {others.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </Select>
      </label>
      <div className="soft small">
        Tally links the matching {out ? 'money in' : 'money out'} on that account, or adds it if that bank sent no alert.
        If the alert turns up later it’s matched, not counted twice. Expecting the alert? Leave this here and it links by itself.
      </div>
    </div>
  );
}

/** An own transfer recorded with only one side: money left (or arrived) and Tally never saw where. */
export function MissingSideCard({ t, accounts }: { t: Transaction; accounts: Account[] }) {
  const toast = useToast();
  const out = t.direction === 'debit';
  const here = accounts.find((a) => a.id === t.account_id);
  const [other, setOther] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setBusy(true); setError(undefined);
    try { await fn(); refresh('data'); toast(msg); } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <article className="card pad stack" aria-label={`Transfer missing its other side: ${pkr(t.amount)}`}>
      <div className="row">
        <span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><ArrowLeftRight size={18} /></span>
        <div className="grow">
          <b>Transfer missing its other side</b>
          <div className="small muted">{out ? 'Left' : 'Arrived in'} {here?.name ?? 'an account'} · {dayLabel(t.occurred_at)}, {time(t.occurred_at)}</div>
        </div>
        <div className="amt" style={{ fontSize: 18 }}>{pkr(t.amount)}</div>
      </div>
      <OtherAccountField t={t} accounts={accounts} value={other} onChange={setOther} />
      <ErrorNote error={error} />
      <div className="row wrap" style={{ gap: 8 }}>
        <button className="btn primary grow" disabled={busy || other == null}
          onClick={() => run(() => api.sortAsTransfer(t.id, other), 'Transfer completed')}><Check size={17} /> Complete transfer</button>
        <button className="btn" disabled={busy} onClick={() => run(() => api.unassign(t.id), 'Moved back to Review')}>It wasn’t a transfer</button>
      </div>
    </article>
  );
}
