import { Select } from './Select';
import { Fragment, useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowRightLeft, ArrowUp, Check, Mic, RotateCw, Square, X } from 'lucide-react';
import { api } from '../api/client';
import type { Account, AskCard, ChatTurn, Draft, Label, Pot } from '../api/types';
import { AskCards, RichText } from './AskRich';
import { LabelPicker, useLabels } from './Labels';
import { refresh } from '../lib/data';
import { pkr } from '../lib/money';
import { InfoTip, Sheet, useToast } from './ui';

const MAX_SECONDS = 30;
const MAX_CHARS = 500;

/** Starter ideas that use the user's own account and pot names, so the first try just works. */
function suggestions(accounts: Account[], pots: Pot[]): string[] {
  const acct = accounts.find((a) => !a.archived)?.name;
  const pot = pots.find((p) => p.kind === 'user' && !p.archived)?.name;
  const record = acct ? `chai 120 from ${acct}${pot ? `, ${pot}` : ''}` : 'chai 120';
  return [record, 'How did I spend my money last month?', 'Show my last 10 transactions', 'Who owes me money?'];
}

/** Record a short voice note with the browser's MediaRecorder (webm/opus on Android and desktop, mp4 on iPhone). */
/* One microphone stream shared by every voice button. iPhone (WebKit) asks for the mic again whenever a
 * new stream is opened after the last one was stopped, so instead of closing it after each note we keep it
 * (tracks paused) for a few minutes and reuse it. It is released when idle or when the app goes to the
 * background, so the mic isn't held open for long. */
const MIC_IDLE_MS = 5 * 60_000;
let micStream: MediaStream | null = null;
let micIdle: number | undefined;

function releaseMic() {
  window.clearTimeout(micIdle);
  micStream?.getTracks().forEach((t) => t.stop());
  micStream = null;
}

async function takeMic(): Promise<MediaStream> {
  window.clearTimeout(micIdle);
  if (micStream && micStream.getAudioTracks().some((t) => t.readyState === 'live')) {
    micStream.getAudioTracks().forEach((t) => { t.enabled = true; });
    return micStream;
  }
  micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  return micStream;
}

function parkMic() {
  micStream?.getAudioTracks().forEach((t) => { t.enabled = false; });
  window.clearTimeout(micIdle);
  micIdle = window.setTimeout(releaseMic, MIC_IDLE_MS);
}

if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => { if (document.hidden) releaseMic(); });
}

