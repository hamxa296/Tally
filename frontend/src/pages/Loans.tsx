import { Select } from '../components/Select';
import { DateField } from '../components/DateField';
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ChevronDown, ChevronUp, Bell, Mic, Plus, Share2, Trash2 } from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';
import { api } from '../api/client';
import type { LoanDirection, LoanPayment, Person, ReviewAction, Pot, RegisteredLoan, Transaction } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { dayLabel } from '../lib/dates';
import { useFeatures } from '../lib/features';
import { useHome } from '../lib/home';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { potColor } from '../lib/pots';
import { Avatar, ConfirmSheet, ErrorNote, InfoTip, Money, Sheet, Skeleton, TallyMark, useToast } from '../components/ui';
import { AskSheets, HomeHead, useHidden } from '../components/HomeHead';
import { dueLabel, todayISO } from './Plan';
import { PersonPicker, looksLike, nameWords, type PersonPick } from '../components/PersonPicker';

const fromPaisa = (p: number) => (p / 100).toFixed(2);
const isoDay = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' }) : '');
const startOfDay = (d: string) => (d ? `${d}T12:00:00+05:00` : undefined);

const WORDS: Record<LoanDirection, { title: string; tag: string; pot: string; potHelp: string; repay: string; settled: string }> = {
  borrowed: {
    title: 'You borrowed', tag: 'You owe', pot: 'Money kept in pot',
    potHelp: 'That pot then shows how much of it you still owe.', repay: 'Record a payment you made', settled: 'Paid back',
  },
  lent: {
    title: 'You lent', tag: 'Owes you', pot: 'Came out of pot',
    potHelp: 'Optional, for your own record.', repay: 'Record money they paid back', settled: 'Repaid',
  },
};

function LoanForm({ loan, pots, onClose }: { loan?: RegisteredLoan; pots: Pot[]; onClose: () => void }) {
  const toast = useToast();
  const [direction, setDirection] = useState<LoanDirection>(loan?.direction ?? 'borrowed');
  const [who, setWho] = useState<PersonPick>(loan ? { id: loan.person_id ?? null, name: loan.person } : null);
  const person = who?.name ?? '';
  const [amount, setAmount] = useState(loan?.amount ?? '');
  const [started, setStarted] = useState(loan ? isoDay(loan.started_at) : todayISO());
  const [due, setDue] = useState(loan ? isoDay(loan.due_at) : '');
  const [pot, setPot] = useState<number | ''>(loan?.pot_id ?? '');
  const [note, setNote] = useState(loan?.note ?? '');
  const [claim, setClaim] = useState(false);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const withPots = useFeatures().has('pots');
  const w = WORDS[direction];
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const a = parseAmount(amount);
    if (!a) { setError(new Error('Enter an amount greater than zero.')); return; }
    setBusy(true);
    try {
      if (loan) {
        await api.updateLoan(loan.id, { person: person.trim(), amount: a, due_at: due ? startOfDay(due) : null, pot_id: pot === '' ? null : pot, note: note || null });
        toast('Loan updated');
      } else {
        await api.createLoan({ direction, person: person.trim(), amount: a, started_at: startOfDay(started), due_at: due ? startOfDay(due) : null, pot_id: pot === '' ? null : pot, note: note || null, kind: direction === 'lent' && claim ? 'claim' : 'loan' });
        toast(direction === 'borrowed' ? `Recorded: you owe ${person.trim()} ${pkr(a)}` : `Recorded: ${person.trim()} owes you ${pkr(a)}`);
      }
      refresh('data');
      onClose();
    } catch (err) { setError(err); setBusy(false); }
  }

  return (
    <Sheet title={loan ? 'Edit loan' : 'New loan'} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        {!loan && (
          <div className="chips" role="radiogroup" aria-label="Which way">
            <button type="button" role="radio" aria-checked={direction === 'borrowed'} className={`chip${direction === 'borrowed' ? ' on' : ''}`} onClick={() => setDirection('borrowed')}>I borrowed</button>
            <button type="button" role="radio" aria-checked={direction === 'lent'} className={`chip${direction === 'lent' ? ' on' : ''}`} onClick={() => setDirection('lent')}>I lent</button>
          </div>
        )}
        {!loan && direction === 'lent' && (
          <label className="row small" style={{ gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={claim} onChange={(e) => setClaim(e.target.checked)} />
            <span className="grow">Paid for a society, work or a group</span>
            <InfoTip>Money you spent on their behalf, to be paid back. Like a loan, it isn't counted as your spending.</InfoTip>
          </label>
        )}
        <PersonPicker value={who} onChange={setWho} label={direction === 'borrowed' ? 'Borrowed from' : 'Lent to'} placeholder="Ali, Ammi, Hassan…" />
        <div className="row wrap" style={{ gap: 12 }}>
          <label className="field grow">Amount (PKR)<input className="input" inputMode="decimal" required value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="5,000" /></label>
          {!loan && <div className="field grow">Date<DateField value={started} onChange={setStarted} max={todayISO()} label="Date" /></div>}
          <div className="field grow">Due (optional)<DateField value={due} onChange={setDue} placeholder="No due date" label="Due" clearable /></div>
        </div>
        {withPots && <label className="field">{w.pot} (optional)
          <Select className="input" value={pot} onChange={(e) => setPot(e.target.value ? +e.target.value : '')}>
            <option value="">No pot</option>
            {choices.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </label>}
        <label className="field">Note (optional)<input className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="For the trip, books…" /></label>
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || !person.trim() || !amount}>{loan ? 'Save' : 'Add loan'}</button>
      </form>
    </Sheet>
  );
}

/** REQ-P2P-04: what a linked person added or changed, for this side to confirm, correct or remove. */
interface ReviewItem { key: string; loan: RegisteredLoan; pay?: LoanPayment; settled?: { loan: RegisteredLoan; pay: LoanPayment }[] }

function reviewItems(all: RegisteredLoan[]): ReviewItem[] {
  const out: ReviewItem[] = [];
  const groups = new Map<string, ReviewItem>();
  for (const l of all) {
    if (l.review) out.push({ key: `l${l.id}`, loan: l });
    for (const p of l.payments) {
      if (!p.review) continue;
      if (p.review === 'confirm' && p.settlement_group) {   // one settle-up, shown once (REQ-LON-14)
        const g = groups.get(p.settlement_group);
        if (g) g.settled!.push({ loan: l, pay: p });
        else { const it = { key: `g${p.settlement_group}`, loan: l, settled: [{ loan: l, pay: p }] }; groups.set(p.settlement_group, it); out.push(it); }
      } else out.push({ key: `p${p.id}`, loan: l, pay: p });
    }
  }
  return out;
}

/** A linked person settled everything up with one payment: one card, the money that moved, and the loans it cleared. */
function SettleCard({ it }: { it: ReviewItem }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const parts = it.settled!;
  const who = it.loan.person;
  const cash = toPaisa(parts[0].pay.settlement_cash ?? '0');
  const go = async (action: ReviewAction) => {
    setBusy(true); setError(undefined);
    try { for (const x of parts) await api.reviewLoan(x.loan.id, action, undefined, x.pay.id); refresh('data'); toast(action === 'confirm' ? 'Confirmed' : `Told ${who}`); }
    catch (e) { setError(e); setBusy(false); }
  };
  return (
    <div className="review-row" data-testid="review-item">
      <span className="review-dot" aria-hidden />
      <div className="review-text">
      <div className="review-title">{who} settled up · {parts.length} {parts.length === 1 ? 'loan' : 'loans'} cleared</div>
      <div className="review-sub">{cash > 0 ? `${who} paid you ${pkr(fromPaisa(cash))}` : cash < 0 ? `You paid ${who} ${pkr(fromPaisa(-cash))}` : 'No money changed hands'}{parts.length > 1 ? '; the rest was balanced against each other' : ''}</div>
      <button type="button" className="link-btn quiet review-more" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? <ChevronUp size={14} /> : <ChevronDown size={14} />} {open ? 'Hide loans' : 'Show loans'}
      </button>
      {open && (
        <ul className="small" style={{ margin: '6px 0 0', paddingLeft: 18 }}>
          {parts.map((x) => (
            <li key={x.pay.id}>{x.loan.direction === 'borrowed' ? `You owed ${who}` : `${who} owed you`} {pkr(x.pay.amount)}{x.loan.note ? ` · ${x.loan.note}` : ''} · cleared</li>
          ))}
        </ul>
      )}
      </div>
      <div className="review-actions">
        <button className="btn sm primary" disabled={busy} onClick={() => go('confirm')}>That’s right</button>
        <button className="btn sm soft" disabled={busy} onClick={() => go('remove')}>Didn’t happen</button>
      </div>
      {error ? <div className="review-err"><ErrorNote error={error} /></div> : null}
    </div>
  );
}

