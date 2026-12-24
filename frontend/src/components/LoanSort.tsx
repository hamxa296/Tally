import { Select } from './Select';
import { DateField, isoIn } from './DateField';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import type { LoanAction, RegisteredLoan, Suggestion, Transaction } from '../api/types';
import { useLoad } from '../lib/data';
import { useFeatures } from '../lib/features';
import { pkr, toPaisa } from '../lib/money';
import { potLabel } from '../lib/pots';
import { PersonPicker, type PersonPick } from './PersonPicker';

const fromPaisa = (p: number) => (p / 100).toFixed(2);

/** 'claim' (REQ-LON-15): paid on behalf of a society, work or a group, who will pay it back. Sent as lend + kind claim. */
/** extra: when a repayment is more than is owed, 'owe' records the extra as owed back, 'keep' puts it in extraPot
 *  (null = the same pot as the repayment). */
export interface LoanChoice { action: LoanAction | 'claim' | null; loanId: number | null; who: PersonPick; due: string; settleWith?: number | null; extra?: 'owe' | 'keep'; extraPot?: number | null }

const words = (s: string | null | undefined) => new Set((s ?? '').toLowerCase().replace(/[^\p{L}\p{N} ]/gu, ' ').split(/\s+/).filter((w) => w.length > 1));
const samePerson = (l: RegisteredLoan, t: Transaction) => {
  if (l.counterparty_id && t.counterparty_id) return l.counterparty_id === t.counterparty_id;
  const a = words(l.person), b = words(t.counterparty);
  return a.size > 0 && b.size > 0 && ([...a].every((w) => b.has(w)) || [...b].every((w) => a.has(w)));
};

/** REQ-LON-09: a transaction sorted as a loan says which kind, and who; it is then on the Loans page. */
export function loanChoiceFrom(_t: Transaction, sug?: Suggestion): LoanChoice {
  return {
    action: sug?.loan_action === 'settle' ? 'repay' : sug?.loan_action ?? null, loanId: sug?.loan_id ?? null,
    // Who is never filled in from the payee name: the user picks someone on the list or adds someone new
    settleWith: sug?.loan_action === 'settle' ? sug.person_id ?? null : null, who: null, due: '',
  };
}

export function useLoanChoice(t: Transaction, sug?: Suggestion) {
  const [c, setC] = useState<LoanChoice>(() => loanChoiceFrom(t, sug));
  return [c, setC] as const;
}

export function loanReady(c: LoanChoice) {
  return c.action === 'repay' ? c.loanId != null || c.settleWith != null : c.action != null && c.who != null;
}

export function sortLoan(t: Transaction, c: LoanChoice, potId: number) {
  if (c.action === 'repay' && c.settleWith != null) {
    return api.sortAsLoan(t.id, { action: 'settle', pot_id: potId, person_id: c.settleWith });
  }
  return api.sortAsLoan(t.id, {
    action: c.action === 'claim' ? 'lend' : c.action!, kind: c.action === 'claim' ? 'claim' : 'loan', pot_id: potId, loan_id: c.action === 'repay' ? c.loanId : null,
    extra: c.action === 'repay' && c.extra === 'keep' ? 'keep' : 'owe_back', extra_pot_id: c.action === 'repay' && c.extra === 'keep' ? c.extraPot ?? null : null,
    person_id: c.action === 'repay' ? null : c.who?.id ?? null, person: c.action === 'repay' || c.who?.id != null ? null : c.who?.name ?? null, due_at: c.action !== 'repay' && c.due ? `${c.due}T12:00:00+05:00` : null,
  });
}

