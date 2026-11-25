import { LabelPicker } from '../components/Labels';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, ArrowLeftRight, Check, ChevronDown, LineChart, Plus, Scissors, Sparkles, Trash2, Wand2 } from 'lucide-react';
import { api } from '../api/client';
import { useSession } from '../lib/session';
import type { Account, Intent, Pot, Suggestion, Transaction } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { dayLabel, time } from '../lib/dates';
import { pkr, toPaisa } from '../lib/money';
import { INTENT_LABEL, potColor, potLabel } from '../lib/pots';
import { Avatar, ErrorNote, InfoTip, PageHead, Skeleton, useToast } from '../components/ui';
import { NewPotSheet } from '../components/forms';
import { TransferPotsCard } from '../components/TransferPots';
import { MissingSideCard, OtherAccountField } from '../components/TransferSide';
import { LoanFields, loanChoiceFrom, loanReady, sortLoan, useLoanChoice } from '../components/LoanSort';
import { SplitSheet } from '../components/Split';

const SUSPECT_HIDE = 'tally.notTransfer';

/** Money that left one of your accounts and arrived in another, but is counted as spending and income. */
function SuspectedTransferCard({ pair, accounts, onHide }: { pair: { out: Transaction; in: Transaction }; accounts: Account[]; onHide: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const name = (id: number) => accounts.find((a) => a.id === id)?.name ?? 'account';
  const label = (t: Transaction) => (t.intent ? INTENT_LABEL[t.intent] : 'not sorted');
  return (
    <section className="card pad stack" aria-label="Looks like a transfer">
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><ArrowLeftRight size={18} /></span>
        <div className="grow">
          <b>Looks like a transfer between your accounts</b>
          <div className="small">{pkr(pair.out.amount)} left {name(pair.out.account_id)} and arrived in {name(pair.in.account_id)}, {dayLabel(pair.out.occurred_at)}, {time(pair.out.occurred_at)}.</div>
          <div className="tiny muted">Counted now as {label(pair.out).toLowerCase()} and {label(pair.in).toLowerCase()}, so it shows up in your spending.</div>
        </div>
      </div>
      <ErrorNote error={error} />
      <div className="row wrap" style={{ gap: 8 }}>
        <button className="btn primary grow" disabled={busy} onClick={async () => {
          setBusy(true);
          try { await api.linkTransfer(pair.out.id, pair.in.id); toast('Counted as a transfer'); refresh('data'); } catch (e) { setError(e); } finally { setBusy(false); }
        }}><Check size={16} /> Count as a transfer</button>
        <button className="btn grow" disabled={busy} onClick={onHide}>It isn’t</button>
      </div>
    </section>
  );
}

const OUT_INTENTS: Intent[] = ['purchase', 'own_transfer', 'loan_given', 'reversal', 'other'];
const IN_INTENTS: Intent[] = ['income', 'own_transfer', 'loan_repayment', 'reversal', 'other'];
const NO_POT = new Set<Intent>(['own_transfer', 'reversal']);

const REASON: Record<string, string> = {
  unknown_format: 'Tally could not read this alert',
  possible_duplicate: 'This might be a duplicate',
  missing_fields: 'Some details were missing',
  unmatched_account: 'Tally could not tell which account this was',
  failed_authentication: 'This email could not be verified',
};

export function acctName(accounts: Account[] | undefined, id: number) {
  const a = accounts?.find((x) => x.id === id);
  return a ? `${a.name}${a.identifier ? ` ..${a.identifier}` : ''}` : '';
}

const sugKey = (s?: Suggestion) => (s ? `${s.intent}|${s.pot_id}|${s.loan_action}|${s.loan_id}|${s.person_id}` : '');

/** One waiting transaction. Collapsed it is a single row with Tally's pick and a one-tap Apply; tap it to change the pick. */
function ReviewCard({ t, pots, accounts, sug, startOpen }: { t: Transaction; pots: Pot[]; accounts: Account[]; sug?: Suggestion; startOpen?: boolean }) {
  const toast = useToast();
  const out = t.direction === 'debit';
  const bodyId = useId();
  const [open, setOpen] = useState(!!startOpen);
  const [intent, setIntentRaw] = useState<Intent>(sug?.intent ?? (out ? 'purchase' : 'income'));
  const [pot, setPotRaw] = useState<number | null>(sug?.pot_id ?? null);
  const following = !!sug && intent === sug.intent && pot === sug.pot_id;
  const [busy, setBusy] = useState(false);
  const [splitting, setSplitting] = useState(false);
  const [error, setError] = useState<unknown>();
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived);
  const needsPot = !NO_POT.has(intent);
  const isLoan = intent === 'loan_given' || intent === 'loan_repayment';
  const [loan, setLoanRaw] = useLoanChoice(t, sug);
  // Suggestions arrive after the card (and again after every save): take Tally's newer pick, but never over the user's own.
  const touched = useRef(false);
  const setIntent = (i: Intent) => { touched.current = true; setIntentRaw(i); };
  const setPot = (p: number | null) => { touched.current = true; setPotRaw(p); };
  const setLoan = (c: typeof loan) => { touched.current = true; setLoanRaw(c); };
  const sk = sugKey(sug);
  useEffect(() => {
    if (!sug || touched.current) return;
    setIntentRaw(sug.intent); setPotRaw(sug.pot_id); setLoanRaw(loanChoiceFrom(t, sug));
  }, [sk]); // eslint-disable-line react-hooks/exhaustive-deps
  const isTransfer = intent === 'own_transfer';
  const [otherAcct, setOtherAcct] = useState<number | null>(null);
  const [label, setLabel] = useState<number | null>(t.label_id ?? null);   // REQ-LBL-02: Tally's guess, changeable
  const labelled = out && (intent === 'purchase' || intent === 'other');

  const chosen = choices.find((p) => p.id === pot);
  // REQ-LED-17: money out has to come from a pot that holds it
  const short = (p: Pot) => out && toPaisa(p.balance) < toPaisa(t.amount);
  const anyShort = choices.some(short);
  useEffect(() => { if (chosen && short(chosen)) setPotRaw(null); }, [chosen?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const unalloc = pots.find((p) => p.kind === 'unallocated');
  const liveAccounts = accounts.filter((a) => !a.archived);
  // REQ-REV-10: leave it in an account and in no pot; if that is not the account it arrived in, it becomes a move to do.
  async function keepIn(accountId: number) {
    setBusy(true); setError(undefined);
    try {
      await api.assign(t.id, intent === 'other' ? 'other' : 'income', unalloc!.id, accountId);
      refresh('data'); toast(`Kept in ${accountName(accountId)} for now`);
    } catch (e) { setError(e); setBusy(false); }
  }
  const accountName = (id: number) => accounts.find((a) => a.id === id)?.name ?? 'the account';
  // Rules can't assign loans or spend from protected pots (REQ-RUL-05), and need a name to match on.
  const canRule = !!t.counterparty && !intent.startsWith('loan') && !isTransfer && !(needsPot && chosen?.protected && out);

  async function save(asRule: boolean) {
    setBusy(true);
    setError(undefined);
    try {
      const where = needsPot ? chosen?.name : INTENT_LABEL[intent];
      if (asRule) {
        const r = await api.createRule({ counterparty_text: t.counterparty, direction: t.direction, intent, pot_id: needsPot ? pot : null, apply_now: true });
        refresh('data');
        toast(`Rule saved: “${t.counterparty}” → ${where}${r.sorted_now > 1 ? `. Sorted ${r.sorted_now} waiting.` : ''}`);
        return;
      }
      if (isLoan) {
        const r = await sortLoan(t, loan, pot!);
        refresh('data');
        const l = r.loan;
        toast(loan.settleWith != null ? `Settled up with ${l.person}` : loan.action === 'repay' ? `Repayment recorded: ${pkr(l.outstanding)} still owed by ${l.direction === 'lent' ? l.person : 'you'}`
          : l.kind === 'claim' ? `To claim back from ${l.person}: ${pkr(l.amount)}`
          : `Loan recorded: ${l.direction === 'lent' ? `${l.person} owes you` : `you owe ${l.person}`} ${pkr(l.amount)}`, {
          label: 'Undo', run: async () => { await api.unassign(t.id); refresh('data'); },
        });
        return;
      }
      if (isTransfer) {
        await api.sortAsTransfer(t.id, otherAcct);
        refresh('data');
        toast(`Transfer recorded with ${accounts.find((a) => a.id === otherAcct)?.name ?? 'the other account'}`, {
          label: 'Undo', run: async () => { await api.unassign(t.id); refresh('data'); },
        });
        return;
      }
      await api.assign(t.id, intent, needsPot ? pot : null, undefined, labelled ? label : undefined);
      refresh('data');
      toast(`Sorted into ${where}`, {
        label: 'Undo',
        run: async () => { await api.unassign(t.id); refresh('data'); },
      });
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  const applyBlocked = busy || (needsPot && pot === null) || (isLoan && !loanReady(loan)) || (isTransfer && otherAcct === null);
  const pick = needsPot ? (chosen ? potLabel(chosen) : null) : INTENT_LABEL[intent];
  const summary = pick && (intent === 'purchase' || intent === 'income' || !needsPot ? pick : `${INTENT_LABEL[intent]} · ${pick}`);
  const name = t.counterparty || (out ? 'Money out' : 'Money in');

  return (
    <article className={`card review-card${open ? ' open' : ''}`} aria-label={`${t.counterparty ?? 'Transaction'} ${pkr(t.amount)}`}>
      <div className="rc-head" onClick={(e) => { if (!(e.target as HTMLElement).closest('.rc-apply')) setOpen((o) => !o); }}>
        <Avatar name={t.counterparty || (out ? 'Out' : 'In')} />
        <div className="grow">
          <button type="button" className="rc-toggle ellipsis" aria-expanded={open} aria-controls={bodyId}
            onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}>{name}</button>
          {open ? (
            <div className="small muted">{acctName(accounts, t.account_id)} · {dayLabel(t.occurred_at)}, {time(t.occurred_at)}</div>
          ) : (
            <div className="small muted rc-pick">
              <span className="nowrap">{dayLabel(t.occurred_at)}</span>
              {summary && !applyBlocked ? (
                <span className={`rc-chip${following ? ' sug' : ''}`} title={following ? sug!.explanation : undefined}>
                  {following && <Sparkles size={12} aria-label="Tally’s suggestion" />}
                  {chosen && needsPot && <span className="swatch" style={{ background: potColor(chosen, pots) }} />}
                  <span className="ellipsis">{summary}</span>
                </span>
              ) : <span className="ellipsis">Needs sorting</span>}
            </div>
          )}
        </div>
        <div className="rc-side">
          <div className={`amt${out ? '' : ' in'}`}>{pkr(t.amount, { sign: out ? '-' : '+' })}</div>
          {!open && (applyBlocked ? (
            <span className="rc-more" aria-hidden><ChevronDown size={16} /> Sort</span>
          ) : (
            <button type="button" className="btn sm primary rc-apply" disabled={busy} onClick={() => save(false)}
              aria-label={`Apply once: ${summary ?? ''}`}>
              <Check size={15} /> Apply
            </button>
          ))}
          {open && <ChevronDown size={18} className="rc-caret" aria-hidden />}
        </div>
      </div>
      {open && <div className="rc-body stack" id={bodyId}>
      {t.fee && Number(t.fee) > 0 && <div className="small muted">Includes a bank fee of {pkr(t.fee)}</div>}
      {t.category && <div className="small muted">Bank says: {t.category}</div>}
      {sug && (
        <div className={following ? 'soft small row' : 'small muted row'} style={{ gap: 8, padding: following ? '10px 12px' : 0 }}>
          <Sparkles size={15} style={{ flex: 'none' }} />
          <span>{following ? '' : 'Tally suggested: '}{sug.explanation}{sug.flags.includes('protected_pot') && ' (protected pot)'}</span>
        </div>
      )}

      <div>
        <div className="small muted" style={{ marginBottom: 6 }}>What was it?</div>
        <div className="chips">
          {(out ? OUT_INTENTS : IN_INTENTS).filter((i) => i !== 'reversal' || t.related_txn_id != null).map((i) => (
            <button key={i} type="button" className={`chip${intent === i ? ' on' : ''}`} onClick={() => setIntent(i)}>
              {i === 'own_transfer' && <ArrowLeftRight size={14} />}{INTENT_LABEL[i]}
            </button>
          ))}
        </div>
      </div>

      {isLoan && <LoanFields t={t} c={loan} onChange={setLoan} />}

      {labelled && <LabelPicker value={label} onChange={setLabel} title="What was it for?" />}

      {needsPot ? (
        <div>
          <div className="small muted" style={{ marginBottom: 6 }}>{out ? 'Which pot paid for it?' : 'Which pot does it go into?'}</div>
          <div className="chips">
            {choices.map((p) => (
              <button key={p.id} type="button" className={`chip${pot === p.id ? ' on' : ''}${short(p) ? ' short' : ''}`} disabled={short(p)}
                title={short(p) ? `${potLabel(p)} has ${pkr(p.balance)}` : undefined} onClick={() => setPot(p.id)}>
                <span className="swatch" style={{ background: pot === p.id ? '#fff' : potColor(p, pots) }} />{potLabel(p)}
                {short(p) && <span className="chip-note">has {pkr(p.balance)}</span>}
              </button>
            ))}
          </div>
          {anyShort && <div className="tiny muted" style={{ marginTop: 6 }}>Dashed pots don’t have enough in them<InfoTip>Move money into one first, or split the payment across pots.</InfoTip></div>}
          {!out && !isLoan && unalloc && (
            <div style={{ marginTop: 10 }}>
              <div className="chips">
                {liveAccounts.map((a) => (
                  <button key={a.id} type="button" className="chip" disabled={busy} onClick={() => keepIn(a.id)}>Keep in {a.name} for now</button>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : (
        isTransfer ? <OtherAccountField t={t} accounts={accounts} value={otherAcct} onChange={setOtherAcct} />
          : <div className="small muted">No pot changes.</div>
      )}

      <ErrorNote error={error} />
      <div className="row" style={{ gap: 8 }}>
        <button className="btn primary grow" disabled={applyBlocked} onClick={() => save(false)}>
          <Check size={17} /> {isTransfer ? (otherAcct === null ? 'Choose the other account' : 'Record transfer') : isLoan && !loanReady(loan) ? 'Add the loan details' : needsPot && pot === null ? 'Choose a pot' : isLoan ? 'Record loan' : 'Apply once'}
        </button>
        {canRule && (
          <button className="btn soft" disabled={busy || (needsPot && pot === null)} onClick={() => save(true)} title={`Always sort “${t.counterparty}” like this`}>
            <Wand2 size={16} /> Save as rule
          </button>
        )}
      </div>
      <div className="row wrap" style={{ justifyContent: 'center', gap: 4 }}>
        {!isTransfer && intent !== 'reversal' && (
          <button type="button" className="btn sm" style={{ border: 0, background: 'none' }} disabled={busy} onClick={() => setSplitting(true)}>
            <Scissors size={14} /> Split it
          </button>
        )}
        <button type="button" className="btn sm" style={{ border: 0, background: 'none' }} disabled={busy}
          aria-label={`Discard ${t.counterparty || 'transaction'}`}
          title="Not a real payment, a duplicate or a test: take it out of Tally"
          onClick={async () => {
            setBusy(true); setError(undefined);
            try {
              await api.discard(t.id); refresh('data');
              toast('Discarded', { label: 'Undo', run: async () => { await api.restore(t.id); refresh('data'); } });
            } catch (e) { setError(e); } finally { setBusy(false); }
          }}>
          <Trash2 size={14} /> Discard
        </button>
      </div>
      </div>}
      {splitting && <SplitSheet t={t} pots={pots} onClose={() => setSplitting(false)} />}
    </article>
  );
}

/** Read the email Tally couldn't read, without leaving the app (REQ-ING-15). Fetched only when opened. */
function EmailCopy({ id }: { id: number }) {
  const [text, setText] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<unknown>();
  async function toggle() {
    if (!open && text === null) {
      try { setText((await api.reviewEmail(id)).text); } catch (e) { setError(e); return; }
    }
    setOpen((o) => !o);
  }
  return (
    <div style={{ marginTop: 6 }}>
      <button type="button" className="btn sm ghost" onClick={() => void toggle()} aria-expanded={open}>
        {open ? 'Hide email' : 'Show email'}
      </button>
      <ErrorNote error={error} />
      {open && text !== null && (
        <pre className="email-copy" aria-label="Email text">{text}</pre>
      )}
    </div>
  );
}

export default function Review() {
  const { user } = useSession();
  const pending = useLoad(() => api.transactions('pending', 500));
  const items = useLoad(api.review);
  const pots = useLoad(api.pots);
  const accounts = useLoad(api.accounts);
  const recent = useLoad(() => api.transactions('assigned', 5));
  const sugs = useLoad(api.suggestions);
  const transfers = useLoad(api.transfersNeedingPots);
  const unpaired = useLoad(api.transfersUnpaired);
  const suspected = useLoad(api.transfersSuspected);
  const [hidden, setHidden] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem(SUSPECT_HIDE) || '[]'); } catch { return []; } });
  const pairKey = (p: { out: Transaction; in: Transaction }) => `${p.out.id}-${p.in.id}`;
  const suspects = (suspected.data ?? []).filter((p) => !hidden.includes(pairKey(p)));
  const hide = (k: string) => { const next = [...hidden, k]; setHidden(next); try { localStorage.setItem(SUSPECT_HIDE, JSON.stringify(next)); } catch { /* private mode */ } };
  const [newPot, setNewPot] = useState(false);
  const [busyItem, setBusyItem] = useState<number | null>(null);

  const list = useMemo(() => [...(pending.data ?? [])].sort((a, b) => a.occurred_at.localeCompare(b.occurred_at)), [pending.data]);
  const total = list.length + (items.data?.length ?? 0) + (transfers.data?.length ?? 0) + (unpaired.data?.length ?? 0) + suspects.length;
  const ready = pending.data && pots.data && accounts.data && items.data;
  useEffect(() => { document.title = total ? `(${total}) Review · Tally` : 'Review · Tally'; return () => { document.title = 'Tally'; }; }, [total]);

  return (
    <div className="page">
      <PageHead eyebrow={total ? `${total} waiting` : 'Nothing waiting'} title="Review"
        actions={<button className="btn sm" onClick={() => setNewPot(true)}><Plus size={16} /> New pot</button>} />
      <ErrorNote error={pending.error || items.error} />
      {!ready ? <Skeleton h={220} /> : (
        <div className="stack">
          {user?.sort_mode === 'auto' && (pending.data?.length ?? 0) > 0 && (
            <div className="small muted">Sorted for you after a day<InfoTip>If you don’t answer within a day, Tally applies its suggestion and marks it “sorted by Tally”. Protected pots, loans and transfers always wait for you.</InfoTip></div>
          )}
          {items.data!.map((it) => (
            <div key={it.id} className="card pad row" style={{ alignItems: 'flex-start' }}>
              <span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><AlertTriangle size={18} /></span>
              <div className="grow">
                <b>{REASON[it.reason] ?? 'Needs a look'}</b>
                {it.detail && <div className="small muted" style={{ overflowWrap: 'anywhere' }}>{it.detail}</div>}
                <div className="tiny muted">{dayLabel(it.created_at)}, {time(it.created_at)} · not recorded</div>
                {it.has_email && <EmailCopy id={it.id} />}
              </div>
              <button className="btn sm" disabled={busyItem === it.id} onClick={async () => {
                setBusyItem(it.id);
                try { await api.resolveReview(it.id); refresh('data'); } finally { setBusyItem(null); }
              }}>Dismiss</button>
            </div>
          ))}

          {suspects.map((p) => <SuspectedTransferCard key={pairKey(p)} pair={p} accounts={accounts.data!} onHide={() => hide(pairKey(p))} />)}

          {(unpaired.data ?? []).map((t) => <MissingSideCard key={t.id} t={t} accounts={accounts.data!} />)}

          {(transfers.data ?? []).map((t) => <TransferPotsCard key={t.transaction_id} t={t} pots={pots.data!} accounts={accounts.data!} />)}

          {list.map((t, i) => <ReviewCard key={t.id} t={t} pots={pots.data!} accounts={accounts.data!} startOpen={i === 0} sug={sugs.data?.find((x) => x.transaction_id === t.id)} />)}

          {total === 0 && (
            <div className="empty">
              <div className="ring"><Check size={44} /></div>
              <h2 style={{ fontSize: 22, margin: '0 0 6px' }}>All caught up</h2>
              <p className="muted small" style={{ margin: 0 }}>Every transaction is in a pot.</p>
              <Link to="/summaries" className="btn soft" style={{ marginTop: 16 }}><LineChart size={17} /> See this month’s spending</Link>
            </div>
          )}

          {(recent.data?.length ?? 0) > 0 && (
            <>
              <h2>Recently sorted</h2>
              <div className="card list">
                {recent.data!.map((t) => {
                  const p = pots.data!.find((x) => x.id === t.pot_id);
                  return (
                    <div key={t.id} className="item">
                      <Avatar name={t.counterparty} />
                      <span className="grow"><b className="ellipsis" style={{ display: 'block' }}>{t.counterparty || 'Transaction'}</b>
                        <span className="sub">{INTENT_LABEL[t.intent ?? 'other']}{p ? ` · ${potLabel(p)}` : ''}{t.auto_sorted ? ' · sorted by Tally' : ''}</span></span>
                      {t.auto_sorted && <button className="btn sm" aria-label={`Undo ${t.counterparty || 'transaction'}`} onClick={async () => { await api.unassign(t.id); refresh('data'); }}>Undo</button>}
                      <span className={`amt${t.direction === 'credit' ? ' in' : ''}`}>{pkr(t.amount, { sign: t.direction === 'debit' ? '-' : '+' })}</span>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}
      {newPot && <NewPotSheet onClose={() => setNewPot(false)} />}
    </div>
  );
}
