import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Mic, Send, Sparkles, Square, X } from 'lucide-react';
import { api } from '../api/client';
import type { Account, Draft, Pot } from '../api/types';
import { refresh } from '../lib/data';
import { pkr } from '../lib/money';
import { ErrorNote, Sheet, useToast } from './ui';

const TITLE: Record<Draft['kind'], string> = {
  spend: 'Spending', income: 'Money in', loan: 'New loan', repayment: 'Repayment',
  move: 'Move between pots', transfer: 'Transfer between accounts', sort: 'Sort a payment',
};
const EXAMPLES = ['spent 350 on chai from NayaPay, Mess', 'lent Hassan 500 from Meezan', 'Ali paid me back 200 into Meezan', 'move 2k from Savings to Mess'];

const MAX_SECONDS = 30;

/** Record a short voice note with the browser's MediaRecorder (webm/opus on Android and desktop, mp4 on iPhone). */
function useRecorder(onDone: (b: Blob) => void) {
  const rec = useRef<MediaRecorder | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const [secs, setSecs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const supported = typeof window !== 'undefined' && 'MediaRecorder' in window && !!navigator.mediaDevices?.getUserMedia;

  function stop() {
    window.clearInterval(timer.current);
    if (rec.current?.state === 'recording') rec.current.stop();
  }

  async function start() {
    setError(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch {
      setError('Tally needs your microphone for voice notes. Allow it in your browser settings.');
      return;
    }
    const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'].find((m) => MediaRecorder.isTypeSupported?.(m));
    const r = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 24000 } : undefined);
    const chunks: BlobPart[] = [];
    r.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    r.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      setSecs(null);
      const blob = new Blob(chunks, { type: (r.mimeType || mime || 'audio/webm').split(';')[0] });
      if (blob.size > 0) onDone(blob);
    };
    rec.current = r;
    r.start();
    setSecs(0);
    const t0 = Date.now();
    timer.current = window.setInterval(() => {
      const s = Math.floor((Date.now() - t0) / 1000);
      setSecs(s);
      if (s >= MAX_SECONDS) stop();
    }, 250);
  }

  useEffect(() => () => { window.clearInterval(timer.current); if (rec.current?.state === 'recording') rec.current.stop(); }, []);
  return { supported, recording: secs !== null, secs, start, stop, error };
}

