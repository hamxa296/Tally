import { ArrowRight, Check } from 'lucide-react';
import { api } from '../api/client';
import { refresh, useLoad } from '../lib/data';
import { pkr } from '../lib/money';
import { ErrorNote, useToast } from './ui';
import { useState } from 'react';

/** REQ-LED-15: money that sits in one account but belongs, by its pot, in another. One tap says it was moved. */
export function MovesBanner() {
  const toast = useToast();
  const moves = useLoad(api.moves, [], 'moves');
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState<number | null>(null);
  if (!moves.data?.length) return null;
  return (
    <section className="moves" aria-label="Money to move">
      <div className="moves-head">
        <b>Move between accounts</b>
        <span className="tiny muted">Your pots expect this money somewhere else</span>
      </div>
      {moves.data.map((m) => (
        <div key={m.id} className="move-row">
          <span className="sr-only">{pkr(m.amount)} is still in {m.from_account} but belongs in {m.to_account}. Have you moved it?</span>
          <span className="move-path grow" aria-hidden>
            <span className="ellipsis">{m.from_account}</span>
            <ArrowRight size={14} className="muted" style={{ flex: 'none' }} />
            <span className="ellipsis">{m.to_account}</span>
          </span>
          <span className="num move-amt" aria-hidden>{pkr(m.amount)}</span>
          <button className="move-done" aria-label="I’ve moved it" disabled={busy === m.id} onClick={async () => {
            setBusy(m.id); setError(undefined);
            try { await api.moveDone(m.id); refresh('data'); toast(`Noted: ${pkr(m.amount)} moved to ${m.to_account}`); } catch (e) { setError(e); } finally { setBusy(null); }
          }}><Check size={15} strokeWidth={2.6} /> Done</button>
        </div>
      ))}
      <ErrorNote error={error} />
    </section>
  );
}
