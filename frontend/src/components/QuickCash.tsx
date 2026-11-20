import { useMemo, useState } from 'react';
import { Lock } from 'lucide-react';
import { api } from '../api/client';
import type { Account, Pot } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { potColor } from '../lib/pots';
import { ErrorNote, Sheet, useToast } from './ui';
import { LabelPicker } from './Labels';

/** REQ-LED-13: cash spending in two taps. Type the amount, tap the pot; it is recorded and sorted at once,
 *  and the sheet stays open for the next one. */
export function QuickCashSheet({ accounts, pots, onClose, onMore }: { accounts: Account[]; pots: Pot[]; onClose: () => void; onMore: () => void }) {
  const toast = useToast();
  const cash = accounts.find((a) => a.kind === 'cash' && !a.archived);
  const recent = useLoad(() => api.transactions(undefined, 200));
  const [amount, setAmount] = useState('');
  const [what, setWhat] = useState('');
  const [label, setLabel] = useState<number | null>(null);
  const [armed, setArmed] = useState<number | null>(null);   // a protected pot waiting for its second tap
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [count, setCount] = useState(0);

  // Pots and amounts you used most recently for cash come first.
  const mine = useMemo(() => (recent.data ?? []).filter((t) => t.account_id === cash?.id && t.direction === 'debit'), [recent.data, cash?.id]);
  const amounts = useMemo(() => [...new Set(mine.map((t) => String(Math.round(Number(t.amount)))))].slice(0, 5), [mine]);
  const order = useMemo(() => {
    const seen = [...new Set(mine.map((t) => t.pot_id).filter((x): x is number => x != null))];
    const rank = (p: Pot) => { const i = seen.indexOf(p.id); return i < 0 ? 999 : i; };
    return pots.filter((p) => p.kind === 'user' && !p.archived).sort((a, b) => rank(a) - rank(b));
  }, [pots, mine]);

  if (!cash) {
    return (
      <Sheet title="Cash spending" onClose={onClose}>
        <div className="stack">
          <p className="muted" style={{ margin: 0 }}>Add a Cash account first, with the cash you have on you right now. Then cash spending takes two taps.</p>
          <button className="btn" onClick={onMore}>Add a different transaction</button>
        </div>
      </Sheet>
    );
  }
  const a = parseAmount(amount);
  const spend = async (p: Pot) => {
    if (!a) { setError(new Error('Type the amount first.')); return; }
    if (toPaisa(p.balance) < toPaisa(a)) { setError(new Error(`${p.name} only has ${pkr(p.balance)}. Pick a pot that has enough.`)); return; }  // REQ-LED-17
    if (p.protected && armed !== p.id) { setArmed(p.id); return; }
    setBusy(true); setError(undefined);
    try {
      const r = await api.addTransaction({ account_id: cash.id, amount: a, direction: 'debit', occurred_at: new Date().toISOString(), counterparty: what.trim() || undefined, label_id: label });
      if (!r.duplicate && r.transaction.status === 'pending') await api.assign(r.transaction.id, 'purchase', p.id);
      refresh();
      toast(`${pkr(a)} cash from ${p.name}`);
      setAmount(''); setWhat(''); setLabel(null); setArmed(null); setCount((n) => n + 1);
    } catch (e) { setError(e); } finally { setBusy(false); }
  };

  return (
    <Sheet title="Cash spending" onClose={onClose}>
      <div className="stack">
        <label className="field">How much?
          <input className="input money" inputMode="decimal" value={amount} onChange={(e) => { setAmount(e.target.value); setArmed(null); }} placeholder="PKR 0" />
        </label>
        {amounts.length > 0 && (
          <div className="chips" aria-label="Recent amounts">
            {amounts.map((x) => <button key={x} type="button" className={`chip${amount === x ? ' on' : ''}`} onClick={() => setAmount(x)}>{pkr(x)}</button>)}
          </div>
        )}
        <label className="field">What for? (optional)
          <input className="input" value={what} onChange={(e) => setWhat(e.target.value)} placeholder="Chai, rickshaw, photocopies" maxLength={200} />
        </label>
        <LabelPicker value={label} onChange={setLabel} title="Label (optional)" />
        <div>
          <div className="small muted" style={{ marginBottom: 6 }}>Tap the pot it came from to save</div>
          {order.length === 0 ? <p className="muted small" style={{ margin: 0 }}>Create a pot first.</p> : (
            <div className="quick-pots">
              {order.map((p) => (
                <button key={p.id} type="button" className={`quick-pot${armed === p.id ? ' armed' : ''}`} onClick={() => spend(p)}
                  disabled={busy || (!!a && toPaisa(p.balance) < toPaisa(a))} style={a && toPaisa(p.balance) < toPaisa(a) ? { opacity: 0.45 } : undefined}>
                  <span className="swatch" style={{ background: potColor(p, pots) }} />
                  <span className="grow" style={{ minWidth: 0 }}>
                    <span className="ellipsis" style={{ display: 'block' }}>{armed === p.id ? 'Tap again to confirm' : p.name}</span>
                    <span className="tiny muted" style={{ fontWeight: 400 }}>{pkr(p.balance)} left</span>
                  </span>
                  {p.protected && <Lock size={13} aria-label="Protected" />}
                </button>
              ))}
            </div>
          )}
        </div>
        <ErrorNote error={error} />
        <div className="row">
          <button type="button" className="btn sm" style={{ border: 0, background: 'none', paddingLeft: 0 }} onClick={onMore}>Other kind of transaction</button>
          <span className="grow" />
          <button type="button" className="btn sm primary" onClick={onClose}>{count ? `Done (${count} added)` : 'Close'}</button>
        </div>
      </div>
    </Sheet>
  );
}
