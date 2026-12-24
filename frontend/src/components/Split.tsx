import { Select } from './Select';
import { useMemo, useState } from 'react';
import { Plus, Scissors, Users, X } from 'lucide-react';
import { api } from '../api/client';
import type { Intent, Pot, Transaction } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { useFeatures } from '../lib/features';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { onlyPot, potColor, potLabel } from '../lib/pots';
import { ErrorNote, Sheet, useToast } from './ui';

/** REQ-REV-06: one payment sorted into several parts, each with its own pot (and loan, for a repayment). */
interface Row { amount: string; intent: Intent; pot: number | null; loan: number | null; account: number | null }

const OUT: [Intent, string][] = [['purchase', 'Spending'], ['loan_given', 'Repaying a loan'], ['other', 'Other']];
const IN: [Intent, string][] = [['income', 'Income'], ['loan_repayment', 'Loan repaid to me'], ['other', 'Other']];
const MAX_PARTS = 12;

export function SplitSheet({ t, pots, onClose }: { t: Transaction; pots: Pot[]; onClose: () => void }) {
  const out = t.direction === 'debit';
  const { has } = useFeatures();
  const friendly = out && has('loans');
  const [mode, setMode] = useState<'friends' | 'parts'>(friendly && !t.parts?.length ? 'friends' : 'parts');
  return (
    <Sheet title="Split this payment" onClose={onClose}>
      {friendly && (
        <div className="seg" role="tablist" aria-label="How to split" style={{ marginBottom: 12 }}>
          <button role="tab" aria-selected={mode === 'friends'} className={mode === 'friends' ? 'on' : ''} onClick={() => setMode('friends')}><Users size={15} /> With friends</button>
          <button role="tab" aria-selected={mode === 'parts'} className={mode === 'parts' ? 'on' : ''} onClick={() => setMode('parts')}><Scissors size={15} /> Into parts</button>
        </div>
      )}
      {mode === 'friends' ? <SplitWithFriends t={t} pots={pots} onClose={onClose} /> : <SplitParts t={t} pots={pots} onClose={onClose} />}
    </Sheet>
  );
}

/** REQ-REV-12: a bill shared with friends. Your share is spending; each friend's share is a loan to them. */
function SplitWithFriends({ t, pots, onClose }: { t: Transaction; pots: Pot[]; onClose: () => void }) {
  const toast = useToast();
  const people = useLoad(api.people, [], 'people').data ?? [];
  const accounts = (useLoad(api.accounts, [], 'accounts').data ?? []).filter((a) => !a.archived);
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived);
  const [friends, setFriends] = useState<string[]>([]);
  const [name, setName] = useState('');
  const [me, setMe] = useState(true);
  const withPots = useFeatures().has('pots');
  const [pot, setPot] = useState<number | null>(withPots ? null : onlyPot(pots));
  const [account, setAccount] = useState<number | null>(null);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const total = toPaisa(t.amount);
  const heads = friends.length + (me ? 1 : 0);
  const share = heads ? Math.floor(total / heads) : 0;
  const mine = me ? total - share * friends.length : 0;      // any odd paisa stay with you
  const home = pots.find((p) => p.id === pot)?.account_id ?? null;
  const acct = !withPots ? t.account_id : home ?? account ?? (accounts.length === 1 ? accounts[0].id : null);
  const add = (n: string) => {
    const v = n.trim();
    if (v && !friends.some((f) => f.toLowerCase() === v.toLowerCase()) && friends.length < MAX_PARTS - 1) setFriends([...friends, v]);
    setName('');
  };
  const ready = friends.length > 0 && heads >= 2 && share > 0 && pot != null && acct != null;
  const go = async () => {
    setBusy(true); setError(undefined);
    const amt = (p: number) => (p / 100).toFixed(2);
    try {
      await api.splitTransaction(t.id, [
        ...(me ? [{ amount: amt(mine), intent: 'purchase' as Intent, pot_id: pot!, account_id: acct }] : []),
        ...friends.map((f) => ({ amount: amt(share), intent: 'loan_given' as Intent, pot_id: pot!, account_id: acct, person: f })),
      ]);
      refresh('data');
      toast(`${friends.length === 1 ? `${friends[0]} owes` : `${friends.length} friends each owe`} you ${pkr(amt(share))}`);
      onClose();
    } catch (e) { setError(e); setBusy(false); }
  };
  const suggestions = people.filter((x) => !friends.some((f) => f.toLowerCase() === x.name.toLowerCase())
    && (!name.trim() || x.name.toLowerCase().includes(name.trim().toLowerCase()))).slice(0, 6);
  return (
    <div className="stack">
      <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); add(name); }}>
        <input className="input grow" value={name} onChange={(e) => setName(e.target.value)} placeholder="Friend's name" aria-label="Friend's name" maxLength={120} enterKeyHint="done" />
        <button className="btn" type="submit" disabled={!name.trim()}><Plus size={16} /> Add</button>
      </form>
      {suggestions.length > 0 && (
        <div className="chips" aria-label="People you already have">{suggestions.map((x) => <button key={x.id} type="button" className="chip" onClick={() => add(x.name)}>{x.name}</button>)}</div>
      )}
      <div className="list" aria-label="Who pays what">
        <label className="item row" style={{ gap: 10, cursor: 'pointer' }}>
          <input type="checkbox" checked={me} onChange={(e) => setMe(e.target.checked)} aria-label="Include me" />
          <b className="grow">Me</b><span className="amt">{me && heads ? pkr(amt2(mine)) : '–'}</span>
        </label>
        {friends.map((f) => (
          <div key={f} className="item row" style={{ gap: 10 }}>
            <button type="button" className="icon-btn" aria-label={`Remove ${f}`} onClick={() => setFriends(friends.filter((x) => x !== f))}><X size={15} /></button>
            <b className="grow ellipsis">{f}</b><span className="amt">{pkr(amt2(share))}</span>
          </div>
        ))}
      </div>
      {withPots && <div>
        <div className="small muted" style={{ marginBottom: 6 }}>Paid from</div>
        <div className="chips">
          {choices.map((p) => (
            <button key={p.id} type="button" className={`chip${pot === p.id ? ' on' : ''}`} onClick={() => setPot(p.id)}>
              <span className="swatch" style={{ background: pot === p.id ? 'var(--bg)' : potColor(p, pots) }} />{potLabel(p)}
            </button>
          ))}
        </div>
      </div>}
      {withPots && pot != null && home == null && accounts.length > 1 && (
        <label className="field">Which account?
          <Select className="input" value={account ?? ''} onChange={(e) => setAccount(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Choose an account</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </Select>
        </label>
      )}
      <ErrorNote error={error} />
      <button className="btn primary block" disabled={busy || !ready} onClick={go}><Users size={16} /> Split equally</button>
    </div>
  );
}

