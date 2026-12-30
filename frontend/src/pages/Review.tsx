import { LabelPicker } from '../components/Labels';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, ArrowLeftRight, Check, Layers, LineChart, Plus, Scissors, Sparkles, Trash2, Wand2 } from 'lucide-react';
import { api } from '../api/client';
import { useSession } from '../lib/session';
import type { Account, Intent, Pot, Suggestion, Transaction } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { dayLabel, time } from '../lib/dates';
import { pkr, toPaisa } from '../lib/money';
import { INTENT_LABEL, potColor, potLabel } from '../lib/pots';
import { Avatar, ErrorNote, InfoTip, Money, Skeleton, TallyMark, TallyProgress, useToast } from '../components/ui';
import { NewPotSheet } from '../components/forms';
import { TransferPotsCard } from '../components/TransferPots';
import { MissingSideCard, OtherAccountField } from '../components/TransferSide';
import { LoanFields, loanChoiceFrom, loanReady, sortLoan, useLoanChoice } from '../components/LoanSort';
import { SplitSheet } from '../components/Split';
import { PotShares, sharesReady } from '../components/PotShares';
import type { Share } from '../lib/shares';
import { DescribePayment } from '../components/DescribePayment';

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

/** The one payment being sorted right now: who, how much, what it was and which pot paid. */
function ReviewCard({ t, pots, accounts, sug, onSkip, ai }: { t: Transaction; pots: Pot[]; accounts: Account[]; sug?: Suggestion; onSkip?: () => void; ai?: boolean }) {
  const toast = useToast();
  const out = t.direction === 'debit';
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
  // REQ-REV-15: several pots pay together. It opens by itself when no single pot can pay but some can between them.
  const total = toPaisa(t.amount);
  const funded = choices.filter((p) => toPaisa(p.balance) > 0);
  const onePotCan = choices.some((p) => !short(p));
  const canCombine = out && funded.length > 1 && funded.reduce((n, p) => n + toPaisa(p.balance), 0) >= total;
  const [several, setSeveral] = useState<boolean | null>(null);
  const combining = needsPot && canCombine && (several ?? !onePotCan);
  const [shares, setShares] = useState<Share[]>([]);
  const paying = combining ? sharesReady(shares, total, choices) : null;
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
  const canRule = !!t.counterparty && !intent.startsWith('loan') && !isTransfer && !combining && !(needsPot && chosen?.protected && out);

  async function save(asRule: boolean) {
    setBusy(true);
    setError(undefined);
    try {
      // Several pots, unless only one of them ended up paying anything
      const from = paying && paying.length > 1 ? paying : undefined;
      const potId = from ? null : paying ? paying[0].pot_id : pot;
      const where = from ? `${from.length} pots` : needsPot ? choices.find((p) => p.id === potId)?.name : INTENT_LABEL[intent];
      if (asRule) {
        const r = await api.createRule({ counterparty_text: t.counterparty, direction: t.direction, intent, pot_id: needsPot ? pot : null, apply_now: true });
        refresh('data');
        toast(`Rule saved: “${t.counterparty}” → ${where}${r.sorted_now > 1 ? `. Sorted ${r.sorted_now} waiting.` : ''}`);
        return;
      }
      if (isLoan) {
        const r = await sortLoan(t, loan, potId, from);
        refresh('data');
        const l = r.loan;
        toast(loan.settleWith != null ? `Settled up with ${l.person}` : loan.action === 'repay' ? (l.settled ? `Repayment recorded: ${l.direction === 'lent' ? `${l.person} has` : 'you have'} paid it all back` : `Repayment recorded: ${pkr(l.outstanding)} still owed by ${l.direction === 'lent' ? l.person : 'you'}`)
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
      await api.assign(t.id, intent, needsPot ? potId : null, undefined, labelled ? label : undefined, from);
      refresh('data');
      toast(from ? `Paid from ${where}` : `Sorted into ${where}`, {
        label: 'Undo',
        run: async () => { await api.unassign(t.id); refresh('data'); },
      });
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  const applyBlocked = busy || (combining ? !paying : needsPot && pot === null) || (isLoan && !loanReady(loan)) || (isTransfer && otherAcct === null);
  const name = t.counterparty || (out ? 'Money out' : 'Money in');

  const sortText = isTransfer ? (otherAcct === null ? 'Choose the other account' : 'Record transfer')
    : isLoan && !loanReady(loan) ? 'Add the loan details'
    : combining && !paying ? (shares.length ? 'Cover the full amount' : 'Choose the pots')
    : !combining && needsPot && pot === null ? 'Choose a pot'
    : isLoan ? 'Record loan'
    : paying ? (paying.length > 1 ? `Pay from ${paying.length} pots` : `Sort into ${potLabel(choices.find((p) => p.id === paying[0].pot_id))}`)
    : needsPot && chosen ? `Sort into ${potLabel(chosen)}`
    : `Sort as ${INTENT_LABEL[intent].toLowerCase()}`;

  return (
    <article className="review-one" aria-label={`${t.counterparty ?? 'Transaction'} ${pkr(t.amount)}`}>
      <header className="ro-hero">
        <Avatar name={t.counterparty || (out ? 'Out' : 'In')} size={56} />
        <div className="ro-name">{name}</div>
        <Money value={t.amount} sign={out ? '' : '+'} className={`ro-amount${out ? '' : ' in'}`} />
        <div className="small muted">{acctName(accounts, t.account_id)} · {dayLabel(t.occurred_at)}, {time(t.occurred_at)}</div>
        {(t.fee && Number(t.fee) > 0) || t.category ? (
          <div className="tiny muted">{t.fee && Number(t.fee) > 0 ? `Includes a bank fee of ${pkr(t.fee)}` : ''}{t.fee && Number(t.fee) > 0 && t.category ? ' · ' : ''}{t.category ? `Bank says: ${t.category}` : ''}</div>
        ) : null}
      </header>

      {sug && (
        <div className={`ro-sug small${following ? ' on' : ''}`}>
          <Sparkles size={14} style={{ flex: 'none' }} />
          <span>{following ? '' : 'Tally suggested: '}{sug.explanation}{sug.flags.includes('protected_pot') && ' (protected pot)'}</span>
        </div>
      )}

      {ai && <DescribePayment t={t} pot={needsPot && !combining ? pot : null} />}

      <div className="stack" style={{ gap: 10 }}>
        <div className="ro-q">{ai ? 'Or sort it yourself: what was it?' : 'What was it?'}</div>
        <div className="ro-intents" role="group" aria-label="What was it?">
          {(out ? OUT_INTENTS : IN_INTENTS).filter((i) => i !== 'reversal' || t.related_txn_id != null).map((i) => (
            <button key={i} type="button" aria-pressed={intent === i} className={intent === i ? 'on' : ''} onClick={() => setIntent(i)}>
              {INTENT_LABEL[i]}
            </button>
          ))}
        </div>
      </div>

      {isLoan && <LoanFields t={t} c={loan} onChange={setLoan} />}

      {needsPot ? (
        <div className="stack" style={{ gap: 10 }}>
          <div className="ro-q">{combining ? 'Which pots paid for it?' : out ? 'Which pot paid for it?' : 'Which pot does it go into?'}</div>
          {combining && !onePotCan && <div className="tiny muted">No single pot has {pkr(t.amount)}, so pick a few and choose how much comes from each.</div>}
          {combining ? <PotShares total={total} pots={pots} choices={choices} shares={shares} onChange={(s) => { touched.current = true; setShares(s); }} /> : <div className="ro-pots">
            {choices.map((p) => (
              <button key={p.id} type="button" aria-pressed={pot === p.id} className={`ro-pot${pot === p.id ? ' on' : ''}${short(p) ? ' short' : ''}`} disabled={short(p)}
                title={short(p) ? `${potLabel(p)} has ${pkr(p.balance)}` : undefined} onClick={() => setPot(p.id)}>
                <span className="dot8" style={{ background: potColor(p, pots), width: 10, height: 10, borderRadius: 5 }} />
                <span className="ellipsis">{potLabel(p)}</span>
                {short(p) && <span className="chip-note">has {pkr(p.balance)}</span>}
              </button>
            ))}
          </div>}
          {!combining && anyShort && <div className="tiny muted">{onePotCan || !out ? 'Greyed pots don’t have enough in them' : 'All your pots together don’t have enough for this'}<InfoTip>{canCombine ? 'Pay from more than one pot, or move money into one first.' : 'Move money into one first, or set your pots’ amounts on the Pots page if they are out of step.'}</InfoTip></div>}
          {canCombine && (onePotCan || !combining) && (
            <button type="button" className="link-btn ps-switch" disabled={busy} onClick={() => {
              if (!combining && !shares.length && pot !== null) setShares([{ pot, set: null }]);
              setSeveral(!combining);
            }}><Layers size={14} /> {combining ? 'Pay from one pot' : 'Pay from more than one pot'}</button>
          )}
          {!out && !isLoan && unalloc && (
            <div className="chips">
              {liveAccounts.map((a) => (
                <button key={a.id} type="button" className="chip" disabled={busy} onClick={() => keepIn(a.id)}>Keep in {a.name} for now</button>
              ))}
            </div>
          )}
        </div>
      ) : (
        isTransfer ? <OtherAccountField t={t} accounts={accounts} value={otherAcct} onChange={setOtherAcct} />
          : <div className="small muted">No pot changes.</div>
      )}

      {labelled && <LabelPicker value={label} onChange={setLabel} title="What was it for?" compact />}

      <ErrorNote error={error} />
      <div className="ro-more">
        {canRule && (
          <button type="button" className="link-btn" disabled={busy || (needsPot && pot === null)} onClick={() => save(true)} title={`Always sort “${t.counterparty}” like this`}>
            <Wand2 size={14} /> Save as rule
          </button>
        )}
        {!isTransfer && intent !== 'reversal' && (
          <button type="button" className="link-btn" disabled={busy} onClick={() => setSplitting(true)}><Scissors size={14} /> Split it</button>
        )}
        <button type="button" className="link-btn quiet" disabled={busy}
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

      <div className="ro-actions">
        {onSkip && <button type="button" className="btn ro-skip" disabled={busy} onClick={onSkip}>Skip</button>}
        <button className="btn primary grow" disabled={applyBlocked} onClick={() => save(false)}>{sortText}</button>
      </div>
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
  const pending = useLoad(() => api.transactions('pending', 500), [], 'txns:pending:500');
  const items = useLoad(api.review, [], 'review-items');
  const pots = useLoad(api.pots, [], 'pots');
  const accounts = useLoad(api.accounts, [], 'accounts');
  const recent = useLoad(() => api.transactions('assigned', 5), [], 'txns:assigned:5');
  const sugs = useLoad(api.suggestions, [], 'suggestions');
  const transfers = useLoad(api.transfersNeedingPots, [], 'transfers-pots');
  const unpaired = useLoad(api.transfersUnpaired, [], 'transfers-unpaired');
  const suspected = useLoad(api.transfersSuspected, [], 'transfers-suspected');
  const [hidden, setHidden] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem(SUSPECT_HIDE) || '[]'); } catch { return []; } });
  const pairKey = (p: { out: Transaction; in: Transaction }) => `${p.out.id}-${p.in.id}`;
  const suspects = (suspected.data ?? []).filter((p) => !hidden.includes(pairKey(p)));
  const hide = (k: string) => { const next = [...hidden, k]; setHidden(next); try { localStorage.setItem(SUSPECT_HIDE, JSON.stringify(next)); } catch { /* private mode */ } };
  const [newPot, setNewPot] = useState(false);
  const [busyItem, setBusyItem] = useState<number | null>(null);

  const list = useMemo(() => [...(pending.data ?? [])].sort((a, b) => a.occurred_at.localeCompare(b.occurred_at)), [pending.data]);
  // One payment at a time, oldest first. Skip sends it to the back of the queue for this visit.
  const [skipped, setSkipped] = useState<number[]>([]);
  const queue = useMemo(() => {
    const rank = (t: Transaction) => skipped.indexOf(t.id);
    return [...list].sort((a, b) => rank(a) - rank(b));
  }, [list, skipped]);
  const current = queue[0];
  // Progress for this visit: how many have been sorted since the page opened.
  const most = useRef(0);
  most.current = Math.max(most.current, list.length);
  const doneHere = most.current - list.length;
  const total = list.length + (items.data?.length ?? 0) + (transfers.data?.length ?? 0) + (unpaired.data?.length ?? 0) + suspects.length;
  const ready = pending.data && pots.data && accounts.data && items.data;
  useEffect(() => { document.title = total ? `(${total}) Review · Tally` : 'Review · Tally'; return () => { document.title = 'Tally'; }; }, [total]);

  return (
    <div className="page review">
      <header className="page-head">
        <div className="titles"><h1>Review</h1></div>
        {list.length > 0 && (
          <div className="review-count" aria-label={`${doneHere + 1} of ${most.current} to sort`}>
            <TallyProgress done={doneHere + 1} total={most.current} />
            <span className="small muted">{doneHere + 1} of {most.current}</span>
          </div>
        )}
      </header>
      <ErrorNote error={pending.error || items.error} />
      {!ready ? <Skeleton h={320} /> : (
        <div className="stack" style={{ gap: 16 }}>
          {user?.sort_mode === 'auto' && (pending.data?.length ?? 0) > 0 && (
            <div className="small muted">Sorted for you after a day<InfoTip>If you don’t answer within a day, Tally applies its suggestion and marks it “sorted by Tally”. Protected pots, loans and transfers always wait for you.</InfoTip></div>
          )}
          {items.data!.map((it) => (
            <div key={it.id} className="card pad row" style={{ alignItems: 'flex-start' }}>
              <span className="tile-icon" style={{ color: 'var(--accent)' }}><AlertTriangle size={18} /></span>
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

          {current && (
            <ReviewCard key={current.id} t={current} pots={pots.data!} accounts={accounts.data!} ai={!!user?.llm_opt_in}
              sug={sugs.data?.find((x) => x.transaction_id === current.id)}
              onSkip={queue.length > 1 ? () => setSkipped((k) => [...k.filter((x) => x !== current.id), current.id]) : undefined} />
          )}
          {!current && total > 0 && (
            <div className="small muted" style={{ textAlign: 'center' }}>No payments to sort. The items above need a look.</div>
          )}

          {total === 0 && (
            <div className="empty">
              <div className="ring"><TallyMark size={44} /></div>
              <h2 style={{ fontSize: 22, margin: '0 0 6px' }}>All caught up</h2>
              <p className="muted small" style={{ margin: 0 }}>Every transaction is in a pot.</p>
              <Link to="/summaries" className="btn soft" style={{ marginTop: 16 }}><LineChart size={17} /> See this month’s spending</Link>
            </div>
          )}

          {!current && (recent.data?.length ?? 0) > 0 && (
            <>
              <div className="eyebrow-caps" style={{ marginTop: 12 }}>Recently sorted</div>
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
      {pots.data && <div className="review-newpot"><button className="link-btn" onClick={() => setNewPot(true)}><Plus size={14} /> New pot</button></div>}
      {newPot && <NewPotSheet onClose={() => setNewPot(false)} />}
    </div>
  );
}
