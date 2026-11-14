import { useMemo, useState, type FormEvent } from 'react';
import { HandCoins, Plus, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { LoanDirection, Pot, RegisteredLoan, Transaction } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { dayLabel } from '../lib/dates';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { potColor } from '../lib/pots';
import { Avatar, ErrorNote, PageHead, Sheet, Skeleton, useToast } from '../components/ui';
import { dueLabel, todayISO } from './Plan';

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
  const [person, setPerson] = useState(loan?.person ?? '');
  const [amount, setAmount] = useState(loan?.amount ?? '');
  const [started, setStarted] = useState(loan ? isoDay(loan.started_at) : todayISO());
  const [due, setDue] = useState(loan ? isoDay(loan.due_at) : '');
  const [pot, setPot] = useState<number | ''>(loan?.pot_id ?? '');
  const [note, setNote] = useState(loan?.note ?? '');
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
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
        await api.createLoan({ direction, person: person.trim(), amount: a, started_at: startOfDay(started), due_at: due ? startOfDay(due) : null, pot_id: pot === '' ? null : pot, note: note || null });
        toast(direction === 'borrowed' ? `Recorded: you owe ${person.trim()} ${pkr(a)}` : `Recorded: ${person.trim()} owes you ${pkr(a)}`);
      }
      refresh();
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
        <label className="field">{direction === 'borrowed' ? 'Borrowed from' : 'Lent to'}
          <input className="input" required maxLength={120} value={person} onChange={(e) => setPerson(e.target.value)} placeholder="Ali, Ammi, Hassan…" />
        </label>
        <div className="row wrap" style={{ gap: 12 }}>
          <label className="field grow">Amount (PKR)<input className="input" inputMode="decimal" required value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="5,000" /></label>
          {!loan && <label className="field grow">Date<input className="input" type="date" value={started} max={todayISO()} onChange={(e) => setStarted(e.target.value)} /></label>}
          <label className="field grow">Due (optional)<input className="input" type="date" value={due} onChange={(e) => setDue(e.target.value)} /></label>
        </div>
        <label className="field">{w.pot} (optional)
          <select className="input" value={pot} onChange={(e) => setPot(e.target.value ? +e.target.value : '')}>
            <option value="">No pot</option>
            {choices.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <span className="tiny muted">{w.potHelp}</span>
        </label>
        <label className="field">Note (optional)<input className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="For the trip, books…" /></label>
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || !person.trim() || !amount}>{loan ? 'Save' : 'Add loan'}</button>
      </form>
    </Sheet>
  );
}

function LoanSheet({ loan, pots, onClose }: { loan: RegisteredLoan; pots: Pot[]; onClose: () => void }) {
  const toast = useToast();
  const w = WORDS[loan.direction];
  const txns = useLoad(() => api.transactions(undefined, 200));
  const [amount, setAmount] = useState(loan.outstanding);
  const [day, setDay] = useState(todayISO());
  const [txn, setTxn] = useState<number | ''>('');
  const [edit, setEdit] = useState(false);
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
      await api.addLoanPayment(loan.id, txn === '' ? { amount: a!, paid_at: startOfDay(day) } : { transaction_id: txn, amount: a ?? undefined });
      refresh();
      toast('Repayment recorded');
      onClose();
    } catch (err) { setError(err); setBusy(false); }
  }

  if (edit) return <LoanForm loan={loan} pots={pots} onClose={onClose} />;
  return (
    <Sheet title={`${loan.direction === 'borrowed' ? 'From' : 'To'} ${loan.person}`} onClose={onClose}>
      <div className="stack">
        <div className="row">
          <span className="grow"><span className="small muted">{w.tag}</span><div className="amt" style={{ fontSize: 24 }}>{pkr(loan.outstanding)}</div></span>
          <span className="small muted" style={{ textAlign: 'right' }}>of {pkr(loan.amount)}<br />{loan.pot_name ? `Pot: ${loan.pot_name}` : ''}</span>
        </div>
        {loan.note && <div className="small muted">{loan.note}</div>}
        {loan.payments.length > 0 && (
          <div className="list card">
            {loan.payments.map((p) => (
              <div key={p.id} className="item">
                <span className="grow">{pkr(p.amount)}<div className="sub">{dayLabel(p.paid_at)}{p.transaction_id ? ' · from a transaction' : ''}</div></span>
                <button className="icon-btn" aria-label="Remove this repayment" onClick={async () => { await api.deleteLoanPayment(loan.id, p.id); refresh(); onClose(); }}><Trash2 size={16} /></button>
              </div>
            ))}
          </div>
        )}
        {!loan.settled && (
          <form className="stack card pad" onSubmit={pay}>
            <b>{w.repay}</b>
            <label className="field">Match a transaction (optional)
              <select className="input" value={txn} onChange={(e) => { const v = e.target.value ? +e.target.value : ''; setTxn(v); const t = matching.find((x) => x.id === v); if (t) setAmount(fromPaisa(Math.min(toPaisa(t.amount), toPaisa(loan.outstanding)))); }}>
                <option value="">Type it in instead</option>
                {matching.map((t) => <option key={t.id} value={t.id}>{dayLabel(t.occurred_at)} · {t.counterparty ?? 'Transaction'} · {pkr(t.amount)}</option>)}
              </select>
            </label>
            <div className="row wrap" style={{ gap: 12 }}>
              <label className="field grow">Amount<input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
              {txn === '' && <label className="field grow">Date<input className="input" type="date" value={day} max={todayISO()} onChange={(e) => setDay(e.target.value)} /></label>}
            </div>
            <ErrorNote error={error} />
            <button className="btn primary block" disabled={busy}>Record repayment</button>
          </form>
        )}
        <div className="row" style={{ gap: 8 }}>
          <button className="btn grow" onClick={() => setEdit(true)}>Edit</button>
          <button className="btn danger" onClick={async () => {
            if (!window.confirm(`Delete the loan with ${loan.person}? Its repayments are deleted too.`)) return;
            await api.deleteLoan(loan.id); refresh(); toast('Loan deleted'); onClose();
          }}><Trash2 size={15} /> Delete</button>
        </div>
      </div>
    </Sheet>
  );
}