function ReviewCard({ it }: { it: ReviewItem }) {
  const toast = useToast();
  const { loan: l, pay } = it;
  const [amount, setAmount] = useState('');
  const [fixing, setFixing] = useState(false);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const state = pay ? pay.review : l.review;
  const go = async (action: ReviewAction, amt?: string) => {
    setBusy(true); setError(undefined);
    try { await api.reviewLoan(l.id, action, amt, pay?.id); refresh('data'); toast(action === 'propose' ? `Sent to ${l.person}` : 'Done'); }
    catch (e) { setError(e); setBusy(false); }
  };
  const side = l.direction === 'borrowed' ? `You owe ${l.person}` : `${l.person} owes you`;
  let title: string;
  if (state === 'waiting') {
    title = `You said ${pkr((pay ? pay.proposed_amount : l.proposed_amount) ?? '0')}${pay ? ' for a repayment' : ''}. Waiting for ${l.person}`;
  } else if (pay) {
    title = state === 'proposal'
      ? `${l.person} says the repayment was ${pkr(pay.proposed_amount ?? '0')}, not ${pkr(pay.amount)}`
      : l.direction === 'borrowed' ? `${l.person} says you paid back ${pkr(pay.amount)}` : `${l.person} says they paid you back ${pkr(pay.amount)}`;
  } else {
    title = state === 'notice' || state === 'proposal' ? (l.review_note ?? '') : `${l.review_note ?? `${l.person} added this loan`} · ${l.direction === 'borrowed' ? 'you owe them' : 'they owe you'} ${pkr(l.amount)}`;
  }
  return (
    <div className="review-row" data-testid="review-item">
      <span className="review-dot" aria-hidden />
      <div className="review-text">
        <div className="review-title">{title}{pay?.note ? ` · ${pay.note}` : !pay && l.note ? ` · ${l.note}` : ''}</div>
        {!pay && state !== 'confirm' && <div className="review-sub">{side} {pkr(l.amount)}</div>}
      </div>
      <div className="review-actions">
        {state === 'confirm' && !fixing && <>
          <button className="btn sm primary" disabled={busy} onClick={() => go('confirm')}>That’s right</button>
          {l.linked && <button className="btn sm" disabled={busy} onClick={() => setFixing(true)}>Wrong amount</button>}
          <button className="btn sm soft" disabled={busy} onClick={() => go('remove')}>{pay ? 'Didn’t happen' : 'Not mine'}</button>
        </>}
        {state === 'confirm' && fixing && <>
          <input className="input" style={{ maxWidth: 140 }} inputMode="decimal" placeholder="PKR 0" aria-label="Right amount" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <button className="btn sm primary" disabled={busy || !parseAmount(amount)} onClick={() => go('propose', parseAmount(amount) ?? undefined)}>Send to {l.person}</button>
          <button className="btn sm soft" onClick={() => setFixing(false)}>Cancel</button>
        </>}
        {state === 'proposal' && <>
          <button className="btn sm primary" disabled={busy} onClick={() => go('accept')}>Accept {pkr((pay ? pay.proposed_amount : l.proposed_amount) ?? '0')}</button>
          <button className="btn sm" disabled={busy} onClick={() => go('keep')}>Keep {pkr(pay ? pay.amount : l.amount)}</button>
        </>}
        {state === 'notice' && <button className="btn sm" disabled={busy} onClick={() => go('ok')}>OK</button>}
      </div>
      {error ? <div className="review-err"><ErrorNote error={error} /></div> : null}
    </div>
  );
}

