import { useRef, useState, type FormEvent } from 'react';
import { ArrowUp, Check, Mic, Pencil, Sparkles, Square } from 'lucide-react';
import { api } from '../api/client';
import type { ChatTurn, PaymentPlan, Transaction } from '../api/types';
import { refresh } from '../lib/data';
import { ErrorNote, useToast } from './ui';
import { useRecorder } from './AskTally';

const opId = () => `describe-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

const NEEDS: Record<string, string> = {
  pot: 'Pick a pot below and Tally will use it.',
  account: 'Say which of your accounts it went to.',
  person: 'Say who it was with.',
  loan: 'No open loan matched, so sort this one by hand.',
  amounts: 'Check the amounts.',
};

/** Review: say or type everything about this payment ("lunch with Ali, split 50/50, he owes me, Food")
 *  and confirm Tally's plan in one tap, instead of going through the card by hand. */
export function DescribePayment({ t, pot }: { t: Transaction; pot: number | null }) {
  const toast = useToast();
  const [text, setText] = useState('');
  const [plan, setPlan] = useState<PaymentPlan | null>(null);
  const [history, setHistory] = useState<ChatTurn[]>([]);
  const [busy, setBusy] = useState<'think' | 'save' | null>(null);
  const [error, setError] = useState<unknown>();
  const input = useRef<HTMLInputElement>(null);
  const op = useRef(opId());

  function took(said: string, p: PaymentPlan) {
    setPlan(p);
    setHistory((h) => [...h, { role: 'user' as const, content: said },
      { role: 'assistant' as const, content: [p.reply, p.parts.length ? `Planned: ${p.parts.map((x) => x.text).join('; ')}` : ''].filter(Boolean).join(' ') || '(nothing)' }].slice(-6));
  }

  async function ask(e?: FormEvent) {
    e?.preventDefault();
    const said = text.trim();
    if (said.length < 2 || busy) return;
    setBusy('think'); setError(undefined);
    try { took(said, await api.describePayment(t.id, said, history, pot)); } catch (err) { setError(err); } finally { setBusy(null); }
  }

  const mic = useRecorder(async (audio) => {
    setBusy('think'); setError(undefined);
    try {
      const p = await api.describeVoice(t.id, audio, history, pot);
      if (p.heard) setText(p.heard);
      took(p.heard || '(voice note)', p);
    } catch (err) { setError(err); } finally { setBusy(null); }
  });

  const blocked = !plan || !plan.parts.length || plan.missing.some((m) => m !== 'pot' && m !== 'amounts') || (plan.missing.includes('pot') && pot == null);

  async function confirm() {
    if (!plan || blocked) return;
    setBusy('save'); setError(undefined);
    try {
      const r = await api.applyPlan(t.id, plan.parts, pot, op.current);
      refresh('data');
      toast(r.done, { label: 'Undo', run: async () => { await api.unassign(t.id); refresh('data'); } });
    } catch (err) { setError(err); setBusy(null); }
  }

  if (plan && plan.parts.length) {
    return (
      <section className="describe plan" aria-label="Tally's plan for this payment">
        <div className="describe-head"><Sparkles size={14} /> Tally will</div>
        <ul className="describe-parts">
          {plan.parts.map((p, i) => <li key={i}>{p.text}</li>)}
        </ul>
        {plan.reply && <div className="small muted">{plan.reply}</div>}
        {plan.missing.map((m) => NEEDS[m] && <div key={m} className="tiny muted">{NEEDS[m]}</div>)}
        <ErrorNote error={error} />
        <div className="row" style={{ gap: 8 }}>
          <button type="button" className="btn" disabled={!!busy} onClick={() => { setPlan(null); setTimeout(() => input.current?.focus(), 0); }}>
            <Pencil size={15} /> Change
          </button>
          <button type="button" className="btn primary grow" disabled={!!busy || blocked} onClick={confirm}>
            <Check size={16} /> {busy === 'save' ? 'Saving…' : 'Confirm'}
          </button>
        </div>
      </section>
    );
  }

  return (
    <section className="describe" aria-label="Describe this payment">
      {mic.recording ? (
        <div className="describe-bar">
          <div className="grow listening" role="status"><span className="rec-dot" />Listening… {mic.secs}s</div>
          <button type="button" className="icon-btn" onClick={mic.stop} aria-label="Stop and send"><Square size={16} /></button>
        </div>
      ) : (
        <form className="describe-bar" onSubmit={ask}>
          <Sparkles size={16} className="describe-icon" aria-hidden />
          <input ref={input} className="grow" value={text} onChange={(e) => setText(e.target.value)} maxLength={500}
            placeholder={busy ? 'Working it out…' : 'Tell Tally what it was'} aria-label="Tell Tally what this payment was" disabled={!!busy} enterKeyHint="send" />
          {text.trim().length >= 2 ? (
            <button type="submit" className="icon-btn primary" disabled={!!busy} aria-label="Send"><ArrowUp size={16} /></button>
          ) : mic.supported && (
            <button type="button" className="icon-btn" disabled={!!busy} onClick={() => void mic.start()} aria-label="Say it"><Mic size={16} /></button>
          )}
        </form>
      )}
      {!plan && !busy && !text && !mic.recording && <div className="tiny muted describe-hint">e.g. “lunch with Ali, split 50/50, he owes me, Food”</div>}
      {plan && !plan.parts.length && plan.reply && <div className="small muted">{plan.reply}</div>}
      {mic.error && <div className="tiny muted" role="alert">{mic.error}</div>}
      <ErrorNote error={error} />
    </section>
  );
}