export function useRecorder(onDone: (b: Blob) => void) {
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
      stream = await takeMic();
    } catch {
      setError('Tally needs your microphone for voice notes. Allow it in your browser settings.');
      return;
    }
    const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'].find((m) => MediaRecorder.isTypeSupported?.(m));
    const r = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 24000 } : undefined);
    const chunks: BlobPart[] = [];
    r.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    r.onstop = () => {
      parkMic();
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

const FIELD_LABEL: Record<string, string> = {
  amount: 'Amount', account_id: 'Which account?', to_account_id: 'To which account?', pot_id: 'Which pot?',
  to_pot_id: 'Into which pot?', person: 'Who?', direction: 'Which way?',
};

/** One plain line describing a draft, e.g. "Spent PKR 350 · Chai · NayaPay → Mess". */
export function describe(d: Draft, accounts: Account[], pots: Pot[], labels: Label[] = []): { title: string; detail: string } {
  const acc = (id: number | null) => accounts.find((a) => a.id === id)?.name;
  const pot = (id: number | null) => pots.find((p) => p.id === id)?.name;
  const amt = d.amount ? pkr(d.amount) : 'PKR ?';
  const lab = labels.find((l) => l.id === d.label_id)?.name;
  const join = (...xs: (string | null | undefined)[]) => xs.filter(Boolean).join(' · ');
  switch (d.kind) {
    case 'spend': return { title: `Spent ${amt}${lab ? ` on ${lab}` : ''}`, detail: join(d.payee, acc(d.account_id), pot(d.pot_id) && `from ${pot(d.pot_id)}`) };
    case 'income': return { title: `Received ${amt}`, detail: join(d.payee, lab, acc(d.account_id), pot(d.pot_id) && `into ${pot(d.pot_id)}`) };
    case 'loan': return {
      title: d.direction === 'borrowed' ? `Borrowed ${amt}${d.person ? ` from ${d.person}` : ''}` : `Lent ${amt}${d.person ? ` to ${d.person}` : ''}`,
      detail: join(acc(d.account_id) ?? 'No money moved through an account', pot(d.pot_id), d.note) };
    case 'repayment': return {
      title: d.direction === 'i_paid_them' ? `Paid back ${amt}${d.person ? ` to ${d.person}` : ''}` : `${d.person ?? 'Someone'} paid back ${amt}`,
      detail: join(acc(d.account_id)) };
    case 'move': return { title: `Move ${amt}`, detail: `${pot(d.pot_id) ?? '?'} → ${pot(d.to_pot_id) ?? '?'}` };
    case 'transfer': return { title: `Transfer ${amt}`, detail: `${acc(d.account_id) ?? '?'} → ${acc(d.to_account_id) ?? '?'}` };
    case 'sort': return { title: `Sort ${amt}${d.payee ? ` · ${d.payee}` : ''}`, detail: pot(d.pot_id) ? `into ${pot(d.pot_id)}` : '' };
  }
}

/** The fields of one draft. `only` limits it to the ones still missing (the short form). */
function DraftFields({ d, accounts, pots, set, only }: {
  d: Draft; accounts: Account[]; pots: Pot[]; set: (k: keyof Draft, v: unknown) => void; only?: string[];
}) {
  const show = (k: string) => !only || only.includes(k);
  const userPots = pots.filter((p) => p.kind === 'user' && !p.archived);
  const lbl = (k: string, fallback: string) => (only ? FIELD_LABEL[k] ?? fallback : fallback);
  const acct = (k: 'account_id' | 'to_account_id', label: string) => show(k) && (
    <label className="field" key={k}>{lbl(k, label)}
      <Select className="input" value={d[k] ?? ''} onChange={(e) => set(k, e.target.value ? Number(e.target.value) : null)}>
        <option value="">Choose…</option>
        {accounts.filter((a) => !a.archived).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
      </Select>
    </label>
  );
  const pot = (k: 'pot_id' | 'to_pot_id', label: string, optional = false) => show(k) && (
    <label className="field" key={k}>{lbl(k, label)}
      <Select className="input" value={d[k] ?? ''} onChange={(e) => set(k, e.target.value ? Number(e.target.value) : null)}>
        <option value="">{optional ? 'Not in a pot' : 'Choose…'}</option>
        {userPots.map((p) => <option key={p.id} value={p.id}>{p.name} · {pkr(p.balance)}</option>)}
      </Select>
    </label>
  );
  return (
    <div className="draft-fields">
      {d.kind !== 'sort' && show('amount') && (
        <label className="field">{lbl('amount', 'Amount (PKR)')}
          <input className="input" inputMode="decimal" value={d.amount ?? ''} onChange={(e) => set('amount', e.target.value.replace(/[^\d.]/g, ''))} />
        </label>
      )}
      {(d.kind === 'loan' || d.kind === 'repayment') && show('person') && (
        <label className="field">{lbl('person', 'Who')}
          <input className="input" value={d.person ?? ''} maxLength={120} onChange={(e) => set('person', e.target.value)} />
        </label>
      )}
      {(d.kind === 'loan' || d.kind === 'repayment') && show('direction') && (
        <label className="field">{lbl('direction', 'Which way')}
          <Select className="input" value={d.direction ?? ''} onChange={(e) => set('direction', e.target.value)}>
            <option value="">Choose…</option>
            {d.kind === 'loan'
              ? <><option value="lent">I lent it (they owe me)</option><option value="borrowed">I borrowed it (I owe them)</option></>
              : <><option value="they_paid_me">They paid me back</option><option value="i_paid_them">I paid them back</option></>}
          </Select>
        </label>
      )}
      {(d.kind === 'spend' || d.kind === 'income') && !only && (
        <label className="field">{d.kind === 'spend' ? 'Paid to' : 'From'}
          <input className="input" value={d.payee ?? ''} maxLength={200} onChange={(e) => set('payee', e.target.value)} />
        </label>
      )}
      {['spend', 'income', 'repayment', 'transfer'].includes(d.kind) && acct('account_id', d.kind === 'transfer' ? 'From account' : 'Account')}
      {d.kind === 'loan' && (d.account_id != null || only?.includes('account_id')) && acct('account_id', 'Account')}
      {d.kind === 'transfer' && acct('to_account_id', 'To account')}
      {(d.kind === 'spend' || d.kind === 'sort') && pot('pot_id', 'Pot')}
      {d.kind === 'income' && pot('pot_id', 'Pot', true)}
      {d.kind === 'loan' && d.account_id != null && pot('pot_id', d.direction === 'lent' ? 'Out of pot' : 'Into pot', d.direction !== 'lent')}
      {d.kind === 'move' && <>{pot('pot_id', 'From pot')}{pot('to_pot_id', 'To pot')}</>}
      {!only && (d.kind === 'spend' || d.kind === 'sort' || d.kind === 'income') && (
        <LabelPicker value={d.label_id} onChange={(id) => set('label_id', id)} title="Label" />
      )}
      {!only && d.date && <div className="tiny muted">Date: {d.date}</div>}
    </div>
  );
}

/** A draft as one line; tap Edit for the full form. Anything still missing is asked right under the line. */
function DraftRow({ d, accounts, pots, labels, onChange, onRemove }: {
  d: Draft; accounts: Account[]; pots: Pot[]; labels: Label[]; onChange: (d: Draft) => void; onRemove: () => void;
}) {
  const [open, setOpen] = useState(false);
  const set = (k: keyof Draft, v: unknown) => onChange({ ...d, [k]: v === '' ? null : v, missing: d.missing.filter((m) => m !== k) });
  const { title, detail } = describe(d, accounts, pots, labels);
  const needs = d.missing.length > 0;
  return (
    <li className={`draft-row${needs ? ' needs' : ''}`} aria-label={title}>
      <div className="row" style={{ gap: 8 }}>
        <div className="grow" style={{ minWidth: 0 }}>
          <b>{title}</b>
          {detail && <div className="tiny muted ellipsis">{detail}</div>}
        </div>
        <button type="button" className="link-btn" onClick={() => setOpen((o) => !o)} aria-expanded={open}>{open ? 'Done' : 'Edit'}</button>
        <button type="button" className="icon-btn sm" onClick={onRemove} aria-label="Remove this change"><X size={15} /></button>
      </div>
      {d.warnings?.map((w) => <div key={w} className="draft-warn tiny"><ArrowRightLeft size={13} aria-hidden /> {w}</div>)}
      {open
        ? <DraftFields d={d} accounts={accounts} pots={pots} set={set} />
        : needs && <DraftFields d={d} accounts={accounts} pots={pots} set={set} only={d.missing} />}
    </li>
  );
}

type Msg = { id: number; role: 'user' | 'tally'; text: string; tone?: 'error' | 'done'; cards?: AskCard[]; retry?: string };
let msgSeq = 0;

/** Ask Tally (REQ-AI-01..10): a short chat. Say what happened or ask about your money; check the drafts, save. */
export function AskTallySheet({ accounts, pots, onClose, voice = false }: { accounts: Account[]; pots: Pot[]; onClose: () => void; voice?: boolean }) {
  const toast = useToast();
  const labels = useLabels();
  const [text, setText] = useState('');
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [history, setHistory] = useState<ChatTurn[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  // The drafts sit under the reply that made them, not pinned under every later message.
  const [draftAt, setDraftAt] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const op = useRef(opId());
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  // Wake the server while the user types, so the first question doesn't pay for a cold start.
  useEffect(() => { void api.assistantStatus().catch(() => undefined); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }); }, [msgs, drafts, busy]);

  const say = (m: Omit<Msg, 'id'>) => { const id = ++msgSeq; setMsgs((ms) => [...ms, { ...m, id }]); return id; };

  function took(asked: string, r: { drafts: Draft[]; reply: string | null; cards?: AskCard[] }) {
    const reply = r.reply ?? (r.drafts.length === 1 ? 'Here it is. Check it and save.' : r.drafts.length ? `${r.drafts.length} changes. Check them and save.` : '');
    const id = reply || r.cards?.length ? say({ role: 'tally', text: reply, cards: r.cards?.length ? r.cards : undefined }) : msgSeq;
    if (r.drafts.length) { setDrafts(r.drafts); setDraftAt(id); op.current = opId(); }
    // What the model sees next time: what it was asked and what it proposed, in words.
    const drafted = r.drafts.map((d) => { const x = describe(d, accounts, pots, labels.data); return `${x.title}${x.detail ? ` (${x.detail})` : ''}`; });
    setHistory((h) => [...h, { role: 'user' as const, content: asked },
      { role: 'assistant' as const, content: [r.reply, drafted.length ? `Drafted: ${drafted.join('; ')}` : ''].filter(Boolean).join(' ') || '(nothing)' }].slice(-8));
  }

  async function send(raw: string, again = false) {
    const q = raw.trim().slice(0, MAX_CHARS);
    if (q.length < 2 || busy) return;
    if (!again) { setText(''); say({ role: 'user', text: q }); }
    setBusy(true);
    try {
      took(q, await api.askTally(q, history));
    } catch (err) {
      say({ role: 'tally', text: err instanceof Error ? err.message : String(err), tone: 'error', retry: q });
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  }

  async function sendVoice(audio: Blob) {
    setBusy(true);
    try {
      const r = await api.askVoice(audio, history);
      if (r.heard) say({ role: 'user', text: r.heard });
      took(r.heard ?? '(voice note)', r);
    } catch (err) {
      say({ role: 'tally', text: err instanceof Error ? err.message : String(err), tone: 'error' });
    } finally {
      setBusy(false);
    }
  }
  const mic = useRecorder((b) => void sendVoice(b));
  const started = useRef(false);
  useEffect(() => {
    if (voice && mic.supported && !started.current) { started.current = true; void mic.start(); }
  }, [voice, mic]);

  async function save() {
    setBusy(true);
    try {
      const r = await api.applyDrafts(drafts, op.current);
      refresh();
      if (r.done.length) say({ role: 'tally', text: `Saved: ${r.done.join('. ')}.`, tone: 'done' });
      if (r.failed.length) {
        say({ role: 'tally', text: r.failed.map((f) => f.replace(/^\w+: /, '')).join(' '), tone: 'error' });
        setDrafts((ds) => ds.filter((d) => r.failed.some((f) => f.startsWith(`${d.kind}:`))));
        op.current = opId();
      } else {
        setDrafts([]);
        toast(r.done.length === 1 ? 'Saved.' : `${r.done.length} changes saved.`);
      }
    } catch (err) {
      say({ role: 'tally', text: err instanceof Error ? err.message : String(err), tone: 'error' });
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send(text);
  }

  const blocked = drafts.some((d) => d.missing.length > 0);
  const near = text.length >= MAX_CHARS - 100;
  const draftBlock = drafts.length > 0 && (
    <div className="drafts" aria-label="Changes to check">
      <ul>
        {drafts.map((d, i) => (
          <DraftRow key={`${op.current}-${i}`} d={d} accounts={accounts} pots={pots} labels={labels.data ?? []}
            onChange={(nd) => setDrafts((ds) => ds.map((x, j) => (j === i ? nd : x)))}
            onRemove={() => setDrafts((ds) => ds.filter((_, j) => j !== i))} />
        ))}
      </ul>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn sm" type="button" disabled={busy} onClick={() => setDrafts([])}>Discard</button>
        <button className="btn primary sm grow" type="button" disabled={busy || blocked} onClick={() => void save()}>
          {blocked ? 'Answer the questions above' : drafts.length === 1 ? 'Save' : `Save ${drafts.length}`}
        </button>
      </div>
    </div>
  );
  const placed = draftAt !== null && msgs.some((m) => m.id === draftAt);
  const empty = msgs.length === 0 && !busy && !mic.recording;
  return (
    <Sheet title="Ask Tally" onClose={onClose}>
      <div className="chat">
        <div className="chat-thread" aria-live="polite">
          {empty && (
            <div className="chat-empty">
              <p className="muted small" style={{ margin: '0 0 10px' }}>Tell Tally what you spent, or ask about your money.<InfoTip>What you type or say, the names of your accounts, pots and people, and your totals (balances, spending, loans) go to Groq’s AI so it can answer. Account numbers and emails never do, and voice notes aren’t kept. Nothing is saved until you tap Save.</InfoTip></p>
              <ul className="suggest">
                {suggestions(accounts, pots).map((x) => <li key={x}><button type="button" onClick={() => void send(x)}>{x}</button></li>)}
              </ul>
            </div>
          )}
          {msgs.map((m, i) => (
            <Fragment key={m.id}>
              {m.text && (
                <div className={`bubble ${m.role}${m.tone ? ` ${m.tone}` : ''}${m.role === 'tally' && !m.tone ? ' rich-bubble' : ''}`} role={m.tone === 'error' ? 'alert' : undefined}>
                  {m.tone === 'done' && <Check size={14} />}{m.role === 'tally' && !m.tone ? <RichText text={m.text} /> : m.text}
                  {m.retry && i === msgs.length - 1 && (
                    <button type="button" className="link-btn bubble-retry" disabled={busy}
                      onClick={() => { const q = m.retry!; setMsgs((ms) => ms.filter((x) => x.id !== m.id)); void send(q, true); }}>
                      <RotateCw size={13} aria-hidden /> Try again
                    </button>
                  )}
                </div>
              )}
              {m.cards && <AskCards cards={m.cards} onOpen={onClose} />}
              {m.id === draftAt && draftBlock}
            </Fragment>
          ))}
          {!placed && draftBlock}
          {busy && <div className="bubble tally typing" role="status" aria-label="Thinking"><i /><i /><i /></div>}
          {mic.error && <div className="bubble tally error" role="alert">{mic.error}</div>}
          <div ref={end} />
        </div>

        <form className="composer" onSubmit={onSubmit}>
          {mic.recording ? (
            <div className="grow listening" role="status"><span className="rec-dot" />Listening… {mic.secs}s</div>
          ) : (
            <div className="grow composer-field">
              <textarea ref={input} rows={1} autoFocus={!voice} maxLength={MAX_CHARS} value={text}
                placeholder={drafts.length ? 'Change something, or ask…' : 'Message Tally'}
                aria-label="Tell Tally what happened" aria-describedby={near ? 'ask-count' : undefined}
                onChange={(e) => setText(e.target.value.slice(0, MAX_CHARS))}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(text); } }} />
              {near && (
                <span id="ask-count" className={`composer-count tiny${text.length >= MAX_CHARS ? ' full' : ''}`} aria-live="polite">
                  {text.length >= MAX_CHARS ? `That's the limit (${MAX_CHARS} characters). Keep it short.` : `${text.length}/${MAX_CHARS}`}
                </span>
              )}
            </div>
          )}
          {mic.supported && (
            <button type="button" className={`composer-btn${mic.recording ? ' rec' : ''}`} disabled={busy && !mic.recording}
              aria-label={mic.recording ? 'Stop recording' : 'Speak'} onClick={() => (mic.recording ? mic.stop() : void mic.start())}>
              {mic.recording ? <Square size={14} /> : <Mic size={17} />}
            </button>
          )}
          {!mic.recording && (
            <button className="composer-btn send" disabled={busy || text.trim().length < 2} aria-label="Ask"><ArrowUp size={17} /></button>
          )}
        </form>
      </div>
    </Sheet>
  );
}