function LoanSheet({ loan, pots, onClose }: { loan: RegisteredLoan; pots: Pot[]; onClose: () => void }) {
  const toast = useToast();
  const { has } = useFeatures();
  const money = has('money');
  const w = WORDS[loan.direction];
  const txns = useLoad(() => api.transactions(undefined, 200), [], 'txns:all:200', { skip: !money });
  const [amount, setAmount] = useState(loan.outstanding);
  const [day, setDay] = useState(todayISO());
  const [txn, setTxn] = useState<number | ''>('');
  const [label, setLabel] = useState('');
  const [edit, setEdit] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [offline, setOffline] = useState(false);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const linked = new Set(loan.payments.map((p) => p.transaction_id));
  // Money out repays what you borrowed; money in is someone repaying you. Nothing is linked on its own.
  const matching = useMemo(() => (txns.data ?? []).filter((t: Transaction) =>
    t.direction === (loan.direction === 'borrowed' ? 'debit' : 'credit') && !linked.has(t.id)).slice(0, 40), [txns.data, loan]);

  async function pay(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const a = parseAmount(amount);
      if (txn === '' && !a) throw new Error('Enter an amount greater than zero.');
      await api.addLoanPayment(loan.id, txn === '' ? { amount: a!, paid_at: startOfDay(day), note: label || undefined } : { transaction_id: txn, amount: a ?? undefined, note: label || undefined });
      refresh('data');
      toast('Repayment recorded');
      onClose();
    } catch (err) { setError(err); setBusy(false); }
  }

  if (edit) return <LoanForm loan={loan} pots={pots} onClose={onClose} />;
  if (confirmDelete) return <DeleteLoanSheet loan={loan} onClose={() => setConfirmDelete(false)} onDone={onClose} />;
  if (offline) return (
    <ConfirmSheet title="Mark as settled?" action="Mark settled" onClose={() => setOffline(false)}
      body={<>The {pkr(loan.outstanding)} {loan.direction === 'lent' ? `${loan.person} still owes` : `you still owe ${loan.person}`} is marked as paid outside Tally, in cash or somewhere Tally doesn’t track. Your {has('pots') ? 'pots and accounts' : 'accounts'} don’t change.</>}
      onConfirm={async () => { await api.addLoanPayment(loan.id, { amount: loan.outstanding, paid_at: startOfDay(todayISO()), note: OFFLINE_NOTE }); refresh('data'); toast('Marked as settled'); onClose(); }} />
  );
  return (
    <Sheet title={`${loan.direction === 'borrowed' ? 'From' : 'To'} ${loan.person}`} onClose={onClose}>
      <div className="stack">
        <div className="row">
          <span className="grow"><span className="small muted">{w.tag}</span><div className="amt" style={{ fontSize: 24 }}>{pkr(loan.outstanding)}</div></span>
          <span className="small muted" style={{ textAlign: 'right' }}>of {pkr(loan.amount)}<br />{loan.pot_name && has('pots') ? `Pot: ${loan.pot_name}` : ''}</span>
        </div>
        {loan.note && <div className="small muted">{loan.note}</div>}
        {loan.payments.length > 0 && (
          <div className="list card">
            {loan.payments.map((p) => (
              <div key={p.id} className="item">
                <span className="grow">{pkr(p.amount)}<div className="sub">{dayLabel(p.paid_at)}{p.transaction_id ? ' · from a transaction' : ''}{p.note ? ` · ${p.note}` : ''}</div></span>
                <button className="icon-btn" aria-label="Remove this repayment" onClick={async () => { await api.deleteLoanPayment(loan.id, p.id); refresh('data'); onClose(); }}><Trash2 size={16} /></button>
              </div>
            ))}
          </div>
        )}
        {!loan.settled && (
          <form className="stack card pad" onSubmit={pay}>
            <b>{w.repay}</b>
            {money && <label className="field">Match a transaction (optional)
              <Select className="input" value={txn} onChange={(e) => { const v = e.target.value ? +e.target.value : ''; setTxn(v); const t = matching.find((x) => x.id === v); if (t) setAmount(fromPaisa(toPaisa(t.amount) - toPaisa(t.fee || '0'))); }}>
                <option value="">Type it in instead</option>
                {matching.map((t) => <option key={t.id} value={t.id}>{dayLabel(t.occurred_at)} · {t.counterparty ?? 'Transaction'} · {pkr(t.amount)}</option>)}
              </Select>
            </label>}
            <div className="row wrap" style={{ gap: 12 }}>
              <label className="field grow">Amount<input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
              {txn === '' && <div className="field grow">Date<DateField value={day} onChange={setDay} max={todayISO()} label="Date" /></div>}
            </div>
            {(() => { const extra = (toPaisa(parseAmount(amount) ?? '0')) - toPaisa(loan.outstanding); return extra > 0 ? (
              <span className="tiny muted" role="status">That’s {pkr(fromPaisa(extra))} more than is left. The loan is paid off and the {pkr(fromPaisa(extra))} shows as {loan.direction === 'lent' ? `what you owe ${loan.person}` : `${loan.person} owing you`} until it’s settled.</span>) : null; })()}
            <label className="field">Label (optional)<input className="input" maxLength={300} value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Burger at Tuck, rent share…" /></label>
            <ErrorNote error={error} />
            <button className="btn primary block" disabled={busy}>Record repayment</button>
            {money && <button type="button" className="link-btn" style={{ alignSelf: 'center' }} onClick={() => setOffline(true)}>Settled outside Tally? Mark it settled</button>}
          </form>
        )}
        <div className="row" style={{ gap: 8 }}>
          <button className="btn grow" onClick={() => setEdit(true)}>Edit</button>
          <button className="btn danger" onClick={() => setConfirmDelete(true)}><Trash2 size={15} /> Delete</button>
        </div>
      </div>
    </Sheet>
  );
}

/** Asks before a loan goes, in the app's own sheet. Repayments recorded against it go with it. */
function DeleteLoanSheet({ loan, onClose, onDone }: { loan: RegisteredLoan; onClose: () => void; onDone?: () => void }) {
  const toast = useToast();
  const money = useFeatures().has('money');
  return (
    <ConfirmSheet title={`Delete this loan?`} action="Delete loan" onClose={onClose}
      body={<>{loan.direction === 'borrowed' ? 'You borrowed' : 'You lent'} {pkr(loan.amount)} {loan.direction === 'borrowed' ? 'from' : 'to'} {loan.person}{loan.payments.length ? `, with ${loan.payments.length} repayment${loan.payments.length === 1 ? '' : 's'}` : ''}. It comes off your loans{money && (loan.transaction_id || loan.payments.some((p) => p.transaction_id)) ? ', and the payments sorted as it go back to Review to sort again' : ''}.</>}
      onConfirm={async () => { await api.deleteLoan(loan.id); refresh('data'); toast('Loan deleted'); (onDone ?? onClose)(); }} />
  );
}

