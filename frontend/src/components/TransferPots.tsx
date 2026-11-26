import { Select } from './Select';
import { useState } from 'react';
import { potLabel } from '../lib/pots';
import { ArrowLeftRight, ArrowRight, Check, Plus, Trash2 } from 'lucide-react';
import { api, ApiError } from '../api/client';
import type { Account, Pot, TransferPending } from '../api/types';
import { refresh } from '../lib/data';
import { dayLabel, time } from '../lib/dates';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { ErrorNote, useToast } from './ui';

interface Row { from: number | ''; to: number | ''; amount: string }

const fromPaisa = (p: number) => (p / 100).toFixed(2);

/** REQ-CPY-06/07: a transfer between your own accounts asks which pot the money left and which it joined. */
export function TransferPotsCard({ t, pots, accounts }: { t: TransferPending; pots: Pot[]; accounts: Account[] }) {
  const toast = useToast();
  const src = accounts.find((a) => a.id === t.from_account_id);
  const dst = accounts.find((a) => a.id === t.to_account_id);
  const usable = pots.filter((p) => p.kind !== 'pending' && !p.archived);
  const fromChoices = usable.filter((p) => p.account_id == null || p.account_id === t.from_account_id);
  const toChoices = usable.filter((p) => p.account_id == null || p.account_id === t.to_account_id);
  const [rows, setRows] = useState<Row[]>([{
    from: t.suggestion?.from_pot ?? '', to: t.suggestion?.to_pot ?? '', amount: t.amount,
  }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [confirmProtected, setConfirmProtected] = useState<string | null>(null);

  const total = toPaisa(t.amount);
  const sum = rows.reduce((s, r) => s + (parseAmount(r.amount) ? toPaisa(parseAmount(r.amount)!) : 0), 0);
  const ready = rows.every((r) => r.from !== '' && r.to !== '' && r.from !== r.to && parseAmount(r.amount)) && sum === total;
  const set = (i: number, patch: Partial<Row>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const name = (id: number | '') => usable.find((p) => p.id === id)?.name ?? '';

  async function save(moves: Row[], confirmed = false) {
    setBusy(true);
    setError(undefined);
    try {
      await api.moveTransferPots(t.transaction_id, moves.map((r) => ({
        from_pot: r.from as number, to_pot: r.to as number, amount: parseAmount(r.amount)!,
      })), confirmed);
      refresh('data');
      toast(moves.length ? `Moved ${pkr(t.amount)}: ${moves.map((r) => `${name(r.from)} → ${name(r.to)}`).join(', ')}` : 'Marked: no pot changed', {
        label: 'Undo', run: async () => { await api.undoTransferPots(t.transaction_id); refresh('data'); },
      });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setConfirmProtected(e.message);
      else setError(e);
      setBusy(false);
    }
  }

  return (
    <article className="card pad stack" aria-label={`Transfer ${pkr(t.amount)} from ${src?.name} to ${dst?.name}`}>
      <div className="row">
        <span className="tile-icon"><ArrowLeftRight size={18} /></span>
        <div className="grow">
          <b>{src?.name ?? 'Account'} → {dst?.name ?? 'Account'}</b>
          <div className="small muted">Transfer between your accounts · {dayLabel(t.occurred_at)}, {time(t.occurred_at)}</div>
        </div>
        <div className="amt" style={{ fontSize: 18 }}>{pkr(t.amount)}</div>
      </div>
      <div className="small muted">Which pot did the money leave, and which pot is it in now?</div>
      {rows.map((r, i) => (
        <div key={i} className="row wrap" style={{ gap: 8, alignItems: 'end' }}>
          <label className="field grow" style={{ minWidth: 130 }}>From {src?.name}
            <Select className="input" value={r.from} onChange={(e) => set(i, { from: e.target.value ? +e.target.value : '' })}>
              <option value="">Choose pot</option>
              {fromChoices.map((p) => <option key={p.id} value={p.id}>{potLabel(p)} ({pkr(p.balance)})</option>)}
            </Select>
          </label>
          <ArrowRight size={18} className="muted" style={{ marginBottom: 12 }} />
          <label className="field grow" style={{ minWidth: 130 }}>To {dst?.name}
            <Select className="input" value={r.to} onChange={(e) => set(i, { to: e.target.value ? +e.target.value : '' })}>
              <option value="">Choose pot</option>
              {toChoices.map((p) => <option key={p.id} value={p.id}>{potLabel(p)}</option>)}
            </Select>
          </label>
          {rows.length > 1 && (
            <>
              <label className="field" style={{ width: 120 }}>Amount
                <input className="input" inputMode="decimal" value={r.amount} onChange={(e) => set(i, { amount: e.target.value })} />
              </label>
              <button className="icon-btn" aria-label="Remove this part" style={{ marginBottom: 4 }} onClick={() => setRows(rows.filter((_, j) => j !== i))}><Trash2 size={16} /></button>
            </>
          )}
        </div>
      ))}
      {rows.length > 1 && sum !== total && (
        <div className="small" style={{ color: 'var(--danger)' }}>Parts add up to {pkr(fromPaisa(sum))}; they need to add up to {pkr(t.amount)}.</div>
      )}
      {confirmProtected && (
        <div className="soft small stack" style={{ gap: 8 }}>
          <span>{confirmProtected}</span>
          <button className="btn sm primary" disabled={busy} onClick={() => save(rows, true)}>Yes, take it from the protected pot</button>
        </div>
      )}
      <ErrorNote error={error} />
      <div className="row wrap" style={{ gap: 8 }}>
        <button className="btn primary grow" disabled={busy || !ready} onClick={() => save(rows)}><Check size={17} /> Move pots</button>
        <button className="btn soft" disabled={busy} onClick={() => setRows([...rows, { from: rows[0].from, to: '', amount: fromPaisa(Math.max(total - sum, 0)) }])}>
          <Plus size={16} /> Split
        </button>
        <button className="btn" disabled={busy} onClick={() => save([])} title="The money stays in the same pots">No pot changed</button>
      </div>
    </article>
  );
}