function opId() {
  return `ask-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/** One draft as a small form: everything the assistant filled in can be changed before confirming. */
function DraftCard({ d, accounts, pots, onChange, onRemove }: {
  d: Draft; accounts: Account[]; pots: Pot[]; onChange: (d: Draft) => void; onRemove: () => void;
}) {
  const set = (k: keyof Draft, v: unknown) => onChange({ ...d, [k]: v === '' ? null : v, missing: d.missing.filter((m) => m !== k) });
  const miss = (k: string) => (d.missing.includes(k) ? ' needs' : '');
  const userPots = pots.filter((p) => p.kind === 'user' && !p.archived);
  const acct = (k: 'account_id' | 'to_account_id', label: string) => (
    <label className={`field${miss(k)}`}>{label}
      <select className="input" value={d[k] ?? ''} onChange={(e) => set(k, e.target.value ? Number(e.target.value) : null)}>
        <option value="">Choose…</option>
        {accounts.filter((a) => !a.archived).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
      </select>
    </label>
  );
  const pot = (k: 'pot_id' | 'to_pot_id', label: string, optional = false) => (
    <label className={`field${miss(k)}`}>{label}
      <select className="input" value={d[k] ?? ''} onChange={(e) => set(k, e.target.value ? Number(e.target.value) : null)}>
        <option value="">{optional ? 'Not in a pot' : 'Choose…'}</option>
        {userPots.map((p) => <option key={p.id} value={p.id}>{p.name} · {pkr(p.balance)}</option>)}
      </select>
    </label>
  );
  return (
    <div className="card pad stack draft" aria-label={TITLE[d.kind]}>
      <div className="row"><b className="grow">{TITLE[d.kind]}</b>
        <button type="button" className="icon-btn" onClick={onRemove} aria-label="Remove this change"><X size={16} /></button>
      </div>
      {d.kind === 'sort' ? (
        <div className="small">{d.direction === 'out' ? 'Paid' : 'Received'} {pkr(d.amount ?? '0')} {d.payee ?? ''}</div>
      ) : (
        <label className={`field${miss('amount')}`}>Amount (PKR)
          <input className="input" inputMode="decimal" value={d.amount ?? ''} onChange={(e) => set('amount', e.target.value.replace(/[^\d.]/g, ''))} />
        </label>
      )}
      {(d.kind === 'loan' || d.kind === 'repayment') && (
        <>
          <label className={`field${miss('person')}`}>Who
            <input className="input" value={d.person ?? ''} maxLength={120} onChange={(e) => set('person', e.target.value)} />
          </label>
          <label className={`field${miss('direction')}`}>Which way
            <select className="input" value={d.direction ?? ''} onChange={(e) => set('direction', e.target.value)}>
              <option value="">Choose…</option>
              {d.kind === 'loan'
                ? <><option value="lent">I lent it (they owe me)</option><option value="borrowed">I borrowed it (I owe them)</option></>
                : <><option value="they_paid_me">They paid me back</option><option value="i_paid_them">I paid them back</option></>}
            </select>
          </label>
        </>
      )}
      {(d.kind === 'spend' || d.kind === 'income') && (
        <label className="field">{d.kind === 'spend' ? 'Paid to' : 'From'}
          <input className="input" value={d.payee ?? ''} maxLength={200} onChange={(e) => set('payee', e.target.value)} />
        </label>
      )}
      {['spend', 'income', 'repayment', 'transfer'].includes(d.kind) && acct('account_id', d.kind === 'transfer' ? 'From account' : 'Account')}
      {d.kind === 'loan' && acct('account_id', 'Account (if money moved)')}
      {d.kind === 'transfer' && acct('to_account_id', 'To account')}
      {(d.kind === 'spend' || d.kind === 'sort') && pot('pot_id', 'Pot')}
      {d.kind === 'income' && pot('pot_id', 'Pot', true)}
      {d.kind === 'loan' && d.account_id != null && pot('pot_id', d.direction === 'lent' ? 'Out of pot' : 'Into pot', d.direction !== 'lent')}
      {d.kind === 'move' && <>{pot('pot_id', 'From pot')}{pot('to_pot_id', 'To pot')}</>}
      {d.date && <div className="tiny muted">Date: {d.date}</div>}
    </div>
  );
}

/** Ask Tally (REQ-AI-01..06): describe money in plain words, check the drafts, confirm. */
export function AskTallySheet({ accounts, pots, onClose, voice = false }: { accounts: Account[]; pots: Pot[]; onClose: () => void; voice?: boolean }) {
  const toast = useToast();
  const [text, setText] = useState('');
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [reply, setReply] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [failed, setFailed] = useState<string[]>([]);
  const op = useRef(opId());
  // Wake the server while the user types, so the first question doesn't pay for a cold start.
  useEffect(() => { void api.assistantStatus().catch(() => undefined); }, []);

  async function sendVoice(audio: Blob) {
    setError(undefined); setFailed([]); setReply(null); setDrafts([]); setBusy(true);
    try {
      const r = await api.askVoice(audio);
      if (r.heard) setText(r.heard);
      setDrafts(r.drafts);
      setReply(r.reply);
      op.current = opId();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  const mic = useRecorder((b) => void sendVoice(b));
  const started = useRef(false);
  useEffect(() => {
    if (voice && mic.supported && !started.current) { started.current = true; void mic.start(); }
  }, [voice, mic]);

  async function ask(e?: FormEvent) {
    e?.preventDefault();
    if (text.trim().length < 2) return;
    setError(undefined); setFailed([]); setReply(null); setBusy(true);
    try {
      const r = await api.askTally(text.trim());
      setDrafts(r.drafts);
      setReply(r.reply);
      op.current = opId();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setError(undefined); setBusy(true);
    try {
      const r = await api.applyDrafts(drafts, op.current);
      refresh();
      if (r.failed.length === 0) {
        toast(r.done.length === 1 ? `${r.done[0]}.` : `${r.done.length} changes saved.`);
        onClose();
        return;
      }
      setFailed(r.failed);
      if (r.done.length) toast(`${r.done.length} saved, ${r.failed.length} not.`);
      setDrafts((ds) => ds.filter((d) => r.failed.some((f) => f.startsWith(`${d.kind}:`))));
      op.current = opId();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const blocked = drafts.some((d) => d.missing.length > 0);
  return (
    <Sheet title="Ask Tally" onClose={onClose}>
      <form className="stack" onSubmit={ask}>
        <div className="ask-box">
          <Sparkles size={17} className="muted" />
          <textarea className="input" rows={2} autoFocus={!voice} maxLength={500} value={text}
            placeholder={mic.recording ? `Listening… ${mic.secs}s (tap ■ when done)` : 'e.g. spent 350 on chai from NayaPay, Mess'}
            readOnly={mic.recording}
            aria-label="Tell Tally what happened" onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void ask(); } }} />
          {mic.supported && (
            <button type="button" className={`btn sm ${mic.recording ? 'rec' : ''}`} disabled={busy && !mic.recording}
              aria-label={mic.recording ? 'Stop recording' : 'Speak'} onClick={() => (mic.recording ? mic.stop() : void mic.start())}>
              {mic.recording ? <Square size={15} /> : <Mic size={16} />}
            </button>
          )}
          <button className="btn primary sm" disabled={busy || mic.recording || text.trim().length < 2} aria-label="Ask"><Send size={16} /></button>
        </div>
        {!drafts.length && !reply && !busy && !mic.recording && (
          <div className="chips">{EXAMPLES.map((x) => <button type="button" key={x} className="chip" onClick={() => setText(x)}>{x}</button>)}</div>
        )}
      </form>
      {busy && !drafts.length && (
        <div className="card pad stack draft thinking" role="status" aria-label="Thinking">
          <div className="sk" style={{ width: '40%' }} /><div className="sk" /><div className="sk" style={{ width: '70%' }} />
        </div>
      )}
      {reply && <div className="soft small" role="status">{reply}</div>}
      <ErrorNote error={error} />
      {mic.error && <div className="soft small" role="alert">{mic.error}</div>}
      {failed.map((f) => <div key={f} className="soft small" style={{ color: 'var(--danger)' }}>{f}</div>)}
      {drafts.length > 0 && (
        <div className="stack">
          <div className="tiny muted">Check these. Nothing is saved until you confirm.</div>
          {drafts.map((d, i) => (
            <DraftCard key={i} d={d} accounts={accounts} pots={pots}
              onChange={(nd) => setDrafts((ds) => ds.map((x, j) => (j === i ? nd : x)))}
              onRemove={() => setDrafts((ds) => ds.filter((_, j) => j !== i))} />
          ))}
          <button className="btn primary block" disabled={busy || blocked} onClick={() => void confirm()}>
            {blocked ? 'Fill in the highlighted fields' : drafts.length === 1 ? 'Confirm' : `Confirm ${drafts.length} changes`}
          </button>
        </div>
      )}
      <p className="tiny muted" style={{ marginTop: 10 }}>Only what you type or say, plus the names of your accounts, pots and people, goes to the AI (Groq). Voice notes aren't kept. Never balances or emails.</p>
    </Sheet>
  );
}