function LoanRow({ l, pots, onOpen, onDelete }: { l: RegisteredLoan; pots: Pot[]; onOpen: () => void; onDelete: () => void }) {
  const paid = toPaisa(l.amount) ? Math.round((toPaisa(l.paid) / toPaisa(l.amount)) * 100) : 0;
  const pot = pots.find((p) => p.id === l.pot_id);
  const due = l.due_at ? dueLabel(isoDay(l.due_at)) : null;
  const what = l.direction === 'borrowed' ? 'You borrowed' : l.kind === 'claim' ? 'You paid for them' : 'You lent';
  const late = !!due && due.includes('overdue');
  // One quiet line under the amount: how much is back once something is, otherwise what it was for and when.
  const meta = toPaisa(l.paid) > 0 && !l.settled ? `${pkr(l.paid)} of ${pkr(l.amount)} back` : [l.note, pot?.name, dayLabel(l.started_at)].filter(Boolean).join(' · ');
  return (
    <div className="loan-item">
      <button className="loan-row" onClick={onOpen}>
        <span className="loan-top">
          <span className="grow" style={{ minWidth: 0 }}>
            <span className="loan-what">{what} {pkr(l.amount)}</span>
            <span className="loan-meta ellipsis">{pot && <span className="swatch" style={{ background: potColor(pot, pots) }} />}{meta}{!l.settled && due && <span className={`due-chip${late ? ' late' : ''}`}>{due}</span>}</span>
          </span>
          {l.settled ? <span className="loan-left muted">Settled</span> : <span className="loan-left"><span className="num">{pkr(l.outstanding).replace('PKR ', '')}</span><span className="tiny muted">left</span></span>}
        </span>
        {!l.settled && paid > 0 && <span className="loan-bar"><span style={{ width: `${paid}%` }} /></span>}
      </button>
      <button type="button" className="loan-del" aria-label={`Delete loan of ${pkr(l.amount)}`} onClick={onDelete}><Trash2 size={16} /></button>
    </div>
  );
}

interface Group { key: string; name: string; loans: RegisteredLoan[]; owe: number; owed: number; net: number; open: boolean; linked?: boolean }

/** REQ-LON-12: loans stacked under the person, with one net figure. Same person means the same person_id. */
function groupByPerson(all: RegisteredLoan[]): Group[] {
  const by = new Map<string, Group>();
  for (const l of all) {
    const key = l.person_id != null ? `p${l.person_id}` : `n${l.person.toLowerCase()}`;
    const g = by.get(key) ?? { key, name: l.person, loans: [], owe: 0, owed: 0, net: 0, open: false };
    g.loans.push(l);
    const left = toPaisa(l.outstanding);
    if (l.direction === 'borrowed') g.owe += left; else g.owed += left;
    by.set(key, g);
  }
  const list = [...by.values()].map((g) => ({ ...g, net: g.owed - g.owe, open: g.owe + g.owed > 0 }));
  list.forEach((g) => g.loans.sort((a, b) => Number(a.settled) - Number(b.settled) || b.started_at.localeCompare(a.started_at)));
  return list.sort((a, b) => Number(b.open) - Number(a.open) || Math.abs(b.net) - Math.abs(a.net) || a.name.localeCompare(b.name));
}

function PersonSheet({ g, people, onClose }: { g: Group; people: Person[]; onClose: () => void }) {
  const toast = useToast();
  const money = useFeatures().has('money');
  const me = people.find((x) => `p${x.id}` === g.key);
  const [name, setName] = useState(g.name);
  const [into, setInto] = useState<number | ''>('');
  const [clearing, setClearing] = useState(false);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  if (!me) return <Sheet title={g.name} onClose={onClose}><p className="muted">This person has no saved entry yet.</p></Sheet>;
  if (clearing) return <NotLoansSheet person={me} onClose={() => setClearing(false)} onDone={onClose} />;
  // people who look like the same person come first in the merge list
  const others = people.filter((x) => x.id !== me.id).sort((a, b) => Number(looksLike(b.name, me.name)) - Number(looksLike(a.name, me.name)) || a.name.localeCompare(b.name));
  const act = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true); setError(undefined);
    try { await fn(); refresh('data'); toast(done); onClose(); } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Sheet title={g.name} onClose={onClose}>
      <div className="stack">
        <label className="field">Name<input className="input" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></label>
        <button className="btn primary block" disabled={busy || !name.trim() || name.trim() === me.name} onClick={() => act(() => api.renamePerson(me.id, name.trim()), 'Renamed')}>Rename</button>
        {others.length > 0 && (
          <div className="card pad stack">
            <b>Same person as someone else?</b>
            <span className="small muted">Moves {me.name}’s loans to them<InfoTip>Moves all of {me.name}’s loans onto the person you pick, then removes this entry.</InfoTip></span>
            <Select className="input" aria-label="Merge into" value={into} onChange={(e) => setInto(e.target.value ? Number(e.target.value) : '')}>
              <option value="">Choose a person</option>
              {others.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
            <button className="btn block" disabled={busy || into === ''} onClick={() => act(() => api.mergePerson(me.id, into as number), 'Merged')}>Merge</button>
          </div>
        )}
        <LinkBox me={me} />
        {!me.linked && (
          <div className="card pad stack">
            <b>{money ? 'Not a loan at all?' : `Remove ${me.name}?`}</b>
            <span className="small muted">{money ? `For a shop, a fee or a mistake. ${me.name}’s loans are removed, and payments sorted as them go back to Review to sort again.` : 'Added by mistake? Their loans go too.'}</span>
            <button className="btn danger block" disabled={busy} onClick={() => setClearing(true)}>{money ? 'Not a loan' : 'Remove'}</button>
          </div>
        )}
        <ErrorNote error={error} />
      </div>
    </Sheet>
  );
}

