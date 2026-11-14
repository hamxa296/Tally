import { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import type { LoanAction, RegisteredLoan, Suggestion, Transaction } from '../api/types';
import { useLoad } from '../lib/data';
import { pkr, toPaisa } from '../lib/money';

export interface LoanChoice { action: LoanAction | null; loanId: number | null; person: string; due: string }

const words = (s: string | null | undefined) => new Set((s ?? '').toLowerCase().replace(/[^\p{L}\p{N} ]/gu, ' ').split(/\s+/).filter((w) => w.length > 1));
const samePerson = (l: RegisteredLoan, t: Transaction) => {
  if (l.counterparty_id && t.counterparty_id) return l.counterparty_id === t.counterparty_id;
  const a = words(l.person), b = words(t.counterparty);
  return a.size > 0 && b.size > 0 && ([...a].every((w) => b.has(w)) || [...b].every((w) => a.has(w)));
};

/** REQ-LON-09: a transaction sorted as a loan says which kind, and who; it is then on the Loans page. */
export function useLoanChoice(t: Transaction, sug?: Suggestion) {
  const [c, setC] = useState<LoanChoice>({
    action: sug?.loan_action ?? null, loanId: sug?.loan_id ?? null, person: t.counterparty ?? '', due: '',
  });
  return [c, setC] as const;
}

export function loanReady(c: LoanChoice) {
  return c.action === 'repay' ? c.loanId != null : c.action != null && c.person.trim() !== '';
}

export function sortLoan(t: Transaction, c: LoanChoice, potId: number) {
  return api.sortAsLoan(t.id, {
    action: c.action!, pot_id: potId, loan_id: c.action === 'repay' ? c.loanId : null,
    person: c.action === 'repay' ? null : c.person.trim(), due_at: c.action !== 'repay' && c.due ? `${c.due}T12:00:00+05:00` : null,
  });
}

export function LoanFields({ t, c, onChange }: { t: Transaction; c: LoanChoice; onChange: (c: LoanChoice) => void }) {
  const out = t.direction === 'debit';
  const all = useLoad(api.loans);
  const amount = toPaisa(t.amount) - toPaisa(t.fee || '0');
  // money out repays what you borrowed; money in is someone repaying what you lent
  const open = useMemo(() => (all.data?.loans ?? []).filter((l) => !l.settled && l.direction === (out ? 'borrowed' : 'lent')
    && toPaisa(l.outstanding) >= amount).sort((a, b) => Number(samePerson(b, t)) - Number(samePerson(a, t))), [all.data, out, amount, t]);
  useEffect(() => {
    if (c.action === 'repay' && c.loanId == null && open.length && samePerson(open[0], t)) onChange({ ...c, loanId: open[0].id });
  }, [c, open, t, onChange]);
  const options: [LoanAction, string, string][] = out
    ? [['lend', 'I lent it', 'Someone now owes you'], ['repay', 'Paying back a loan', 'Money you borrowed']]
    : [['borrow', 'I borrowed it', 'You now owe someone'], ['repay', 'I was paid back', 'Money you lent']];
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="chips" role="radiogroup" aria-label="Which kind of loan">
        {options.map(([a, label, hint]) => (
          <button key={a} type="button" role="radio" aria-checked={c.action === a} title={hint}
            className={`chip${c.action === a ? ' on' : ''}`} onClick={() => onChange({ ...c, action: a })}>{label}</button>
        ))}
      </div>
      {c.action === 'repay' && (
        open.length ? (
          <label className="field">Which loan?
            <select className="input" value={c.loanId ?? ''} onChange={(e) => onChange({ ...c, loanId: e.target.value ? +e.target.value : null })}>
              <option value="">Choose a loan</option>
              {open.map((l) => <option key={l.id} value={l.id}>{l.person} · {pkr(l.outstanding)} still owed</option>)}
            </select>
          </label>
        ) : (
          <div className="soft small">No open loan {out ? 'you borrowed' : 'you gave'} is big enough for this. Add the original loan on the Loans page first, or choose “{out ? 'I lent it' : 'I borrowed it'}”.</div>
        )
      )}
      {c.action && c.action !== 'repay' && (
        <div className="row wrap" style={{ gap: 10 }}>
          <label className="field grow">{c.action === 'lend' ? 'Lent to' : 'Borrowed from'}
            <input className="input" maxLength={120} value={c.person} onChange={(e) => onChange({ ...c, person: e.target.value })} />
          </label>
          <label className="field">Due back (optional)
            <input className="input" type="date" value={c.due} onChange={(e) => onChange({ ...c, due: e.target.value })} />
          </label>
        </div>
      )}
    </div>
  );
}