function LoanRow({ l, pots, onOpen }: { l: RegisteredLoan; pots: Pot[]; onOpen: () => void }) {
  const paid = toPaisa(l.amount) ? Math.round((toPaisa(l.paid) / toPaisa(l.amount)) * 100) : 0;
  const pot = pots.find((p) => p.id === l.pot_id);
  const due = l.due_at ? dueLabel(isoDay(l.due_at)) : null;
  return (
    <button className="item" style={{ display: 'block', textAlign: 'left' }} onClick={onOpen}>
      <div className="row">
        <Avatar name={l.person} />
        <span className="grow"><b>{l.person}</b>
          <div className="sub row" style={{ gap: 6 }}>
            {pot && <><span className="swatch" style={{ background: potColor(pot, pots) }} />{pot.name} · </>}
            {l.settled ? WORDS[l.direction].settled : `${pkr(l.paid)} of ${pkr(l.amount)} back`}
            {!l.settled && due && <span style={due.includes('overdue') ? { color: 'var(--danger)', fontWeight: 600 } : undefined}> · {due}</span>}
          </div>
        </span>
        {l.settled ? <span className="pill ok">Settled</span> : <span className="amt">{pkr(l.outstanding)}</span>}
      </div>
      {!l.settled && <div className="bar" style={{ marginTop: 8 }}><div style={{ width: `${paid}%` }} /></div>}
    </button>
  );
}

export default function Loans() {
  const toast = useToast();
  const loans = useLoad(api.loans);
  const pots = useLoad(api.pots);
  const legacy = useLoad(api.loansFromTransactions);
  const [sheet, setSheet] = useState<null | 'new' | { open: RegisteredLoan }>(null);
  const all = loans.data?.loans ?? [];
  const sections: LoanDirection[] = ['borrowed', 'lent'];

  return (
    <div className="page" style={{ maxWidth: 820 }}>
      <PageHead back="/more" eyebrow="Who owes who" title="Loans"
        actions={<button className="btn primary" onClick={() => setSheet('new')}><Plus size={17} /> New loan</button>} />
      <ErrorNote error={loans.error} />
      {!loans.data || !pots.data ? <Skeleton h={120} n={2} /> : (
        <div className="stack">
          <div className="grid cols-2">
            <div className="card pad row"><span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><HandCoins size={18} /></span>
              <span><span className="small muted">You owe</span><div className="amt" style={{ fontSize: 22 }}>{pkr(loans.data.i_owe)}</div></span></div>
            <div className="card pad row"><span className="tile-icon"><HandCoins size={18} /></span>
              <span><span className="small muted">Owed to you</span><div className="amt in" style={{ fontSize: 22 }}>{pkr(loans.data.owed_to_me)}</div></span></div>
          </div>

          {sections.map((d) => {
            const list = all.filter((l) => l.direction === d);
            return (
              <section key={d}>
                <h2>{WORDS[d].title}</h2>
                {list.length ? (
                  <div className="card list">{list.map((l) => <LoanRow key={l.id} l={l} pots={pots.data!} onOpen={() => setSheet({ open: l })} />)}</div>
                ) : (
                  <p className="small muted">{d === 'borrowed' ? 'Nothing borrowed. Add a loan when someone lends you money, and pick the pot it sits in.' : 'Nobody owes you anything right now.'}</p>
                )}
              </section>
            );
          })}

          {(legacy.data?.length ?? 0) > 0 && (
            <section>
              <h2 className="row"><span className="grow">Not on your loans list yet</span>
                <button className="btn sm primary" onClick={async () => {
                  const r = await api.adoptLoans(); refresh();
                  toast(`${r.loans_created} loan${r.loans_created === 1 ? '' : 's'} added, ${r.repayments_linked} repayment${r.repayments_linked === 1 ? '' : 's'} matched${r.left_unlinked ? `; ${r.left_unlinked} need sorting again in Transactions` : ''}`);
                }}>Add them to loans</button></h2>
              <div className="card list">
                {legacy.data!.map((l) => (
                  <div key={l.name + l.counterparty_id} className="item">
                    <Avatar name={l.name} />
                    <span className="grow"><b>{l.name}</b><div className="sub">Lent {pkr(l.lent)} · repaid {pkr(l.repaid)}</div></span>
                    {toPaisa(l.outstanding) > 0 ? <span className="amt">{pkr(l.outstanding)}</span> : <span className="pill ok">Settled</span>}
                  </div>
                ))}
              </div>
              <p className="tiny muted">Payments sorted as a loan before loans had details. Money you sent becomes a loan you gave; money back is matched to that person’s loan. Anything that fits no loan can be re-sorted with its details from Transactions.</p>
            </section>
          )}
        </div>
      )}
      {sheet === 'new' && pots.data && <LoanForm pots={pots.data} onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === 'object' && pots.data && <LoanSheet loan={sheet.open} pots={pots.data} onClose={() => setSheet(null)} />}
    </div>
  );
}
