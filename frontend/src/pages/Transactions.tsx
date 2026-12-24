import { Select } from '../components/Select';
import { LabelPicker, LabelTag, useLabels } from '../components/Labels';
import { useMemo, useState, type ReactElement } from 'react';
import { ArrowLeftRight, Download, Mail, Plus, Scissors, Search, Sparkles, Wand2 } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import type { Account, Intent, Pot, Transaction } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { useFeatures } from '../lib/features';
import { dayLabel, monthKey, monthName, thisMonth, time } from '../lib/dates';
import { pkr, toPaisa } from '../lib/money';
import { INTENT_LABEL, potColor, sourceLabel, potLabel, onlyPot } from '../lib/pots';
import { LoanFields, loanReady, sortLoan, useLoanChoice } from '../components/LoanSort';
import { OtherAccountField } from '../components/TransferSide';
import { SplitSheet } from '../components/Split';
import { Avatar, ErrorNote, InfoTip, PageHead, Sheet, Skeleton, useToast } from '../components/ui';
import { AddTransactionSheet } from '../components/forms';
import { acctName } from './Review';


function PotTag({ t, pots }: { t: Transaction; pots: Pot[] }) {
  const { has } = useFeatures();
  if (t.status === 'pending') return <span className="pill warn">Needs review</span>;
  if (t.intent === 'own_transfer') return <span className="pill"><ArrowLeftRight size={12} /> Own transfer</span>;
  if (t.intent === 'reversal') return <span className="pill">Reversal</span>;
  if (t.parts?.length) return <span className="pill"><Scissors size={12} /> Split in {t.parts.length}</span>;
  const viaRule = t.rule_id ? <Wand2 size={12} aria-label="by rule" style={{ color: 'var(--muted)' }} />
    : t.auto_sorted ? <Sparkles size={12} aria-label="sorted by Tally" style={{ color: 'var(--muted)' }} /> : null;
  if (!has('pots')) return t.intent?.startsWith('loan') ? <span className="pill">Loan</span> : viaRule;
  const p = pots.find((x) => x.id === t.pot_id);
  return p ? <span className="row small" style={{ gap: 7, display: 'inline-flex' }}><span className="swatch" style={{ background: potColor(p, pots) }} />{potLabel(p)}{viaRule}</span> : null;
}

