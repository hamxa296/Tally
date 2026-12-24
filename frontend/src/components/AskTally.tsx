import { Select } from './Select';
import { Fragment, useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowRightLeft, ArrowUp, ChevronRight, Keyboard, Mic, RotateCw, SquarePen, Undo2, Volume2, VolumeX, X } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import type { Account, AskCard, AskDone, AskReply, ChatTurn, Draft, Label, Part, Pot } from '../api/types';
import { AskCards, RichText } from './AskRich';
import { LabelPicker, useLabels } from './Labels';
import { refresh } from '../lib/data';
import { useFeatures } from '../lib/features';
import { useRecorder, wakeEars } from '../lib/mic';
import { pkr } from '../lib/money';
import { useSession } from '../lib/session';
import { canSpeak, speak, stopSpeaking, unlockVoice } from '../lib/voice';
import { InfoTip, Sheet } from './ui';

const MAX_CHARS = 500;

/** Starter ideas that use the user's own names and only the parts of Tally they have, so the first try just works. */
export function suggestions(accounts: Account[], pots: Pot[], has: (p: Part) => boolean): string[] {
  const acct = accounts.find((a) => !a.archived)?.name;
  if (!has('money') || !acct) return ['Lent Ali 500', 'Who owes me money?', 'Ali paid me back 200'];
  const pot = has('pots') ? pots.find((p) => p.kind === 'user' && !p.archived)?.name : undefined;
  return [`chai 120 from ${acct}${pot ? `, ${pot}` : ''}`, 'Put my last payment back in Review', 'How much can I spend a day?',
    has('loans') ? 'Who owes me money?' : 'Where did my money go this week?'];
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
    case 'change': return { title: d.title ?? 'Change', detail: d.detail ?? '' };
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
  if (d.kind === 'change') {   // already worked out to the exact payments, pot or loan: yes or no, nothing to edit
    return (
      <li className="draft-row" aria-label={title}>
        <b>{title}</b>
        {detail && <div className="small muted draft-lines">{detail}</div>}
      </li>
    );
  }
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

type Msg = {
  id: number; role: 'user' | 'tally'; text: string; tone?: 'error'; cards?: AskCard[]; done?: AskDone[]; undone?: number[]; choices?: Draft[];
  offer?: boolean; retry?: { text: string; id: string };
};
let msgSeq = 0;

/** The chat as it was left, so closing it to look at something and coming back carries on. Kept in memory only
 *  (it is about someone's money), for the person who had it. */
interface Kept { user: number; msgs: Msg[]; history: ChatTurn[]; drafts: Draft[]; draftAt: number | null; choices: Draft[] }
let kept: Kept | null = null;

/** Phases of a spoken conversation. "rest" = in talking mode, waiting for a tap. */
type Phase = 'listening' | 'thinking' | 'speaking' | 'rest';
const PHASE_TEXT: Record<Phase, string> = { listening: 'Listening', thinking: 'Thinking', speaking: 'Tap to interrupt', rest: 'Tap to talk' };

const b64 = (blob: Blob) => new Promise<string>((ok, no) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result).split(',')[1] ?? '');
  r.onerror = () => no(r.error);
  r.readAsDataURL(blob);
});

/** "Undo" for what one message did: one button, however many changes it made. */
function DoneRow({ m, busy, onUndo }: { m: Msg; busy: boolean; onUndo: (ids: number[]) => void }) {
  const done = m.done ?? [];
  const gone = (d: AskDone) => d.ids.every((i) => m.undone?.includes(i));
  const left = done.filter((d) => d.undoable && !gone(d));
  return (
    <div className="ask-done">
      {done.length > 3 && (
        <ul>{done.map((d) => <li key={d.ids[0]} className={gone(d) ? 'gone' : undefined}>{d.text}</li>)}</ul>
      )}
      {left.length > 0
        ? <button type="button" className="ask-undo" disabled={busy} onClick={() => onUndo(left.flatMap((d) => d.ids))}>
            <Undo2 size={14} aria-hidden /> {done.length > 1 ? 'Undo all' : 'Undo'}
          </button>
        : done.some(gone) && <span className="tiny muted">Undone</span>}
    </div>
  );
}

