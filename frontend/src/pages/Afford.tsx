import { useState } from 'react';
import { Check, Lock, X } from 'lucide-react';
import { api } from '../api/client';
import type { SpendPreview } from '../api/types';
import { useLoad } from '../lib/data';
import { useFeatures } from '../lib/features';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { onlyPot, potColor, potLabel } from '../lib/pots';
import { ErrorNote, PageHead, Skeleton } from '../components/ui';
import { dueLabel, LimitBar } from './Plan';
import { LabelPicker, useLabels } from '../components/Labels';

export default function Afford() {
  const withPots = useFeatures().has('pots');
  const pots = useLoad(api.pots, [], 'pots');
  const s = useLoad(api.summary, [], 'summary');
  const choices = (pots.data ?? []).filter((p) => p.kind !== 'pending' && !p.archived);
  const [amount, setAmount] = useState('');
  const [pot, setPot] = useState<number | null>(null);
  const [label, setLabel] = useState<number | null>(null);
  const labels = useLabels();
  const [res, setRes] = useState<SpendPreview | null>(null);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const selected = !withPots ? onlyPot(pots.data) : pot ?? choices.find((p) => p.kind === 'user')?.id ?? choices[0]?.id;
  const sel = choices.find((p) => p.id === selected);
  const from = withPots ? sel?.name : 'Your money';

  const check = async () => {
    const a = parseAmount(amount);
    if (!a) { setError(new Error('Enter an amount greater than zero.')); return; }
    if (!selected) return;
    setBusy(true); setError(undefined);
    try { setRes(await api.previewSpend(selected, a, label)); } catch (e) { setError(e); } finally { setBusy(false); }
  };
  const before = res ? toPaisa(res.pot_balance) : 0;
  const after = res ? toPaisa(res.pot_balance_after) : 0;

  return (
    <div className="page">
      <PageHead back eyebrow="Quick check. Nothing moves." title="Can I afford it?" />
      {!pots.data ? <Skeleton h={200} /> : (
        <div className="stack">
          <label className="field">How much?
            <input className="input money" inputMode="decimal" placeholder="PKR 0" value={amount} autoFocus
              onChange={(e) => { setAmount(e.target.value); setRes(null); }} onKeyDown={(e) => e.key === 'Enter' && check()} />
          </label>
          {withPots && <div>
            <div className="small muted" style={{ marginBottom: 6 }}>From which pot?</div>
            <div className="chips">
              {choices.map((p) => (
                <button key={p.id} className={`chip${selected === p.id ? ' on' : ''}`} onClick={() => { setPot(p.id); setRes(null); }}>
                  <span className="swatch" style={{ background: potColor(p, pots.data) }} />{potLabel(p)} · {pkr(p.balance)}
                </button>
              ))}
            </div>
          </div>}
          <LabelPicker value={label} onChange={(v) => { setLabel(v); setRes(null); }} title="What's it for? (optional)" />
          <button className="btn primary block" disabled={busy || !amount} onClick={check}>Check</button>
          <ErrorNote error={error} />
          {res && sel && (
            <div className="card pad stack" aria-live="polite">
              <div className="row">
                <span className="tile-icon" style={res.fits_in_pot ? undefined : { background: 'var(--dsoft)', color: 'var(--danger)' }}>
                  {res.fits_in_pot ? <Check size={20} /> : <X size={20} />}
                </span>
                <div className="grow">
                  <b style={{ fontSize: 20, color: res.fits_in_pot ? 'var(--pos)' : 'var(--danger)' }}>{res.fits_in_pot ? 'Yes, it fits' : withPots ? 'Not from this pot' : 'Not right now'}</b>
                  <div className="small muted">{from} goes from {pkr(res.pot_balance)} to {pkr(res.pot_balance_after)}</div>
                </div>
              </div>
              <div className="bar" style={{ height: 8 }}>
                <div style={{ width: `${before > 0 ? Math.max(0, Math.min(100, (after / before) * 100)) : 0}%`, background: potColor(sel, pots.data) }} />
              </div>
              {res.protected && <div className="warn small row"><Lock size={15} /> {sel.name} is protected. Tally will ask before money leaves it.</div>}
              {res.limits_after.map((l) => <LimitBar key={l.id} l={l} label={`${l.label_id ? labels.data?.find((x) => x.id === l.label_id)?.name ?? 'Label' : l.pot_id ? sel.name : 'All spending'} ${({ day: 'today', week: 'this week', month: 'this month' } as const)[l.period]}, with this`} />)}
              {res.commitments_due.length > 0 && (
                <div className="warn small stack" style={{ gap: 4 }}>
                  <b>Bills due{withPots ? ` from ${sel.name}` : ''} in the next 30 days</b>
                  {res.commitments_due.map((c) => <div key={c.id} className="row"><span className="grow">{c.name} · {dueLabel(c.due_date)}</span><b>{pkr(c.amount)}</b></div>)}
                  {res.pot_after_commitments && (
                    <div style={toPaisa(res.pot_after_commitments) < 0 ? { color: 'var(--danger)', fontWeight: 700 } : undefined}>
                      After those bills: {pkr(res.pot_after_commitments)}{toPaisa(res.pot_after_commitments) < 0 ? '. Not enough left for them.' : ' left.'}
                    </div>
                  )}
                </div>
              )}
              {withPots && !res.fits_in_pot && toPaisa(res.available_total) >= toPaisa(parseAmount(amount) ?? '0') && (
                <div className="small muted">You could move money in from another pot first.</div>
              )}
            </div>
          )}
          {s.data && (
            <div className="soft row">{withPots && <Lock size={16} />}<span><span className="small">{withPots ? 'Free outside protected pots' : 'Your money now'}</span><div className="amt" style={{ fontSize: 18 }}>{pkr(s.data.available)}</div></span></div>
          )}
        </div>
      )}
    </div>
  );
}
