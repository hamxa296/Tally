import { ArrowRight, Check } from 'lucide-react';
import { api } from '../api/client';
import { refresh, useLoad } from '../lib/data';
import { pkr } from '../lib/money';
import { ErrorNote, useToast } from './ui';
import { useState } from 'react';

/** REQ-LED-15: money that sits in one account but belongs, by its pot, in another. One tap says it was moved. */
export function MovesBanner() {
  const toast = useToast();
  const moves = useLoad(api.moves);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState<number | null>(null);
  if (!moves.data?.length) return null;
  return (
    <section className="card pad stack" aria-label="Money to move" style={{ gap: 10, borderLeft: '4px solid var(--warn, #B5651D)' }}>
      <b>Money to move</b>
      {moves.data.map((m) => (
        <div key={m.id} className="row" style={{ gap: 10, alignItems: 'center' }}>
          <span className="grow small">
            <b>{pkr(m.amount)}</b> is still in <b>{m.from_account}</b> but belongs in <b>{m.to_account}</b>. Have you moved it?
          </span>
          <button className="btn sm primary" disabled={busy === m.id} onClick={async () => {
            setBusy(m.id); setError(undefined);
            try { await api.moveDone(m.id); refresh(); toast(`Noted: ${pkr(m.amount)} moved to ${m.to_account}`); } catch (e) { setError(e); } finally { setBusy(null); }
          }}><Check size={15} /> I’ve moved it</button>
        </div>
      ))}
      <div className="tiny muted row" style={{ gap: 4 }}><ArrowRight size={12} /> Tally takes your word for it and records the transfer on both accounts.</div>
      <ErrorNote error={error} />
    </section>
  );
}