/** "Not a loan": removes the person and their loans, and sends their payments back to Review. */
function NotLoansSheet({ person, onClose, onDone }: { person: { id: number; name: string }; onClose: () => void; onDone?: () => void }) {
  const toast = useToast();
  const money = useFeatures().has('money');
  return (
    <ConfirmSheet title={money ? `${person.name} isn’t a loan?` : `Remove ${person.name}?`} action={money ? 'Remove and send back' : 'Remove'}
      body={money ? <>{person.name} and their loans come off this page. Payments sorted as them go back to Review, where you can sort them as spending or income.</> : <>{person.name} and all their loans are deleted.</>}
      onClose={onClose}
      onConfirm={async () => {
        const r = await api.notLoans(person.id);
        refresh('data');
        toast(r.sent_to_review && money ? `${r.sent_to_review} payment${r.sent_to_review === 1 ? '' : 's'} back in Review` : `${person.name} removed`);
        (onDone ?? onClose)();
      }} />
  );
}

/** REQ-P2P-01: pair once with this person's own Tally. */
function LinkBox({ me }: { me: Person }) {
  const toast = useToast();
  const [unlink, setUnlink] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState<unknown>();
  const url = token ? `${window.location.origin}/pair/${token}` : '';
  if (me.linked) {
    return (
      <div className="card pad stack">
        <b>Linked with {me.name}’s Tally</b>
        <span className="small muted">Linked<InfoTip>Loans and repayments with {me.name} show up on both sides for the other to confirm.</InfoTip></span>
        <button className="btn soft" onClick={() => setUnlink(true)}>Unlink</button>
        {unlink && <ConfirmSheet title={`Unlink from ${me.name}?`} body="You each keep your own copy of your loans." action="Unlink" onClose={() => setUnlink(false)}
          onConfirm={async () => { await api.unpairPerson(me.id); refresh('data'); toast('Unlinked'); setUnlink(false); }} />}
        <ErrorNote error={error} />
      </div>
    );
  }
  return (
    <div className="card pad stack" data-testid="link-box">
      <b>Does {me.name} use Tally?</b>
      <span className="small muted">Link once, and loans sync both ways.</span>
      {!token ? <button className="btn" onClick={async () => { try { setToken((await api.invitePerson(me.id)).token); } catch (e) { setError(e); } }}>Get link and QR code</button> : (
        <>
          <div style={{ background: '#fff', padding: 10, borderRadius: 8, alignSelf: 'center' }}><QRCodeSVG value={url} size={150} /></div>
          <input className="input" readOnly value={url} aria-label="Link for them" onFocus={(e) => e.currentTarget.select()} />
          <button className="btn" onClick={async () => { try { await navigator.clipboard.writeText(url); toast('Link copied'); } catch { toast('Select the link and copy it'); } }}>Copy link</button>
        </>
      )}
      <ErrorNote error={error} />
    </div>
  );
}

/** What a person owes, as a message to send them (REQ-LON-16): the total and what each part was for. */
export function owedMessage(g: { name: string; net: number; loans: RegisteredLoan[] }): string {
  const lines = g.loans.filter((l) => !l.settled && l.direction === 'lent')
    .map((l) => `• ${pkr(l.outstanding)}${l.note ? ` for ${l.note.replace(/^Share of /, 'your share of ')}` : ''} (${new Date(l.started_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })})`);
  const first = g.name.split(' ')[0];
  return [`Hi ${first}, a quick reminder: you owe me ${pkr(fromPaisa(g.net))}.`, ...(lines.length > 1 || g.loans.some((l) => l.note) ? lines : [])].join('\n');
}

function ShareOwed({ g }: { g: Group }) {
  const toast = useToast();
  const send = async () => {
    const text = owedMessage(g);
    try {
      if (navigator.share) { await navigator.share({ text }); return; }
    } catch (e) { if ((e as Error).name === 'AbortError') return; }
    try { await navigator.clipboard.writeText(text); toast('Message copied. Paste it in WhatsApp.'); } catch { toast(text); }
  };
  return <button type="button" className="btn sm" onClick={send}><Share2 size={15} /> Ask {g.name.split(' ')[0]} to pay</button>;
}