export function LoanFields({ t, c, onChange }: { t: Transaction; c: LoanChoice; onChange: (c: LoanChoice) => void }) {
  const out = t.direction === 'debit';
  const withPots = useFeatures().has('pots');
  const all = useLoad(api.loans, [], 'loans');
  const pots = useLoad(api.pots, [], 'pots', { skip: !withPots });
  const keepPots = (pots.data ?? []).filter((p) => p.kind !== 'pending' && !p.archived);
  const amount = toPaisa(t.amount) - toPaisa(t.fee || '0');
  // money out repays what you borrowed; money in is someone repaying what you lent
  // Any open loan the right way: paying more than is owed is fine, the extra is then owed back
  const open = useMemo(() => (all.data?.loans ?? []).filter((l) => !l.settled && l.direction === (out ? 'borrowed' : 'lent')).sort((a, b) => Number(samePerson(b, t)) - Number(samePerson(a, t))), [all.data, out, amount, t]);
  // REQ-LON-14: settling up with a person whose loans, netted, come to exactly this amount
  const settles = useMemo(() => {
    const by = new Map<number, { id: number; name: string; mine: number; theirs: number; n: number; same: boolean }>();
    for (const l of all.data?.loans ?? []) {
      if (l.settled || l.person_id == null) continue;
      const g = by.get(l.person_id) ?? { id: l.person_id, name: l.person, mine: 0, theirs: 0, n: 0, same: false };
      if (l.direction === (out ? 'borrowed' : 'lent')) g.mine += toPaisa(l.outstanding); else g.theirs += toPaisa(l.outstanding);
      g.n += 1; g.same = g.same || samePerson(l, t);
      by.set(l.person_id, g);
    }
    return [...by.values()].filter((g) => g.n > 1 && g.mine - g.theirs === amount).sort((a, b) => Number(b.same) - Number(a.same));
  }, [all.data, out, amount, t]);
  useEffect(() => {
    if (c.action !== 'repay' || c.loanId != null || c.settleWith != null) return;
    if (settles.length && settles[0].same) onChange({ ...c, settleWith: settles[0].id });
    else if (open.length && samePerson(open[0], t)) onChange({ ...c, loanId: open[0].id });
  }, [c, open, settles, t, onChange]);
  const value = c.settleWith != null ? `p${c.settleWith}` : c.loanId != null ? `l${c.loanId}` : '';
  const pick = (v: string) => onChange({ ...c, settleWith: v.startsWith('p') ? +v.slice(1) : null, loanId: v.startsWith('l') ? +v.slice(1) : null });
  const options: [LoanAction | 'claim', string, string][] = out
    ? [['lend', 'I lent it', 'Someone now owes you'], ['claim', 'Paid for a society or group', 'They will pay you back'], ['repay', 'Paying back a loan', 'Money you borrowed']]
    : [['borrow', 'I borrowed it', 'You now owe someone'], ['repay', 'I was paid back', 'Money you lent']];
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="chips" role="radiogroup" aria-label="Which kind of loan">
        {options.map(([a, label, hint]) => (
          <button key={a} type="button" role="radio" aria-checked={c.action === a} title={hint}
            className={`chip${c.action === a ? ' on' : ''}`}
            onClick={() => onChange({ ...c, action: a })}>{label}</button>
        ))}
      </div>
      {c.action === 'repay' && (
        open.length || settles.length ? (
          <>
          <label className="field">Which loan?
            <Select className="input" value={value} onChange={(e) => pick(e.target.value)}>
              <option value="">Choose a loan</option>
              {settles.map((g) => <option key={`p${g.id}`} value={`p${g.id}`}>Settle up with {g.name} · everything ({pkr(fromPaisa(amount))} overall)</option>)}
              {open.map((l) => <option key={l.id} value={`l${l.id}`}>{l.person} · {pkr(l.outstanding)} still owed</option>)}
            </Select>
            {c.settleWith != null && (() => { const g = settles.find((x) => x.id === c.settleWith); return g ? (
              <span className="tiny muted">Clears {pkr(fromPaisa(g.mine))} {out ? 'you owe' : 'they owe you'} and the {pkr(fromPaisa(g.theirs))} {out ? 'they owe you' : 'you owe them'}.</span>) : null; })()}
          </label>
            {c.loanId != null && (() => { const l = open.find((x) => x.id === c.loanId); const extra = l ? amount - toPaisa(l.outstanding) : 0; if (!l || extra <= 0) return null;
              const keep = c.extra === 'keep'; const x = pkr(fromPaisa(extra));
              return (
                <div className="stack" style={{ gap: 8 }}>
                  <span className="tiny muted" role="status">That’s {x} more than {out ? 'you owe' : 'they owe'}. The loan is paid off. What about the {x}?</span>
                  <div className="chips" role="radiogroup" aria-label={`What to do with the extra ${x}`}>
                    <button type="button" role="radio" aria-checked={!keep} className={`chip${!keep ? ' on' : ''}`} onClick={() => onChange({ ...c, extra: 'owe' })}>
                      {out ? `${l.person} owes it back` : `I owe it back`}</button>
                    <button type="button" role="radio" aria-checked={keep} className={`chip${keep ? ' on' : ''}`} onClick={() => onChange({ ...c, extra: 'keep' })}>
                      {out ? `${l.person} keeps it` : withPots ? 'Keep it in a pot' : 'I keep it'}</button>
                  </div>
                  {keep && !out && withPots && (
                    <label className="field">Put the {x} in
                      <Select className="input" value={c.extraPot ?? ''} onChange={(e) => onChange({ ...c, extraPot: e.target.value ? +e.target.value : null })}>
                        <option value="">Same pot as the repayment</option>
                        {keepPots.map((p) => <option key={p.id} value={p.id}>{potLabel(p)}</option>)}
                      </Select>
                    </label>
                  )}
                  <span className="tiny muted">{keep
                    ? (out ? `The ${x} counts as spent${withPots ? ' from the same pot' : ''}. Nothing is owed back.` : `It goes in as other money in. Nothing is owed back.`)
                    : `The ${x} shows as ${out ? `${l.person} owing you` : `what you owe ${l.person}`} until you settle it.`}</span>
                </div>); })()}
          </>
        ) : (
          <div className="soft small">No open loan {out ? 'you borrowed' : 'you gave'} yet. Add the original loan on the Loans page first, or choose “{out ? 'I lent it' : 'I borrowed it'}”.</div>
        )
      )}
      {c.action && c.action !== 'repay' && (
        <div className="stack" style={{ gap: 10 }}>
          <PersonPicker value={c.who} onChange={(who) => onChange({ ...c, who })} payee={t.counterparty}
            label={c.action === 'lend' ? 'Lent to' : c.action === 'claim' ? 'Who pays you back' : 'Borrowed from'}
            placeholder={c.action === 'claim' ? 'Society, office, group…' : 'Type a name'} />
          <div className="field">Due back (optional)
            <DateField value={c.due} onChange={(due) => onChange({ ...c, due })} min={isoIn(0)} placeholder="No due date" label="Due back" clearable
              presets={[{ label: 'In a week', value: isoIn(7) }, { label: 'In 2 weeks', value: isoIn(14) }, { label: 'In a month', value: isoIn(30) }]} />
          </div>
        </div>
      )}
    </div>
  );
}