/** Ask Tally (REQ-AI-01..19): talk to it or type. It does what you clearly ask for (with Undo), checks first when
 *  something can't be undone, asks when a detail is missing, and answers questions about your money. */
export function AskTallySheet({ accounts, pots, onClose, voice = false }: { accounts: Account[]; pots: Pot[]; onClose: () => void; voice?: boolean }) {
  const { user, setUser } = useSession();
  const nav = useNavigate();
  const labels = useLabels();
  const { has } = useFeatures();
  const before = kept && kept.user === user?.id ? kept : null;
  const [text, setText] = useState('');
  const [msgs, setMsgs] = useState<Msg[]>(before?.msgs ?? []);
  const [history, setHistory] = useState<ChatTurn[]>(before?.history ?? []);
  const [drafts, setDrafts] = useState<Draft[]>(before?.drafts ?? []);
  // The drafts sit under the reply that made them, not pinned under every later message.
  const [draftAt, setDraftAt] = useState<number | null>(before?.draftAt ?? null);
  const [choices, setChoices] = useState<Draft[]>(before?.choices ?? []);
  const [busy, setBusy] = useState(false);
  const [talking, setTalking] = useState(false);
  const [phase, setPhase] = useState<Phase>('rest');
  const op = useRef(opId());
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const bars = useRef<HTMLSpanElement>(null);
  const open = useRef(true);
  const talkingNow = useRef(false);
  talkingNow.current = talking;

  // Wake the server while the user types, so the first question doesn't pay for a cold start.
  useEffect(() => { void api.assistantStatus().catch(() => undefined); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }); }, [msgs, drafts, busy, phase]);
  useEffect(() => { if (user) kept = { user: user.id, msgs, history, drafts, draftAt, choices }; }, [user, msgs, history, drafts, draftAt, choices]);
  useEffect(() => { open.current = true; return () => { open.current = false; stopSpeaking(); }; }, []);

  const say = (m: Omit<Msg, 'id'>) => { const id = ++msgSeq; setMsgs((ms) => [...ms, { ...m, id }]); return id; };
  const remember = (...turns: ChatTurn[]) => setHistory((h) => [...h, ...turns].slice(-8));
  const patchUser = useCallback(async (p: Parameters<typeof api.updateMe>[0]) => { setUser(await api.updateMe(p)); }, [setUser]);

  /** Show one answer; returns true when the chat goes on in the same mode. */
  function took(asked: string, r: AskReply): boolean {
    if (r.done.length) refresh();
    if (r.voice !== null && user) setUser({ ...user, ask_voice: r.voice });
    const spokenOnce = r.heard !== null && user?.ask_voice == null && r.voice === null && canSpeak();
    const id = say({ role: 'tally', text: r.reply ?? '', cards: r.cards.length ? r.cards : undefined, done: r.done.length ? r.done : undefined,
      choices: r.choices.length ? r.choices : undefined, offer: spokenOnce && !msgs.some((m) => m.offer) });
    setChoices(r.choices);
    if (r.drafts !== drafts) { setDrafts(r.drafts); setDraftAt(r.drafts.length ? id : null); op.current = opId(); }
    remember({ role: 'user', content: asked }, { role: 'assistant', content: [r.memo, r.reply].filter(Boolean).join(' ').slice(0, 1000) || '(nothing)' });
    if (r.open) { onClose(); nav(r.open); return false; }
    return !r.end;
  }

  async function ask(body: { text?: string; audio?: string; audio_type?: string }, id: string, spoken: boolean) {
    return api.ask({ ...body, history, waiting: drafts, choices, request_id: id, spoken });
  }

  async function send(raw: string, again?: string) {
    const q = raw.trim().slice(0, MAX_CHARS);
    if (!q || busy) return;
    if (!again) { setText(''); say({ role: 'user', text: q }); }
    setBusy(true);
    const id = again ?? opId();
    try {
      took(q, await ask({ text: q }, id, false));
    } catch (err) {
      say({ role: 'tally', text: err instanceof Error ? err.message : String(err), tone: 'error', retry: { text: q, id } });
    } finally {
      setBusy(false);
      if (!talkingNow.current) input.current?.focus();
    }
  }

  /* ---------- talking ---------- */

  const listenRef = useRef<() => void>(() => undefined);
  async function sendVoice(audio: Blob) {
    setBusy(true);
    setPhase('thinking');
    let r: AskReply;
    try {
      r = await ask({ audio: await b64(audio), audio_type: audio.type }, opId(), true);
    } catch (err) {
      say({ role: 'tally', text: err instanceof Error ? err.message : String(err), tone: 'error' });
      setBusy(false);
      setPhase('rest');
      return;
    }
    if (r.heard) say({ role: 'user', text: r.heard });
    const goOn = took(r.heard || '(voice note)', r);
    setBusy(false);
    if (!open.current || !talkingNow.current) return;
    await reply(r.say, r.lang, r.voice ?? user?.ask_voice ?? false, goOn);
  }

  /** Say the answer, then listen again: a conversation, not one question at a time. */
  async function reply(words: string | null, lang: 'en' | 'ur', aloud: boolean, goOn: boolean) {
    if (!aloud || !words) { setPhase('rest'); return; }
    setPhase('speaking');
    const finished = await speak(words, lang);
    if (!open.current || !talkingNow.current || !finished) return;
    if (goOn) listenRef.current(); else setPhase('rest');
  }

  const mic = useRecorder((b) => void sendVoice(b), {
    auto: true,
    onNothing: () => setPhase('rest'),
    onLevel: (level) => bars.current?.style.setProperty('--level', String(Math.min(1, level * 9))),
  });
  listenRef.current = () => { setPhase('listening'); void mic.start(); };

  /** Every tap on the talk button: start, finish early, or interrupt the answer and speak. */
  function tapTalk() {
    unlockVoice();
    wakeEars();
    if (!talking) { setTalking(true); listenRef.current(); return; }
    if (mic.recording) { mic.stop(); return; }
    if (phase === 'thinking') return;
    stopSpeaking();
    listenRef.current();
  }
  function type() {
    stopSpeaking();
    mic.cancel();
    setTalking(false);
    setPhase('rest');
    window.setTimeout(() => input.current?.focus(), 0);
  }
  useEffect(() => { if (mic.error) { setTalking(false); setPhase('rest'); } }, [mic.error]);

  // Opened with the microphone button by someone who talks to Tally: it is already listening.
  const started = useRef(false);
  useEffect(() => {
    if ((voice || user?.ask_voice) && mic.supported && !started.current) { started.current = true; tapTalk(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function setAloud(on: boolean, msg?: Msg) {
    if (on) unlockVoice(); else stopSpeaking();
    setMsgs((ms) => ms.map((m) => (m.offer ? { ...m, offer: false } : m)));
    try { await patchUser({ ask_voice: on }); } catch { return; }
    if (on && msg && talkingNow.current) await reply(msg.text.replace(/\*\*/g, '').replace(/PKR ([\d,.]*\d)/g, '$1 rupees'), 'en', true, true);
  }

  /* ---------- yes, one of these, and undo ---------- */

  async function carryOut(ds: Draft[], label: string) {
    stopSpeaking();
    setBusy(true);
    say({ role: 'user', text: label });
    try {
      const r = await api.applyDrafts(ds, op.current);
      op.current = opId();
      refresh();
      if (r.done.length) {
        const line = r.done.map((x) => (/[.!?]$/.test(x) ? x : `${x}.`)).join(' ');
        say({ role: 'tally', text: line, done: r.actions });
        remember({ role: 'user', content: label }, { role: 'assistant', content: `[Tally did: ${line}]`.slice(0, 1000) });
      }
      if (r.failed.length) say({ role: 'tally', text: r.failed.join(' '), tone: 'error' });
      setChoices([]);
      setDrafts((all) => (r.failed.length ? all.filter((d) => r.failed.some((f) => f.startsWith(`${d.title ?? d.kind[0].toUpperCase() + d.kind.slice(1)}:`))) : []));
    } catch (err) {
      say({ role: 'tally', text: err instanceof Error ? err.message : String(err), tone: 'error' });
    } finally {
      setBusy(false);
    }
  }

  /** Tapping one of "which one?": done at once, unless that one needs a yes. */
  function choose(c: Draft) {
    setMsgs((ms) => ms.map((m) => (m.choices ? { ...m, choices: undefined } : m)));
    setChoices([]);
    if (c.ask || c.missing.length) {
      const id = say({ role: 'tally', text: c.ask ? `${c.title}. ${c.ask}` : 'One more thing before I do it.' });
      setDrafts([c]);
      setDraftAt(id);
      return;
    }
    void carryOut([c], c.title ?? 'That one');
  }

  async function undo(m: Msg, ids: number[]) {
    setBusy(true);
    try {
      const r = await api.undoAsk(ids);
      refresh();
      setMsgs((ms) => ms.map((x) => (x.id === m.id ? { ...x, undone: [...(x.undone ?? []), ...r.undone] } : x)));
      if (r.problems.length) say({ role: 'tally', text: r.problems.join(' '), tone: 'error' });
      if (r.text) remember({ role: 'user', content: 'undo that' }, { role: 'assistant', content: `[Tally did: ${r.text}]` });
    } catch (err) {
      say({ role: 'tally', text: err instanceof Error ? err.message : String(err), tone: 'error' });
    } finally {
      setBusy(false);
    }
  }

  function startOver() {
    stopSpeaking();
    mic.cancel();
    setMsgs([]); setHistory([]); setDrafts([]); setDraftAt(null); setChoices([]); setPhase('rest');
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send(text);
  }

  const blocked = drafts.some((d) => d.missing.length > 0);
  const near = text.length >= MAX_CHARS - 100;
  const onlyChanges = drafts.every((d) => d.kind === 'change');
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
        <button className="btn sm" type="button" disabled={busy} onClick={() => setDrafts([])}>{onlyChanges ? 'Leave it' : 'Discard'}</button>
        <button className="btn primary sm grow" type="button" disabled={busy || blocked}
          onClick={() => void carryOut(drafts, onlyChanges ? 'Yes, do it' : 'Save it')}>
          {blocked ? 'Answer the questions above' : onlyChanges ? 'Yes, do it' : drafts.length === 1 ? 'Save' : `Save ${drafts.length}`}
        </button>
      </div>
    </div>
  );
  const placed = draftAt !== null && msgs.some((m) => m.id === draftAt);
  const empty = msgs.length === 0 && !busy;
  const aloud = !!user?.ask_voice;
  return (
    <Sheet title="Ask Tally" onClose={onClose} actions={<>
      {msgs.length > 0 && <button type="button" className="icon-btn" aria-label="New chat" title="New chat" onClick={startOver}><SquarePen size={17} /></button>}
      {canSpeak() && mic.supported && (
        <button type="button" className="icon-btn" aria-pressed={aloud} aria-label="Reply out loud" title={aloud ? 'Replies out loud' : 'Replies in text only'}
          onClick={() => void setAloud(!aloud)}>{aloud ? <Volume2 size={18} /> : <VolumeX size={18} />}</button>
      )}
    </>}>
      <div className="chat">
        <div className="chat-thread" aria-live="polite">
          {empty && (
            <div className="chat-empty">
              <p className="muted small" style={{ margin: '0 0 10px' }}>Tell Tally what happened, what to change, or ask about your money.<InfoTip>When you clearly ask for something, Tally does it and you can undo it. It checks with you first when something can’t be undone. What you type or say, the names of your accounts, pots and people, and your totals (balances, spending, loans) go to Groq’s AI so it can answer. Account numbers and emails never do, and voice notes aren’t kept.</InfoTip></p>
              <ul className="suggest">
                {suggestions(accounts, pots, has).map((x) => <li key={x}><button type="button" onClick={() => void send(x)}>{x}</button></li>)}
              </ul>
            </div>
          )}
          {msgs.map((m, i) => (
            <Fragment key={m.id}>
              {m.text && (
                <div className={`bubble ${m.role}${m.tone ? ` ${m.tone}` : ''}${m.role === 'tally' && !m.tone ? ' rich-bubble' : ''}`} role={m.tone === 'error' ? 'alert' : undefined}>
                  {m.role === 'tally' && !m.tone ? <RichText text={m.text} /> : m.text}
                  {m.retry && i === msgs.length - 1 && (
                    <button type="button" className="link-btn bubble-retry" disabled={busy}
                      onClick={() => { const q = m.retry!; setMsgs((ms) => ms.filter((x) => x.id !== m.id)); void send(q.text, q.id); }}>
                      <RotateCw size={13} aria-hidden /> Try again
                    </button>
                  )}
                </div>
              )}
              {m.done && <DoneRow m={m} busy={busy} onUndo={(ids) => void undo(m, ids)} />}
              {m.cards && <AskCards cards={m.cards} onOpen={onClose} />}
              {m.choices && i === msgs.length - 1 && (
                <ul className="ask-choices" aria-label="Which one?">
                  {m.choices.map((c) => (
                    <li key={`${c.title}${c.detail}${JSON.stringify(c.change)}`}>
                      <button type="button" disabled={busy} onClick={() => choose(c)}>
                        <span className="grow"><b>{c.title}</b>{c.detail && <span className="tiny muted">{c.detail}</span>}</span>
                        <ChevronRight size={16} className="muted" aria-hidden />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {m.offer && (
                <div className="ask-offer" role="group" aria-label="Spoken replies">
                  <span className="grow">Want me to reply out loud?</span>
                  <button type="button" className="btn sm" onClick={() => void setAloud(false)}>No</button>
                  <button type="button" className="btn primary sm" onClick={() => void setAloud(true, m)}>Yes</button>
                </div>
              )}
              {m.id === draftAt && draftBlock}
            </Fragment>
          ))}
          {!placed && draftBlock}
          {busy && <div className="bubble tally typing" role="status" aria-label="Thinking"><i /><i /><i /></div>}
          {mic.error && <div className="bubble tally error" role="alert">{mic.error}</div>}
          <div ref={end} />
        </div>

        {talking ? (
          <div className={`talk is-${phase}`}>
            <button type="button" className="icon-btn" aria-label="Type instead" onClick={type}><Keyboard size={19} /></button>
            <button type="button" className="talk-main" onClick={tapTalk} disabled={phase === 'thinking'}
              aria-label={mic.recording ? 'Stop recording' : phase === 'speaking' ? 'Interrupt and talk' : 'Talk'}>
              {phase === 'rest' ? <Mic size={24} /> : <span className="talk-bars" ref={bars} aria-hidden><i /><i /><i /><i /><i /></span>}
            </button>
            <button type="button" className="icon-btn" aria-label="Stop talking" onClick={type}><X size={19} /></button>
            <div className="talk-text small muted" role="status">{PHASE_TEXT[phase]}</div>
          </div>
        ) : (
          <form className="composer" onSubmit={onSubmit}>
            <div className="grow composer-field">
              <textarea ref={input} rows={1} autoFocus={!voice} maxLength={MAX_CHARS} value={text}
                placeholder={drafts.length ? 'Yes, no, or change something' : 'Message Tally'}
                aria-label="Tell Tally what happened" aria-describedby={near ? 'ask-count' : undefined}
                onChange={(e) => setText(e.target.value.slice(0, MAX_CHARS))}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(text); } }} />
              {near && (
                <span id="ask-count" className={`composer-count tiny${text.length >= MAX_CHARS ? ' full' : ''}`} aria-live="polite">
                  {text.length >= MAX_CHARS ? `That's the limit (${MAX_CHARS} characters). Keep it short.` : `${text.length}/${MAX_CHARS}`}
                </span>
              )}
            </div>
            {mic.supported && !text.trim()
              ? <button type="button" className="composer-btn send" disabled={busy} aria-label="Talk" onClick={tapTalk}><Mic size={17} /></button>
              : <button className="composer-btn send" disabled={busy || !text.trim()} aria-label="Ask"><ArrowUp size={17} /></button>}
          </form>
        )}
      </div>
    </Sheet>
  );
}