function PersonCard({ g, pots, open, toggle, onOpen, onEdit, onDelete }: { g: Group; pots: Pot[]; open: boolean; toggle: () => void; onOpen: (l: RegisteredLoan) => void; onEdit: () => void; onDelete: (l: RegisteredLoan) => void }) {
  const both = g.owe > 0 && g.owed > 0;
  const headline = !g.open ? 'All settled' : g.net > 0 ? `Owes you ${pkr(fromPaisa(g.net))}` : g.net < 0 ? `You owe ${pkr(fromPaisa(-g.net))}` : 'Even';
  const latest = g.loans[0];
  const openLoans = g.loans.filter((l) => !l.settled);
  const extra = openLoans.find((l) => l.note === EXTRA_NOTE);
  const sub = extra && openLoans.length === 1
    ? `Paid ${pkr(extra.outstanding)} more than ${extra.direction === 'borrowed' ? 'they owed' : 'you owed'}`
    : both ? `They owe ${pkr(fromPaisa(g.owed))}, you owe ${pkr(fromPaisa(g.owe))}`
    : [g.open ? `${openLoans.length} open ${openLoans.length === 1 ? 'loan' : 'loans'}` : `${g.loans.length} ${g.loans.length === 1 ? 'loan' : 'loans'}`, latest ? dayLabel(latest.started_at) : null].filter(Boolean).join(' · ');
  const amount = pkr(fromPaisa(Math.abs(g.net))).replace('PKR ', '');
  const toast = useToast();
  const { has } = useFeatures();
  const [settling, setSettling] = useState(false);
  const personId = g.loans.find((l) => l.person_id != null)?.person_id ?? null;
  // Settled loans fold away under the open ones, so a person with history doesn't fill the page.
  const settled = g.open ? g.loans.filter((l) => l.settled) : [];
  const shown = g.open ? openLoans : g.loans;
  const [history, setHistory] = useState(false);
  return (
    <div className={`person${open ? ' open' : ''}`} data-testid="person-card">
      {settling && personId != null && (
        <ConfirmSheet title={`Settle everything with ${g.name}?`} action="Mark all settled" onClose={() => setSettling(false)}
          body={<>{both ? `They owe ${pkr(fromPaisa(g.owed))} and you owe ${pkr(fromPaisa(g.owe))}` : g.owed > 0 ? `They owe ${pkr(fromPaisa(g.owed))}` : `You owe ${pkr(fromPaisa(g.owe))}`}. All of it is marked as paid{has('money') ? ` outside Tally, in cash or somewhere Tally doesn’t track. Your ${has('pots') ? 'pots and accounts' : 'accounts'} don’t change.` : ' back.'}</>}
          onConfirm={async () => { const r = await api.settleOffline(personId); refresh('data'); toast(`Settled with ${g.name}${r.cleared > 1 ? ` · ${r.cleared} loans cleared` : ''}`); setSettling(false); }} />
      )}
      <button type="button" className="person-row" aria-expanded={open} onClick={toggle}>
        <Avatar name={g.name} size={44} />
        <span className="grow" style={{ minWidth: 0 }}>
          <span className="person-name"><span className="ellipsis">{g.name}</span>{g.linked && <span className="linked-tag" title="Linked with their own Tally: loans sync both ways">Synced</span>}</span>
          <span className="person-sub ellipsis">{sub}</span>
        </span>
        <span className="sr-only">{headline}</span>
        <span className="person-side" aria-hidden>
          <span className={`num${g.net > 0 ? ' pos' : ''}`}>{g.open && g.net !== 0 ? (g.net < 0 ? `−${amount}` : amount) : '—'}</span>
          <span className="person-sub">{!g.open ? 'settled' : g.net > 0 ? 'owes you' : g.net < 0 ? 'you owe' : 'even'}</span>
        </span>
      </button>
      {open && <div className="person-body">
        <div className="loan-list">{shown.map((l) => <LoanRow key={l.id} l={l} pots={pots} onOpen={() => onOpen(l)} onDelete={() => onDelete(l)} />)}</div>
        {settled.length > 0 && (
          <>
            <button type="button" className="history-toggle" aria-expanded={history} onClick={() => setHistory(!history)}>
              <span className="grow">{settled.length} settled {settled.length === 1 ? 'loan' : 'loans'}</span>
              {history ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
            </button>
            {history && <div className="loan-list settled-list">{settled.map((l) => <LoanRow key={l.id} l={l} pots={pots} onOpen={() => onOpen(l)} onDelete={() => onDelete(l)} />)}</div>}
          </>
        )}
        <div className="row wrap person-acts" style={{ gap: 8 }}>
          {openLoans.length === 1 && <button type="button" className="btn sm" onClick={() => onOpen(openLoans[0])}>Record a payment</button>}
          {g.net > 0 && !g.linked && <ShareOwed g={g} />}
          {openLoans.length > 1 && personId != null && <button type="button" className="btn sm" onClick={() => setSettling(true)}>Mark all settled</button>}
          <button type="button" className="btn sm" onClick={onEdit} aria-label={`Manage ${g.name}`}>Manage</button>
        </div>
      </div>}
    </div>
  );
}

const EXTRA_NOTE = 'Paid back more than was owed';
const OFFLINE_NOTE = 'Settled outside Tally';

/** Names that read like a shop or a fee, not a friend: a card payee such as "GHULAM ISHAQ KHAN IN SWABI PK". */
const BUSINESS = new Set(['store', 'stores', 'shop', 'mart', 'traders', 'enterprises', 'pvt', 'ltd', 'limited', 'company', 'restaurant', 'cafe', 'hotel', 'bakery', 'pharmacy', 'medical', 'foods', 'centre', 'center', 'services', 'electronics', 'mobile', 'supermarket', 'fuel', 'petroleum', 'station', 'motors', 'books', 'institute', 'university', 'school', 'college', 'hospital', 'bank', 'online', 'www', 'com', 'pk', 'pak', 'karachi', 'lahore', 'islamabad', 'rawalpindi', 'swabi', 'peshawar', 'topi']);
export function looksLikeShop(name: string) {
  const ws = nameWords(name);
  const caps = name === name.toUpperCase() && /[A-Z]/.test(name);
  return ws.some((w) => BUSINESS.has(w)) && (caps || ws.length >= 3) || (caps && ws.length >= 5);
}

const DISMISSED = 'tally.loans.tidy';
const dismissed = (): string[] => { try { return JSON.parse(localStorage.getItem(DISMISSED) ?? '[]'); } catch { return []; } };

/** A short list of fixes the page can spot itself: the same friend twice, or a shop on the list. */
function TidyUp({ people }: { people: Person[] }) {
  const toast = useToast();
  const [gone, setGone] = useState<string[]>(dismissed);
  const [clear, setClear] = useState<Person | null>(null);
  const [busy, setBusy] = useState(false);
  const items = useMemo(() => {
    const out: { key: string; kind: 'same' | 'shop'; a: Person; b?: Person }[] = [];
    for (const a of people) {
      if (!a.linked && looksLikeShop(a.name)) out.push({ key: `shop:${a.id}`, kind: 'shop', a });
    }
    for (const a of people) for (const b of people) {
      if (a.id >= b.id || !looksLike(a.name, b.name)) continue;
      // keep the shorter, friendlier name; the longer one is usually the bank's full name
      const [keep, from] = a.name.length <= b.name.length ? [a, b] : [b, a];
      if (from.linked) continue;
      out.push({ key: `same:${from.id}:${keep.id}`, kind: 'same', a: from, b: keep });
    }
    return out.filter((x) => !gone.includes(x.key));
  }, [people, gone]);
  if (!items.length) return null;
  const hide = (k: string) => { const n = [...gone, k]; setGone(n); localStorage.setItem(DISMISSED, JSON.stringify(n)); };
  const merge = async (from: Person, into: Person) => {
    setBusy(true);
    try { await api.mergePerson(from.id, into.id); refresh('data'); toast(`Merged into ${into.name}`); }
    catch (e) { toast(e instanceof Error ? e.message : 'That didn’t work'); } finally { setBusy(false); }
  };
  return (
    <section className="tidy" aria-label="Tidy up">
      <div className="section-head"><span className="section-title">Worth a look</span></div>
      <div className="card list">
        {items.map((x) => (
          <div key={x.key} className="item old-loan tidy-item">
            <Avatar name={x.a.name} />
            <span className="grow" style={{ minWidth: 0 }}>
              {x.kind === 'same'
                ? <><b className="ellipsis" style={{ display: 'block' }}>{x.a.name}</b><span className="sub">Same person as {x.b!.name}?</span></>
                : <><b className="ellipsis" style={{ display: 'block' }}>{x.a.name}</b><span className="sub">Looks like a shop or a fee, not a person</span></>}
            </span>
            <span className="tidy-acts">
              <button className="btn sm ghost" disabled={busy} onClick={() => hide(x.key)}>{x.kind === 'same' ? 'No' : 'Keep'}</button>
              {x.kind === 'same'
                ? <button className="btn sm primary" disabled={busy} onClick={() => merge(x.a, x.b!)}>Merge</button>
                : <button className="btn sm primary" disabled={busy} onClick={() => setClear(x.a)}>Not a loan</button>}
            </span>
          </div>
        ))}
      </div>
      {clear && <NotLoansSheet person={clear} onClose={() => setClear(null)} />}
    </section>
  );
}

type OldRow = Awaited<ReturnType<typeof api.loansFromTransactions>>[number];

/** Payments sorted as "loan" before loans had details, or left behind when their loan was deleted.
 * Each is either put with the right person (picked, never the bank's name by itself) or sent back to
 * Review to be sorted again. Folded away by default: it is a one-time clean-up, not part of the page. */
function OldLoans({ rows }: { rows: OldRow[] }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [adding, setAdding] = useState<OldRow | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (key: string, f: () => Promise<string>) => {
    setBusy(key);
    try { toast(await f()); refresh('data'); } catch (e) { toast(e instanceof Error ? e.message : 'That didn’t work'); } finally { setBusy(null); }
  };
  const backToReview = (rs: OldRow[]) => run('all', async () => {
    const ids = rs.flatMap((r) => r.transaction_ids);
    for (const id of ids) await api.unassign(id);
    return `${ids.length} payment${ids.length === 1 ? '' : 's'} back in Review`;
  });
  const clearAll = () => run('all', async () => {
    const r = await api.hideOldLoans(rows.flatMap((x) => x.transaction_ids));
    return `Cleared ${r.hidden} payment${r.hidden === 1 ? '' : 's'}. They stay sorted as they were.`;
  });
  return (
    <section className="old-loans" aria-label="Old loan sorts to check">
      <div className="old-bar">
        <button type="button" className="old-head" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span className="section-title grow">Old loan sorts to check</span>
          <span className="old-count">{rows.length}</span>
          {open ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
        </button>
        {!open && <button type="button" className="btn sm ghost" disabled={!!busy} onClick={clearAll}>Clear</button>}
      </div>
      {open && <>
        <p className="small muted old-loans-note">Sorted as a loan before loans had names, or left over from a deleted loan. Put each with the right person, send it back to Review if it isn’t a loan, or clear them to take them off this page and leave them as they are.</p>
        <div className="card list">
          {rows.map((l) => {
            const key = l.name + l.counterparty_id + l.transaction_ids.join(',');
            const lent = toPaisa(l.lent) > 0, back = toPaisa(l.repaid) > 0;
            return (
              <div key={key} className="item old-loan">
                <Avatar name={l.name} />
                <span className="grow" style={{ minWidth: 0 }}><b className="ellipsis" style={{ display: 'block' }}>{l.name}</b>
                  <div className="sub">{[lent ? `You sent ${pkr(l.lent)}` : null, back ? `${pkr(l.repaid)} came in` : null].filter(Boolean).join(' · ')} · {l.transaction_ids.length} {l.transaction_ids.length === 1 ? 'payment' : 'payments'}</div>
                </span>
                <div className="old-loan-acts">
                  <button className="btn sm ghost" disabled={!!busy} aria-label={`${l.name} is not a loan`} onClick={() => backToReview([l])}>Not a loan</button>
                  <button className="btn sm primary" disabled={!!busy} aria-label={`Put ${l.name} with a person`} onClick={() => setAdding(l)}>Add to…</button>
                </div>
              </div>
            );
          })}
        </div>
        <button className="btn sm old-all" disabled={!!busy} onClick={clearAll}>Clear {rows.length > 1 ? `all ${rows.length}` : 'this'}</button>
      </>}
      {adding && <AdoptSheet row={adding} onClose={() => setAdding(null)} />}
    </section>
  );
}

function AdoptSheet({ row, onClose }: { row: OldRow; onClose: () => void }) {
  const toast = useToast();
  const [who, setWho] = useState<PersonPick>(null);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const onlyIn = toPaisa(row.lent) === 0;
  const go = async () => {
    setBusy(true); setError(undefined);
    try {
      const r = await api.adoptLoans(row.transaction_ids, who);
      refresh('data');
      toast([r.loans_created ? `${r.loans_created} loan${r.loans_created === 1 ? '' : 's'} added` : null,
        r.repayments_linked ? `${r.repayments_linked} repayment${r.repayments_linked === 1 ? '' : 's'} added` : null,
        r.left_unlinked ? `${r.left_unlinked} back in Review (no loan to go on)` : null].filter(Boolean).join(', ') || 'Done');
      onClose();
    } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Sheet title="Whose is this?" onClose={onClose}>
      <div className="stack">
        <p className="small muted" style={{ margin: 0 }}>
          {onlyIn ? `${pkr(row.repaid)} came in. It counts as a repayment on their open loan; if they have none, it goes back to Review.`
            : `You sent ${pkr(row.lent)}${toPaisa(row.repaid) > 0 ? ` and ${pkr(row.repaid)} came back` : ''}.`}
        </p>
        <PersonPicker value={who} onChange={setWho} payee={row.name} label="Person" />
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || !who} onClick={go}>{who ? `Add to ${who.name}` : 'Choose a person'}</button>
      </div>
    </Sheet>
  );
}

/** Loans as the front page, for someone who only uses Tally for loans: Home's greeting and black card,
 * with the one number that matters to them. */
function LoansFront({ owed, owe, onNew }: { owed: string; owe: string; onNew: () => void }) {
  const home = useHome();
  const { hide, button } = useHidden();
  const [ask, setAsk] = useState(false);
  const [params, setParams] = useSearchParams();
  // The installed app's shortcuts (REQ-PWA-01) land here instead of on Home.
  useEffect(() => {
    const o = params.get('open');
    if (!o) return;
    if (o === 'ask') setAsk(true); else if (o === 'cash') onNew();
    params.delete('open'); setParams(params, { replace: true });
  }, [params, setParams, onNew]);
  const a = toPaisa(owed), b = toPaisa(owe), net = a - b;
  const canAsk = !!home.data?.assistant.available;
  return (
    <>
      <section className="balance-card" data-tour="loans-balance">
        <div className="stack" style={{ gap: 4 }}>
          <div className="bc-top"><span className="bc-label">{net > 0 ? 'You’re owed' : net < 0 ? 'You owe' : 'All square'}</span>{button}</div>
          <Money value={fromPaisa(Math.abs(net))} className={`bc-amount${hide ? ' hidden' : ''}`} count />
        </div>
        {a > 0 && b > 0 && (
          <div className="stack" style={{ gap: 10 }}>
            <div className="bc-split" aria-hidden><span style={{ flex: a, background: '#F5F5F2' }} /><span style={{ flex: b, background: 'var(--cta)' }} /></div>
            <div className="bc-foot"><span>Owed to you {pkr(owed)}</span><span>You owe {pkr(owe)}</span></div>
          </div>
        )}
      </section>
      <div className="home-actions" data-tour="loans-new">
        <button onClick={onNew} aria-label="New loan" title="New loan"><span className="ha-icon cta"><Plus size={28} strokeWidth={2.4} /></span></button>
        {canAsk && <button onClick={() => setAsk(true)} aria-label="Ask Tally" title="Ask Tally"><span className="ha-icon"><Mic size={26} /></span></button>}
      </div>
      {ask && home.data && <AskSheets home={home.data} onClose={() => setAsk(false)} />}
    </>
  );
}

const NO_POTS: Pot[] = [];

export default function Loans() {
  const { has } = useFeatures();
  const front = !has('money');
  const loans = useLoad(api.loans, [], 'loans');
  const potList = useLoad(api.pots, [], 'pots', { skip: !has('pots') });
  const pots = { data: has('pots') ? potList.data : NO_POTS };
  const legacy = useLoad(api.loansFromTransactions, [], 'loans-legacy', { skip: front });
  const openNew = useCallback(() => setSheet('new'), []);
  const [sheet, setSheet] = useState<null | 'new' | { open: RegisteredLoan } | { del: RegisteredLoan }>(null);
  const all = loans.data?.loans ?? [];
  const [opened, setOpened] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<Group | null>(null);
  const [showSettled, setShowSettled] = useState(false);
  const people = useLoad(api.people, [], 'people');
  const toReview = reviewItems(all);
  const toAnswer = toReview.filter((it) => it.settled || (it.pay ? it.pay.review : it.loan.review) !== 'waiting').length;
  const linked = useMemo(() => new Set((people.data ?? []).filter((x) => x.linked).map((x) => `p${x.id}`)), [people.data]);
  const groups = useMemo(() => groupByPerson(all).map((g) => ({ ...g, linked: linked.has(g.key) })), [all, linked]);

  return (
    <div className={front ? 'page home loans-front' : 'page'}>
      {front ? <><h1 className="sr-only">Loans</h1><HomeHead /></> : (
        <header className="page-head" style={{ alignItems: 'center' }}>
          <div className="titles"><h1>Loans</h1></div>
          <button className="fab-sm" aria-label="New loan" onClick={openNew}><Plus size={22} strokeWidth={2.2} /></button>
        </header>
      )}
      {toReview.length > 0 && (
        <section className="review-box" aria-label="To review">
          <div className="review-head">
            <span className="review-bell" aria-hidden><Bell size={16} /></span>
            <b className="grow">To review</b>
            {toAnswer > 0 && <span className="review-count">{toAnswer}</span>}
          </div>
          <div className="review-list">{toReview.map((it) => it.settled ? <SettleCard key={it.key} it={it} /> : <ReviewCard key={it.key} it={it} />)}</div>
        </section>
      )}
      <ErrorNote error={loans.error} />
      {!loans.data || !pots.data ? <Skeleton h={120} n={2} /> : (
        <div className="stack">
          {front ? <LoansFront owed={loans.data.owed_to_me} owe={loans.data.i_owe} onNew={openNew} /> : (
            <div className="loan-sum">
              <div><span className="loan-sum-label">Owed to you</span><Money value={loans.data.owed_to_me} className="loan-sum-amt pos" /></div>
              <div><span className="loan-sum-label">You owe</span><Money value={loans.data.i_owe} className="loan-sum-amt" /></div>
            </div>
          )}

          {people.data && <TidyUp people={people.data} />}

          {(['open', 'settled'] as const).map((which) => {
            const gs = groups.filter((g) => (which === 'open') === g.open);
            if (which === 'settled' && !gs.length) return null;
            const folded = which === 'settled' && !showSettled;
            return (
              <section key={which}>
                {which === 'open'
                  ? <div className="section-head"><span className="section-title">People</span></div>
                  : <button type="button" className="old-head" aria-expanded={!folded} onClick={() => setShowSettled(!showSettled)}>
                      <span className="section-title grow">Settled up</span>
                      <span className="old-count">{gs.length}</span>
                      {folded ? <ChevronDown size={18} /> : <ChevronUp size={18} />}
                    </button>}
                {folded ? null : gs.length ? (
                  <div className="people">
                    {gs.map((g) => (
                      <PersonCard key={g.key} g={g} pots={pots.data!} open={opened.has(g.key)}
                        toggle={() => setOpened((o) => { const n = new Set(o); if (n.has(g.key)) n.delete(g.key); else n.add(g.key); return n; })}
                        onOpen={(l) => setSheet({ open: l })} onEdit={() => setEditing(g)} onDelete={(l) => setSheet({ del: l })} />
                    ))}
                  </div>
                ) : (
                  <div className="empty" style={{ padding: '28px 0' }}>
                    <div className="ring" style={{ width: 72, height: 72 }}><TallyMark size={32} /></div>
                    <p className="muted small" style={{ margin: 0 }}>Nobody owes anybody. Tap + when you lend or borrow.</p>
                  </div>
                )}
              </section>
            );
          })}

          {!front && (legacy.data?.length ?? 0) > 0 && <OldLoans rows={legacy.data!} />}
        </div>
      )}
      {editing && people.data && <PersonSheet g={editing} people={people.data} onClose={() => setEditing(null)} />}
      {sheet === 'new' && pots.data && <LoanForm pots={pots.data} onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === 'object' && 'open' in sheet && pots.data && <LoanSheet loan={sheet.open} pots={pots.data} onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === 'object' && 'del' in sheet && <DeleteLoanSheet loan={sheet.del} onClose={() => setSheet(null)} />}
    </div>
  );
}
