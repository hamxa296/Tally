import { Select } from '../components/Select';
import { LabelPicker, LabelTag, useLabels } from '../components/Labels';
import { useMemo, useState, type ReactElement } from 'react';
import { ArrowLeftRight, Download, Layers, Mail, Plus, Scissors, Search, Sparkles, Wand2 } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import type { Account, Intent, Pot, Transaction } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { dayLabel, monthKey, monthName, thisMonth, time } from '../lib/dates';
import { pkr, toPaisa } from '../lib/money';
import { INTENT_LABEL, potColor, paidFromPots, sourceLabel, potLabel } from '../lib/pots';
import { LoanFields, loanReady, sortLoan, useLoanChoice } from '../components/LoanSort';
import { OtherAccountField } from '../components/TransferSide';
import { PotShares, sharesReady } from '../components/PotShares';
import type { Share } from '../lib/shares';
import { SplitSheet } from '../components/Split';
import { Avatar, ErrorNote, InfoTip, PageHead, Sheet, Skeleton, useToast } from '../components/ui';
import { AddTransactionSheet } from '../components/forms';
import { acctName } from './Review';


function PotTag({ t, pots }: { t: Transaction; pots: Pot[] }) {
  if (t.status === 'pending') return <span className="pill warn">Needs review</span>;
  if (t.intent === 'own_transfer') return <span className="pill"><ArrowLeftRight size={12} /> Own transfer</span>;
  if (t.intent === 'reversal') return <span className="pill">Reversal</span>;
  if (paidFromPots(t)) return <span className="pill"><Layers size={12} /> From {t.parts!.length} pots</span>;
  if (t.parts?.length) return <span className="pill"><Scissors size={12} /> Split in {t.parts.length}</span>;
  const viaRule = t.rule_id ? <Wand2 size={12} aria-label="by rule" style={{ color: 'var(--muted)' }} />
    : t.auto_sorted ? <Sparkles size={12} aria-label="sorted by Tally" style={{ color: 'var(--muted)' }} /> : null;
  const p = pots.find((x) => x.id === t.pot_id);
  return p ? <span className="row small" style={{ gap: 7, display: 'inline-flex' }}><span className="swatch" style={{ background: potColor(p, pots) }} />{potLabel(p)}{viaRule}</span> : null;
}