function Detail({ t, pots, accounts, onClose }: { t: Transaction; pots: Pot[]; accounts: Account[]; onClose: () => void }) {
  const toast = useToast();
  const out = t.direction === 'debit';
  const { has } = useFeatures();
  const withPots = has('pots');
  const [picked, setPot] = useState<number | null>(t.pot_id);
  const [intent, setIntent] = useState<Intent>(t.intent ?? (out ? 'purchase' : 'income'));
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [splitting, setSplitting] = useState(false);
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived);
  // Without pots there is nothing to choose: a sorted payment stays where it is, a new one goes in the one place.
  const pot = withPots ? picked : t.status === 'assigned' && t.pot_id != null ? t.pot_id : onlyPot(pots);
  const noPot = intent === 'own_transfer' || intent === 'reversal';
  const isLoan = intent === 'loan_given' || intent === 'loan_repayment';
  const [loan, setLoan] = useLoanChoice(t);
  const isTransfer = intent === 'own_transfer' && !t.related_txn_id;
  const [otherAcct, setOtherAcct] = useState<number | null>(null);
  const act = async (fn: () => Promise<unknown>, msg: string) => {
    setBusy(true); setError(undefined);
    try { await fn(); refresh('data'); toast(msg); onClose(); } catch (e) { setError(e); setBusy(false); }
  };
  const [label, setLabel] = useState<number | null>(t.label_id ?? null);
  const relabel = async (id: number | null) => {
    setLabel(id); setError(undefined);
    try { await api.setLabel(t.id, id); refresh('data'); toast(id ? 'Label saved. Tally will use it for this payee next time.' : 'Label removed'); } catch (e) { setError(e); }
  };
  const intents: Intent[] = out ? ['purchase', 'own_transfer', 'loan_given', 'reversal', 'other'] : ['income', 'own_transfer', 'loan_repayment', 'reversal', 'other'];
  const shownIntents = intents.filter((i) => has('loans') || !i.startsWith('loan') || i === t.intent);
  const sortable = has('pots') || has('bank') || t.status === 'pending';
  return (
    <Sheet title={t.counterparty || (out ? 'Money out' : 'Money in')} onClose={onClose}>
      <div className="stack">
        <div className="card pad stack" style={{ gap: 6 }}>
          <div className={`amt${out ? '' : ' in'}`} style={{ fontSize: 26 }}>{pkr(t.amount, { sign: out ? '-' : '+' })}</div>
          <div className="small muted">{acctName(accounts, t.account_id)} · {dayLabel(t.occurred_at)}, {time(t.occurred_at)}</div>
          <div className="small muted">{sourceLabel(t.source)}{Number(t.fee) > 0 ? ` · fee ${pkr(t.fee)}` : ''}{t.category ? ` · ${t.category}` : ''}</div>
          {t.auto_sorted && !t.rule_id && <div className="small" style={{ color: 'var(--primary)' }}>Sorted by Tally<InfoTip>From how you usually sort this payee. Change it here or move it back to Review.</InfoTip></div>}
          {t.rule_id && <div className="small" style={{ color: 'var(--primary)' }}>Sorted by a rule · <Link to="/rules" style={{ textDecoration: 'underline' }}>Rules</Link></div>}
        </div>
        {out && <LabelPicker value={label} onChange={(id) => void relabel(id)} title="What was it for?" />}
        <div>
          <div className="small muted" style={{ marginBottom: 6 }}>What was this?</div>
          <div className="chips">{shownIntents.map((i) => <button key={i} className={`chip${intent === i ? ' on' : ''}`} onClick={() => setIntent(i)}>{INTENT_LABEL[i]}</button>)}</div>
        </div>
        {isLoan && <LoanFields t={t} c={loan} onChange={setLoan} />}
        {isTransfer && <OtherAccountField t={t} accounts={accounts} value={otherAcct} onChange={setOtherAcct} />}
        {!noPot && withPots && (
          <div>
            <div className="small muted" style={{ marginBottom: 6 }}>Pot</div>
            <div className="chips">{choices.map((p) => (
              <button key={p.id} className={`chip${pot === p.id ? ' on' : ''}`} onClick={() => setPot(p.id)}>
                <span className="swatch" style={{ background: pot === p.id ? 'var(--bg)' : potColor(p, pots) }} />{potLabel(p)}
              </button>))}
            </div>
          </div>
        )}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || (!noPot && pot == null) || (isLoan && !loanReady(loan)) || (isTransfer && otherAcct == null)} onClick={() => act(
          () => (isTransfer ? api.sortAsTransfer(t.id, otherAcct) : isLoan ? sortLoan(t, loan, pot!) : (t.status === 'pending' ? api.assign : api.reassign)(t.id, intent, noPot ? null : pot)), isLoan ? 'Loan recorded' : 'Saved')}>
          {t.status === 'pending' ? 'Sort it' : 'Save changes'}
        </button>
        {t.parts && t.parts.length > 0 && (
          <div className="card pad stack" style={{ gap: 6 }} aria-label="Parts of this split">
            <div className="small muted">Split into {t.parts.length} parts</div>
            {t.parts.map((p) => (
              <div key={p.id} className="row small" style={{ justifyContent: 'space-between' }}>
                <span>{p.loan_person ? `Loan: ${p.loan_person}` : INTENT_LABEL[p.intent ?? 'other']}{withPots && <> → {pots.find((x) => x.id === p.pot_id)?.name ?? 'pot'}</>}</span>
                <b>{pkr(p.amount)}</b>
              </div>
            ))}
          </div>
        )}
        {!(isTransfer || intent === 'own_transfer' || intent === 'reversal') && (withPots || has('loans')) && (
          <button type="button" className="btn soft block" disabled={busy} onClick={() => setSplitting(true)}>
            <Scissors size={16} /> {t.parts?.length ? 'Change the split' : !withPots ? 'Split with friends' : has('loans') ? 'Split between pots or loans' : 'Split between pots'}
          </button>
        )}
        {splitting && <SplitSheet t={t} pots={pots} onClose={() => { setSplitting(false); onClose(); }} />}
        {t.status === 'assigned' && sortable && (
          <button className="btn block" disabled={busy} onClick={() => act(() => api.unassign(t.id), t.intent === 'own_transfer' && t.related_txn_id ? 'Both sides moved back to Review' : 'Moved back to Review')}>
            {t.intent === 'own_transfer' && t.related_txn_id ? 'Send both sides back to Review' : 'Send back to Review'}
          </button>
        )}
      </div>
    </Sheet>
  );
}

