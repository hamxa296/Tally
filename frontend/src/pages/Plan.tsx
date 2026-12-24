import { Select } from '../components/Select';
import { DateField } from '../components/DateField';
import { useState } from 'react';
import { CalendarClock, Check, Gauge, Plus, Repeat as RepeatIcon, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { Commitment, Label, Limit, LimitPeriod, Pot, Repeat, SpottedBill } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { useFeatures } from '../lib/features';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { potColor, potLabel } from '../lib/pots';
import { ErrorNote, InfoTip, PageHead, Sheet, Skeleton, useToast } from '../components/ui';
import { useLabels } from '../components/Labels';

const TZ = 'Asia/Karachi';
export const todayISO = () => new Date().toLocaleDateString('en-CA', { timeZone: TZ });

export function dueLabel(d: string): string {
  const days = Math.round((Date.parse(`${d}T00:00:00Z`) - Date.parse(`${todayISO()}T00:00:00Z`)) / 86_400_000);
  if (days < 0) return `${-days} day${days === -1 ? '' : 's'} overdue`;
  if (days === 0) return 'Due today';
  if (days === 1) return 'Due tomorrow';
  if (days < 7) return `Due in ${days} days`;
  return `Due ${new Date(`${d}T12:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}`;
}

const PERIOD_NOW: Record<LimitPeriod, string> = { day: 'Today', week: 'This week', month: 'This month' };
const PERIODS: [LimitPeriod, string][] = [['day', 'Daily'], ['week', 'Weekly'], ['month', 'Monthly']];
const REPEAT_LABEL: Record<Repeat, string> = { month: 'Every month', year: 'Every year' };

/** Bar + text for one limit. Warns at 80%, red at 100% (REQ-PRT-05). */
export function LimitBar({ l, label }: { l: Limit; label?: string }) {
  const color = l.level === 'over' ? 'var(--danger)' : l.level === 'warn' ? '#E8A33D' : 'var(--pos)';
  return (
    <div className="stack" style={{ gap: 5 }}>
      <div className="row small" style={{ gap: '2px 6px', flexWrap: 'wrap' }}>
        <span style={{ whiteSpace: 'nowrap', flex: '1 0 auto' }}>{label ?? PERIOD_NOW[l.period]}</span>
        <span style={{ whiteSpace: 'nowrap', color: l.level === 'ok' ? undefined : color, fontWeight: l.level === 'ok' ? 400 : 700 }}>
          {pkr(l.spent)} of {pkr(l.limit)}
        </span>
      </div>
      <div className="bar"><div style={{ width: `${Math.min(100, l.ratio * 100)}%`, background: color }} /></div>
      {l.level !== 'ok' && <span className="tiny" style={{ color }}>{l.level === 'over' ? 'Over the limit' : `${Math.round(l.ratio * 100)}% used`}</span>}
    </div>
  );
}

/** Limits for one pot, one label (REQ-PRT-06) or everything: daily, weekly and monthly. */
export function LimitSheet({ pot, label, limits, onClose }: { pot: Pot | null; label?: Label | null; limits: Limit[]; onClose: () => void }) {
  const toast = useToast();
  const mine = (p: LimitPeriod) => limits.find((l) => l.period === p && (label ? l.label_id === label.id : l.pot_id === (pot?.id ?? null) && !l.label_id));
  const [vals, setVals] = useState<Record<LimitPeriod, string>>({ day: mine('day')?.limit ?? '', week: mine('week')?.limit ?? '', month: mine('month')?.limit ?? '' });
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true); setError(undefined);
    try {
      for (const [period] of PERIODS) {
        const v = vals[period];
        const cur = mine(period);
        if (!String(v).trim()) { if (cur) await api.deleteLimit(cur.id); continue; }
        const a = parseAmount(String(v));
        if (!a) throw new Error('Limits must be amounts greater than zero.');
        await api.setLimit(period, a, label ? null : pot?.id ?? null, label?.id ?? null);
      }
      refresh('data'); toast('Limits saved'); onClose();
    } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Sheet title={label ? `${label.name} limits` : pot ? `${pot.name} limits` : 'Overall limits'} onClose={onClose}>
      <div className="stack">
        {PERIODS.map(([p, name]) => (
          <label key={p} className="field">{name} limit (PKR)
            <input className="input" inputMode="decimal" value={vals[p]} onChange={(e) => setVals({ ...vals, [p]: e.target.value })} placeholder="No limit" />
          </label>
        ))}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy} onClick={save}>Save limits</button>
      </div>
    </Sheet>
  );
}

function CommitmentSheet({ pots, c, onClose }: { pots: Pot[]; c?: Commitment; onClose: () => void }) {
  const toast = useToast();
  const withPots = useFeatures().has('pots');
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived);
  const [name, setName] = useState(c?.name ?? '');
  const [amount, setAmount] = useState(c?.amount ?? '');
  const [due, setDue] = useState(c?.due_date ?? todayISO());
  const [pot, setPot] = useState<string>(c?.pot_id ? String(c.pot_id) : !withPots ? '' : String(choices.find((p) => p.kind === 'user')?.id ?? ''));
  const [repeat, setRepeat] = useState<Repeat | ''>(c?.repeat ?? '');
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const save = async () => {
    const a = parseAmount(String(amount));
    if (!a) { setError(new Error('Enter an amount greater than zero.')); return; }
    setBusy(true); setError(undefined);
    try {
      const body = { name: name.trim(), amount: a, due_date: due, pot_id: pot ? +pot : null, repeat: repeat || null };
      if (c) await api.updateCommitment(c.id, body); else await api.addCommitment(body);
      refresh('data'); toast(c ? 'Bill updated' : 'Bill added'); onClose();
    } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Sheet title={c ? 'Edit bill' : 'Upcoming bill'} onClose={onClose}>
      <div className="stack">
        <label className="field">What is it?<input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Mess bill, semester fee, phone package…" maxLength={80} /></label>
        <label className="field">Amount (PKR)<input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="0" /></label>
        <div className="field">Due date<DateField value={due} onChange={setDue} label="Due date" /></div>
        <label className="field">Repeats
          <Select className="input" value={repeat} onChange={(e) => setRepeat(e.target.value as Repeat | '')}>
            <option value="">Just once</option>
            <option value="month">Every month</option>
            <option value="year">Every year</option>
          </Select>
        </label>
        {withPots && <label className="field">Paid from
          <Select className="input" value={pot} onChange={(e) => setPot(e.target.value)}>
            <option value="">No pot</option>
            {choices.map((p) => <option key={p.id} value={p.id}>{potLabel(p)}</option>)}
          </Select>
        </label>}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || !name.trim()} onClick={save}>{c ? 'Save' : 'Add bill'}</button>
        {c && <button className="btn danger block" disabled={busy} onClick={async () => { await api.deleteCommitment(c.id); refresh('data'); toast('Bill deleted'); onClose(); }}><Trash2 size={16} /> Delete</button>}
      </div>
    </Sheet>
  );
}

/** REQ-RCP-01: a payee paid about monthly for about the same amount, not added as a bill yet. */
function SpottedRow({ b }: { b: SpottedBill }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const add = async () => {
    setBusy(true);
    try {
      await api.addCommitment({ name: b.name, amount: b.amount, due_date: b.next_due, pot_id: b.pot_id, repeat: 'month' });
      refresh('data'); toast(`${b.name} added as a monthly bill`);
    } catch { setBusy(false); }
  };
  const no = async () => { setBusy(true); await api.dismissSpotted(b.key).catch(() => {}); refresh('data'); };
  return (
    <div className="soft stack" style={{ gap: 8, padding: '10px 12px' }}>
      <div className="row small" style={{ gap: 8 }}>
        <RepeatIcon size={15} style={{ flex: 'none' }} />
        <span className="grow"><b>{b.name}</b> looks monthly · {pkr(b.amount)}</span>
      </div>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn sm primary" disabled={busy} onClick={add}>Add as bill</button>
        <button className="btn sm" disabled={busy} onClick={no}>Not a bill</button>
      </div>
    </div>
  );
}

export default function Plan() {
  const withPots = useFeatures().has('pots');
  const toast = useToast();
  const limits = useLoad(api.limits, [], 'limits');
  const bills = useLoad(() => api.commitments(), [], 'commitments');
  const pots = useLoad(api.pots, [], 'pots');
  const spotted = useLoad(api.spottedBills, [], 'spotted');
  const labels = useLabels();
  const [sheet, setSheet] = useState<null | { limit: Pot | null; label?: Label | null } | { bill?: Commitment }>(null);
  const overall = (limits.data ?? []).filter((l) => l.pot_id === null && !l.label_id);
  const perPot = (limits.data ?? []).filter((l) => l.pot_id !== null);
  const perLabel = (limits.data ?? []).filter((l) => !!l.label_id);
  const limitedLabels = (labels.data ?? []).filter((x) => perLabel.some((l) => l.label_id === x.id));
  const freeLabels = (labels.data ?? []).filter((x) => !x.archived && !perLabel.some((l) => l.label_id === x.id));
  const userPots = (withPots ? pots.data ?? [] : []).filter((p) => p.kind === 'user' && !p.archived);
  const totalDue = (bills.data ?? []).reduce((s, c) => s + toPaisa(c.amount), 0) / 100;

  return (
    <div className="page">
      <PageHead back="/more" eyebrow="Plan ahead" title="Bills & limits" actions={
        <button className="btn primary" onClick={() => setSheet({})}><Plus size={17} /> Upcoming bill</button>} />
      <ErrorNote error={limits.error || bills.error} />
      {!limits.data || !bills.data || !pots.data ? <Skeleton h={120} n={2} /> : (
        <div className="grid cols-2" style={{ alignItems: 'start' }}>
          <section className="card stack" style={{ gap: 0 }}>
            <div className="row" style={{ padding: '16px 16px 8px' }}>
              <span className="tile-icon"><CalendarClock size={18} /></span>
              <span className="grow"><b>Upcoming bills</b><div className="small muted">{bills.data.length ? `${pkr(totalDue.toFixed(2))} still to pay` : 'Nothing coming up'}</div></span>
            </div>
            {(spotted.data ?? []).length > 0 && (
              <div className="stack" style={{ gap: 8, padding: '0 16px 12px' }} aria-label="Looks like a bill">
                {spotted.data!.map((b) => <SpottedRow key={b.key} b={b} />)}
              </div>
            )}
            <div className="list">
              {bills.data.map((c) => {
                const p = withPots ? pots.data!.find((x) => x.id === c.pot_id) : undefined;
                const overdue = c.due_date < todayISO();
                return (
                  <div key={c.id} className="item">
                    <button className="grow" style={{ background: 'none', border: 0, padding: 0, textAlign: 'left', cursor: 'pointer' }} onClick={() => setSheet({ bill: c })}>
                      <b>{c.name}</b>
                      <div className="sub row" style={{ gap: 6 }}>
                        {p && <span className="swatch" style={{ background: potColor(p, pots.data) }} />}
                        <span style={overdue ? { color: 'var(--danger)', fontWeight: 600 } : undefined}>{dueLabel(c.due_date)}</span>{p ? ` · ${potLabel(p)}` : ''}
                        {c.repeat && <span className="row" style={{ gap: 3 }} title={REPEAT_LABEL[c.repeat]}>· <RepeatIcon size={12} aria-label={REPEAT_LABEL[c.repeat]} /></span>}
                      </div>
                    </button>
                    <span className="amt">{pkr(c.amount)}</span>
                    <button className="btn sm" aria-label={`Mark ${c.name} paid`} onClick={async () => { await api.updateCommitment(c.id, { done: true }); refresh('data'); toast(c.repeat ? `${c.name} paid. Next one added.` : `${c.name} marked paid`); }}><Check size={15} /> Paid</button>
                  </div>
                );
              })}
            </div>
          </section>

          <section className="card pad stack">
            <div className="row">
              <span className="tile-icon"><Gauge size={18} /></span>
              <span className="grow"><b>Spending limits</b><InfoTip>Tally warns at 80% and when you go over. It never blocks a payment.</InfoTip></span>
              <button className="btn sm" onClick={() => setSheet({ limit: null })}>Overall</button>
            </div>
            {overall.map((l) => <LimitBar key={l.id} l={l} label={`All spending ${PERIOD_NOW[l.period].toLowerCase()}`} />)}
            {overall.length === 0 && <p className="small muted" style={{ margin: 0 }}>No overall limit yet.</p>}
            {withPots && <div className="list" style={{ borderTop: '1px solid var(--line)', marginTop: 4 }}>
              {userPots.map((p) => {
                const ls = perPot.filter((l) => l.pot_id === p.id);
                return (
                  <button key={p.id} className="item" style={{ padding: '12px 0', display: 'block' }} onClick={() => setSheet({ limit: p })}>
                    <div className="row" style={{ marginBottom: ls.length ? 8 : 0 }}><span className="swatch" style={{ background: potColor(p, pots.data) }} /><b className="grow">{potLabel(p)}</b>{!ls.length && <span className="small muted">Set limit</span>}</div>
                    <div className="stack" style={{ gap: 8 }}>{ls.map((l) => <LimitBar key={l.id} l={l} />)}</div>
                  </button>
                );
              })}
            </div>}
            <div className="list" aria-label="Label limits" style={{ borderTop: '1px solid var(--line)' }}>
              {limitedLabels.map((x) => (
                <button key={x.id} className="item" style={{ padding: '12px 0', display: 'block' }} onClick={() => setSheet({ limit: null, label: x })}>
                  <div className="row" style={{ marginBottom: 8 }}><span className="swatch" style={{ background: x.color }} /><b className="grow">{x.name}</b></div>
                  <div className="stack" style={{ gap: 8 }}>{perLabel.filter((l) => l.label_id === x.id).map((l) => <LimitBar key={l.id} l={l} />)}</div>
                </button>
              ))}
              {freeLabels.length > 0 && (
                <label className="row small" style={{ padding: '12px 0', gap: 8 }}>
                  <span className="grow muted">Limit a label</span>
                  <Select className="input" style={{ width: 'auto' }} aria-label="Limit a label" value=""
                    onChange={(e) => { const x = freeLabels.find((l) => l.id === +e.target.value); if (x) setSheet({ limit: null, label: x }); }}>
                    <option value="">Choose…</option>
                    {freeLabels.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                  </Select>
                </label>
              )}
            </div>
          </section>
        </div>
      )}
      {sheet && 'limit' in sheet && limits.data && <LimitSheet pot={sheet.limit} label={sheet.label} limits={limits.data} onClose={() => setSheet(null)} />}
      {sheet && !('limit' in sheet) && pots.data && <CommitmentSheet pots={pots.data} c={sheet.bill} onClose={() => setSheet(null)} />}
    </div>
  );
}