function Detail({ t, pots, accounts, onClose }: { t: Transaction; pots: Pot[]; accounts: Account[]; onClose: () => void }) {
  const toast = useToast();
  const out = t.direction === 'debit';
  const [pot, setPot] = useState<number | null>(t.pot_id);
  const [intent, setIntent] = useState<Intent>(t.intent ?? (paidFromPots(t) ? t.parts![0].intent : null) ?? (out ? 'purchase' : 'income'));
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [splitting, setSplitting] = useState(false);
  // What this payment already takes from its pots is theirs again while it is being changed
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived).map((p) => {
    const back = !out || t.status !== 'assigned' ? 0 : t.parts?.length
      ? t.parts.reduce((n, x) => (x.pot_id === p.id ? n + toPaisa(x.amount) : n), 0) : t.pot_id === p.id ? toPaisa(t.amount) : 0;
    return back ? { ...p, balance: ((toPaisa(p.balance) + back) / 100).toFixed(2) } : p;
  });
  // REQ-REV-15: several pots pay for it together
  const total = toPaisa(t.amount);
  const funded = choices.filter((p) => toPaisa(p.balance) > 0);
  const canCombine = out && funded.length > 1 && funded.reduce((n, p) => n + toPaisa(p.balance), 0) >= total;
  const [several, setSeveral] = useState(paidFromPots(t));
  const [shares, setShares] = useState<Share[]>(() => (paidFromPots(t) ? t.parts!.map((p) => ({ pot: p.pot_id!, set: toPaisa(p.amount) })) : []));
  const combining = several && canCombine;
  const paying = combining ? sharesReady(shares, total, choices) : null;
  const from = paying && paying.length > 1 ? paying : undefined;
  const potId = from ? null : paying ? paying[0].pot_id : pot;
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
          <div className="chips">{intents.map((i) => <button key={i} className={`chip${intent === i ? ' on' : ''}`} onClick={() => setIntent(i)}>{INTENT_LABEL[i]}</button>)}</div>
        </div>
        {isLoan && <LoanFields t={t} c={loan} onChange={setLoan} />}
        {isTransfer && <OtherAccountField t={t} accounts={accounts} value={otherAcct} onChange={setOtherAcct} />}
        {!noPot && (
          <div>
            <div className="small muted" style={{ marginBottom: 6 }}>{combining ? 'Pots' : 'Pot'}</div>
            {combining ? <div className="stack" style={{ gap: 10 }}><PotShares total={total} pots={pots} choices={choices} shares={shares} onChange={setShares} /></div> : <div className="chips">{choices.map((p) => (
              <button key={p.id} className={`chip${pot === p.id ? ' on' : ''}`} onClick={() => setPot(p.id)}>
                <span className="swatch" style={{ background: pot === p.id ? 'var(--bg)' : potColor(p, pots) }} />{potLabel(p)}
              </button>))}
            </div>}
            {canCombine && (
              <button type="button" className="link-btn ps-switch" disabled={busy} onClick={() => {
                if (!combining && !shares.length && pot !== null) setShares([{ pot, set: null }]);
                setSeveral(!combining);
              }}><Layers size={14} /> {combining ? 'Pay from one pot' : 'Pay from more than one pot'}</button>
            )}
          </div>
        )}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || (!noPot && (combining ? !paying : pot == null)) || (isLoan && !loanReady(loan)) || (isTransfer && otherAcct == null)} onClick={() => act(
          () => (isTransfer ? api.sortAsTransfer(t.id, otherAcct) : isLoan ? sortLoan(t, loan, potId, from) : t.status === 'pending' ? api.assign(t.id, intent, noPot ? null : potId, undefined, undefined, noPot ? undefined : from) : api.reassign(t.id, intent, noPot ? null : potId, noPot ? undefined : from)), isLoan ? 'Loan recorded' : 'Saved')}>
          {t.status === 'pending' ? 'Sort it' : 'Save changes'}
        </button>
        {t.parts && t.parts.length > 0 && (
          <div className="card pad stack" style={{ gap: 6 }} aria-label="Parts of this split">
            <div className="small muted">{paidFromPots(t) ? `Paid from ${t.parts.length} pots` : `Split into ${t.parts.length} parts`}</div>
            {t.parts.map((p) => (
              <div key={p.id} className="row small" style={{ justifyContent: 'space-between' }}>
                <span>{p.loan_person ? `Loan: ${p.loan_person}` : INTENT_LABEL[p.intent ?? 'other']} → {potLabel(pots.find((x) => x.id === p.pot_id)) || 'pot'}</span>
                <b>{pkr(p.amount)}</b>
              </div>
            ))}
          </div>
        )}
        {!(isTransfer || intent === 'own_transfer' || intent === 'reversal') && (
          <button type="button" className="btn soft block" disabled={busy} onClick={() => setSplitting(true)}>
            <Scissors size={16} /> {t.parts?.length && !paidFromPots(t) ? 'Change the split' : 'Split between pots or loans'}
          </button>
        )}
        {splitting && <SplitSheet t={t} pots={pots} onClose={() => { setSplitting(false); onClose(); }} />}
        {t.status === 'assigned' && (
          <button className="btn block" disabled={busy} onClick={() => act(() => api.unassign(t.id), t.intent === 'own_transfer' && t.related_txn_id ? 'Both sides moved back to Review' : 'Moved back to Review')}>
            {t.intent === 'own_transfer' && t.related_txn_id ? 'Send both sides back to Review' : 'Send back to Review'}
          </button>
        )}
      </div>
    </Sheet>
  );
}

export default function Transactions() {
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
    && (pot === 'all' || (pot === 'review' ? t.status === 'pending' : String(t.pot_id) === pot || !!t.parts?.some((p) => String(p.pot_id) === pot)))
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
      <PageHead back="/more" eyebrow={month === 'all' ? 'All time' : monthName(month)} title="Transactions" actions={<>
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
        <Select className="input" value={pot} onChange={(e) => setPot(e.target.value)} aria-label="Pot">
          <option value="all">All pots</option>
          <option value="review">Needs review</option>
          {pots.data?.filter((p) => p.kind !== 'pending').map((p) => <option key={p.id} value={p.id}>{potLabel(p)}</option>)}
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
              <thead><tr><th>Description</th><th>Account</th><th>Pot</th><th>Source</th><th className="right">Amount</th></tr></thead>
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
                  <span className="sub">{dayLabel(t.occurred_at)} · </span><PotTag t={t} pots={pots.data!} />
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