export default function Transactions() {
  const { has } = useFeatures();
  const withPots = has('pots');
  const txns = useLoad(() => api.transactions(undefined, 500), [], 'txns:all:500');
  const pots = useLoad(api.pots, [], 'pots');
  const accounts = useLoad(api.accounts, [], 'accounts');
  const labels = useLabels();
  const [params] = useSearchParams();
  const [q, setQ] = useState('');
  const [acct, setAcct] = useState('all');
  const [pot, setPot] = useState('all');
  const [lab, setLab] = useState(params.get('label') ?? 'all');
  const [month, setMonth] = useState(params.get('month') ?? thisMonth());
  const [open, setOpen] = useState<Transaction | null>(null);
  const [adding, setAdding] = useState(false);

  const months = useMemo(() => {
    const s = new Set((txns.data ?? []).map((t) => monthKey(t.occurred_at)));
    s.add(thisMonth());
    return [...s].sort().reverse();
  }, [txns.data]);

  const rows = useMemo(() => (txns.data ?? []).filter((t) =>
    (month === 'all' || monthKey(t.occurred_at) === month)
    && (acct === 'all' || String(t.account_id) === acct)
    && (pot === 'all' || (pot === 'review' ? t.status === 'pending' : String(t.pot_id) === pot))
    && (lab === 'all' || (lab === 'none' ? t.direction === 'debit' && !t.label_id : String(t.label_id) === lab))
    && (!q || (t.counterparty ?? '').toLowerCase().includes(q.toLowerCase()) || t.amount.includes(q)),
  ).sort((a, b) => b.occurred_at.localeCompare(a.occurred_at)), [txns.data, q, acct, pot, lab, month]);

  const totals = rows.reduce((s, t) => {
    if (t.intent === 'own_transfer' || t.intent === 'reversal') return s;
    if (t.direction === 'debit') s.out += toPaisa(t.amount); else s.inn += toPaisa(t.amount);
    return s;
  }, { out: 0, inn: 0 });

  const exportCsv = () => {
    const esc = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
    const lines = ['date,amount,direction,account,counterparty,pot,label,intent,source'];
    for (const t of rows) {
      const p = pots.data?.find((x) => x.id === t.pot_id)?.name ?? '';
      const l = labels.data?.find((x) => x.id === t.label_id)?.name ?? '';
      lines.push([t.occurred_at, t.amount, t.direction, acctName(accounts.data, t.account_id), t.counterparty ?? '', p, l, t.intent ?? '', t.source].map(esc).join(','));
    }
    const url = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/csv' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: `tally-${month}.csv` });
    a.click();
    URL.revokeObjectURL(url);
  };

  let lastDay = '';
  const ready = txns.data && pots.data && accounts.data;

  return (
    <div className="page">
      <PageHead back={withPots ? '/more' : undefined} eyebrow={month === 'all' ? 'All time' : monthName(month)} title={withPots ? 'Transactions' : 'Payments'} actions={<>
        <button className="btn" onClick={() => setAdding(true)}><Plus size={17} /> Add</button>
        <button className="btn desktop-only" onClick={exportCsv} disabled={!rows.length}><Download size={17} /> Export</button>
      </>} />
      <div className="tx-filters">
        <div className="input-wrap tx-search">
          <Search size={16} />
          <input className="input" style={{ height: 40 }} placeholder="Search transactions" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search transactions" />
        </div>
        <Select className="input" value={acct} onChange={(e) => setAcct(e.target.value)} aria-label="Account">
          <option value="all">All accounts</option>
          {accounts.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </Select>
        <Select className="input" value={pot} onChange={(e) => setPot(e.target.value)} aria-label={withPots ? 'Pot' : 'Show'}>
          <option value="all">{withPots ? 'All pots' : 'All payments'}</option>
          <option value="review">Needs review</option>
          {withPots && pots.data?.filter((p) => p.kind !== 'pending').map((p) => <option key={p.id} value={p.id}>{potLabel(p)}</option>)}
        </Select>
        <Select className="input" value={lab} onChange={(e) => setLab(e.target.value)} aria-label="Label">
          <option value="all">All labels</option>
          <option value="none">No label</option>
          {labels.data?.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
        </Select>
        <Select className="input" value={month} onChange={(e) => setMonth(e.target.value)} aria-label="Month">
          {months.map((m) => <option key={m} value={m}>{monthName(m)}</option>)}
          <option value="all">All time</option>
        </Select>
      </div>
      <p className="small muted" style={{ margin: '0 0 10px' }}>
        {rows.length} transaction{rows.length === 1 ? '' : 's'} · {pkr((totals.out / 100).toFixed(2))} out · {pkr((totals.inn / 100).toFixed(2))} in
      </p>
      <ErrorNote error={txns.error} />
      {!ready ? <Skeleton h={48} n={6} /> : rows.length === 0 ? (
        <div className="card empty"><p className="muted" style={{ margin: 0 }}>No transactions match.</p></div>
      ) : (
        <>
          <div className="card desktop-block" style={{ overflow: 'hidden' }}>
            <table className="table">
              <thead><tr><th>Description</th><th>Account</th><th>{withPots ? 'Pot' : 'Label'}</th><th>Source</th><th className="right">Amount</th></tr></thead>
              <tbody>
                {rows.flatMap((t) => {
                  const d = dayLabel(t.occurred_at);
                  const out: ReactElement[] = [];
                  if (d !== lastDay) { lastDay = d; out.push(<tr key={`d${t.id}`} className="day"><td colSpan={5}>{d.toUpperCase()}</td></tr>); }
                  out.push(
                    <tr key={t.id} className="click" onClick={() => setOpen(t)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && setOpen(t)}>
                      <td><div className="row" style={{ gap: 10 }}><Avatar name={t.counterparty} size={32} /><span><b>{t.counterparty || (t.direction === 'debit' ? 'Money out' : 'Money in')}</b><div className="tiny muted">{time(t.occurred_at)}</div></span></div></td>
                      <td className="small">{acctName(accounts.data, t.account_id)}</td>
                      <td><PotTag t={t} pots={pots.data!} />{t.label_id && <div><LabelTag id={t.label_id} labels={labels.data} /></div>}</td>
                      <td className="small muted">{t.source.startsWith('email') && <Mail size={13} style={{ verticalAlign: -2, marginRight: 5 }} />}{sourceLabel(t.source)}</td>
                      <td className={`right amt${t.direction === 'credit' ? ' in' : ''}`}>{pkr(t.amount, { sign: t.direction === 'debit' ? '-' : '+' })}</td>
                    </tr>,
                  );
                  return out;
                })}
              </tbody>
            </table>
          </div>
          <div className="card list mobile-only">
            {rows.map((t) => (
              <button key={t.id} className="item" onClick={() => setOpen(t)}>
                <Avatar name={t.counterparty} />
                <span className="grow" style={{ minWidth: 0 }}>
                  <b className="ellipsis" style={{ display: 'block' }}>{t.counterparty || (t.direction === 'debit' ? 'Money out' : 'Money in')}</b>
                  <span className="sub">{dayLabel(t.occurred_at)}{(withPots || t.status === 'pending' || t.label_id || t.intent !== (t.direction === 'debit' ? 'purchase' : 'income')) && ' · '}</span><PotTag t={t} pots={pots.data!} />
                  {t.label_id && <> <LabelTag id={t.label_id} labels={labels.data} /></>}
                </span>
                <span className={`amt${t.direction === 'credit' ? ' in' : ''}`}>{pkr(t.amount, { sign: t.direction === 'debit' ? '-' : '+' })}</span>
              </button>
            ))}
          </div>
        </>
      )}
      {open && <Detail t={open} pots={pots.data!} accounts={accounts.data!} onClose={() => setOpen(null)} />}
      {adding && accounts.data && <AddTransactionSheet accounts={accounts.data} onClose={() => setAdding(false)} />}
    </div>
  );
}