const amt2 = (p: number) => (p / 100).toFixed(2);

function SplitParts({ t, pots, onClose }: { t: Transaction; pots: Pot[]; onClose: () => void }) {
  const toast = useToast();
  const out = t.direction === 'debit';
  const { has } = useFeatures();
  const withPots = has('pots');
  const kinds = (out ? OUT : IN).filter(([k]) => has('loans') || !k.startsWith('loan'));
  const loans = useLoad(api.loans, [], 'loans');
  const accounts = (useLoad(api.accounts, [], 'accounts').data ?? []).filter((a) => !a.archived);
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived);
  const total = toPaisa(t.amount);
  const blank = (): Row => ({ amount: '', intent: out ? 'purchase' : 'income', pot: withPots ? null : onlyPot(pots), loan: null, account: null });
  const [rows, setRows] = useState<Row[]>(() => t.parts?.length
    ? t.parts.map((p) => ({ amount: p.amount.replace(/\.00$/, ''), intent: p.intent ?? blank().intent, pot: p.pot_id, loan: p.loan_id, account: p.account_id ?? null }))
    : [blank(), blank()]);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);

  const open = useMemo(() => (loans.data?.loans ?? []).filter((l) => !l.settled && l.direction === (out ? 'borrowed' : 'lent')), [loans.data, out]);
  const set = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const paisa = (r: Row) => { const a = parseAmount(r.amount); return a ? toPaisa(a) : 0; };
  const used = rows.reduce((n, r) => n + paisa(r), 0);
  const left = total - used;
  const isLoan = (r: Row) => r.intent === 'loan_given' || r.intent === 'loan_repayment';
  // what each chosen loan can still take, less what the other parts already put against it
  const owedLeft = (loanId: number, except: number) => {
    const l = open.find((x) => x.id === loanId);
    return l ? toPaisa(l.outstanding) - rows.reduce((n, r, j) => (j !== except && r.loan === loanId ? n + paisa(r) : n), 0) : 0;
  };
  // REQ-REV-09: every part belongs to an account. Its pot's home account decides it; otherwise the only
  // account, or the one the user picks.
  const homeOf = (r: Row) => pots.find((p) => p.id === r.pot)?.account_id ?? null;
  const accountOf = (r: Row) => (withPots ? homeOf(r) : t.account_id) ?? r.account ?? (accounts.length === 1 ? accounts[0].id : null);
  const rowOk = (r: Row, i: number) => paisa(r) > 0 && r.pot != null && accountOf(r) != null && (!isLoan(r) || (r.loan != null && paisa(r) <= owedLeft(r.loan, i)));
  const ready = rows.length >= 2 && left === 0 && rows.every(rowOk);

  const go = async () => {
    setBusy(true); setError(undefined);
    try {
      await api.splitTransaction(t.id, rows.map((r) => ({ amount: parseAmount(r.amount)!, intent: r.intent, pot_id: r.pot!, loan_id: isLoan(r) ? r.loan : null, account_id: accountOf(r) })));
      refresh('data'); toast('Split saved'); onClose();
    } catch (e) { setError(e); setBusy(false); }
  };

  return (
      <div className="stack">
        {rows.map((r, i) => (
          <div key={i} className="card pad stack" style={{ gap: 10 }} data-testid="split-row">
            <div className="row" style={{ gap: 8 }}>
              <input className="input money grow" style={{ height: 44, fontSize: 18 }} inputMode="decimal" aria-label={`Part ${i + 1} amount`}
                value={r.amount} onChange={(e) => set(i, { amount: e.target.value })} placeholder="PKR 0" />
              {left > 0 && paisa(r) === 0 && <button type="button" className="btn soft" onClick={() => set(i, { amount: (left / 100).toFixed(2).replace(/\.00$/, '') })}>Rest</button>}
              {rows.length > 2 && <button type="button" className="icon-btn" aria-label={`Remove part ${i + 1}`} onClick={() => setRows(rows.filter((_, j) => j !== i))}><X size={16} /></button>}
            </div>
            <div className="chips">
              {kinds.map(([k, label]) => (
                <button key={k} type="button" className={`chip${r.intent === k ? ' on' : ''}`} onClick={() => set(i, { intent: k, loan: null })}>{label}</button>
              ))}
            </div>
            {isLoan(r) && (open.length === 0
              ? <div className="small muted">No open loans to repay. Add one on the Loans page first.</div>
              : (
                <label className="field">Which loan?
                  <Select className="input" value={r.loan ?? ''} onChange={(e) => set(i, { loan: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">Choose a loan</option>
                    {open.map((l) => <option key={l.id} value={l.id}>{l.person} · {pkr(l.outstanding)} left</option>)}
                  </Select>
                </label>
              ))}
            {withPots && r.pot != null && homeOf(r) == null && accounts.length > 1 && (
              <label className="field">Which account is this part in?
                <Select className="input" value={r.account ?? ''} onChange={(e) => set(i, { account: e.target.value ? Number(e.target.value) : null })}>
                  <option value="">Choose an account</option>
                  {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </Select>
              </label>
            )}
            {withPots && r.pot != null && homeOf(r) != null && accounts.length > 1 && (
              <div className="small muted">Kept in {accounts.find((a) => a.id === homeOf(r))?.name ?? 'its account'}{homeOf(r) !== t.account_id ? '. You will be reminded to move it there.' : '.'}</div>
            )}
            {r.loan != null && isLoan(r) && paisa(r) > owedLeft(r.loan, i) && <div className="small" style={{ color: 'var(--danger, #b3261e)' }}>That is more than is still owed on this loan.</div>}
            {withPots && <div>
              <div className="small muted" style={{ marginBottom: 6 }}>{out ? 'Which pot?' : 'Into which pot?'}</div>
              <div className="chips">
                {choices.map((p) => (
                  <button key={p.id} type="button" className={`chip${r.pot === p.id ? ' on' : ''}`} onClick={() => set(i, { pot: p.id })}>
                    <span className="swatch" style={{ background: r.pot === p.id ? 'var(--bg)' : potColor(p, pots) }} />{potLabel(p)}
                  </button>
                ))}
              </div>
            </div>}
          </div>
        ))}
        {rows.length < MAX_PARTS && <button type="button" className="btn soft block" onClick={() => setRows([...rows, blank()])}><Plus size={16} /> Add a part</button>}
        <div className={left === 0 ? 'soft small' : 'small'} style={{ fontWeight: 600 }} role="status">
          {left === 0 ? 'All of it is placed.' : left > 0 ? `${pkr(left / 100)} still to place` : `${pkr(-left / 100)} too much`}
        </div>
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || !ready} onClick={go}><Scissors size={16} /> Save split</button>
      </div>
  );
}
