import { useState } from 'react';
import { CalendarClock, Check, Gauge, HandCoins, Plus, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { Commitment, Limit, LimitPeriod, Pot } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { potColor } from '../lib/pots';
import { Avatar, ErrorNote, PageHead, Sheet, Skeleton, useToast } from '../components/ui';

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

/** Bar + text for one limit. Warns at 80%, red at 100% (REQ-PRT-05). */
export function LimitBar({ l, label }: { l: Limit; label?: string }) {
  const color = l.level === 'over' ? 'var(--danger)' : l.level === 'warn' ? '#E8A33D' : 'var(--primary)';
  return (
    <div className="stack" style={{ gap: 5 }}>
      <div className="row small" style={{ gap: 6 }}>
        <span className="grow">{label ?? (l.period === 'day' ? 'Today' : 'This month')}</span>
        <span style={{ color: l.level === 'ok' ? undefined : color, fontWeight: l.level === 'ok' ? 400 : 700 }}>
          {pkr(l.spent)} of {pkr(l.limit)}
        </span>
      </div>
      <div className="bar"><div style={{ width: `${Math.min(100, l.ratio * 100)}%`, background: color }} /></div>
      {l.level !== 'ok' && <span className="tiny" style={{ color }}>{l.level === 'over' ? 'Over the limit' : `${Math.round(l.ratio * 100)}% used`}</span>}
    </div>
  );
}

export function LimitSheet({ pot, limits, onClose }: { pot: Pot | null; limits: Limit[]; onClose: () => void }) {
  const toast = useToast();
  const mine = (p: LimitPeriod) => limits.find((l) => l.period === p && l.pot_id === (pot?.id ?? null));
  const [day, setDay] = useState(mine('day')?.limit ?? '');
  const [month, setMonth] = useState(mine('month')?.limit ?? '');
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true); setError(undefined);
    try {
      for (const [period, v] of [['day', day], ['month', month]] as [LimitPeriod, string][]) {
        const cur = mine(period);
        if (!String(v).trim()) { if (cur) await api.deleteLimit(cur.id); continue; }
        const a = parseAmount(String(v));
        if (!a) throw new Error('Limits must be amounts greater than zero.');
        await api.setLimit(period, a, pot?.id ?? null);
      }
      refresh(); toast('Limits saved'); onClose();
    } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Sheet title={pot ? `${pot.name} limits` : 'Overall limits'} onClose={onClose}>
      <div className="stack">
        <p className="small muted" style={{ margin: 0 }}>Tally warns you at 80% and when you go over. It never blocks a payment. Leave a box empty for no limit.</p>
        <label className="field">Daily limit (PKR)<input className="input" inputMode="decimal" value={day} onChange={(e) => setDay(e.target.value)} placeholder="No limit" /></label>
        <label className="field">Monthly limit (PKR)<input className="input" inputMode="decimal" value={month} onChange={(e) => setMonth(e.target.value)} placeholder="No limit" /></label>
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy} onClick={save}>Save limits</button>
      </div>
    </Sheet>
  );
}

function CommitmentSheet({ pots, c, onClose }: { pots: Pot[]; c?: Commitment; onClose: () => void }) {
  const toast = useToast();
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived);
  const [name, setName] = useState(c?.name ?? '');
  const [amount, setAmount] = useState(c?.amount ?? '');
  const [due, setDue] = useState(c?.due_date ?? todayISO());
  const [pot, setPot] = useState<string>(c?.pot_id ? String(c.pot_id) : String(choices.find((p) => p.kind === 'user')?.id ?? ''));
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const save = async () => {
    const a = parseAmount(String(amount));
    if (!a) { setError(new Error('Enter an amount greater than zero.')); return; }
    setBusy(true); setError(undefined);
    try {
      const body = { name: name.trim(), amount: a, due_date: due, pot_id: pot ? +pot : null };
      if (c) await api.updateCommitment(c.id, body); else await api.addCommitment(body);
      refresh(); toast(c ? 'Bill updated' : 'Bill added'); onClose();
    } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Sheet title={c ? 'Edit bill' : 'Upcoming bill'} onClose={onClose}>
      <div className="stack">
        <label className="field">What is it?<input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Mess bill, semester fee, phone package…" maxLength={80} /></label>
        <label className="field">Amount (PKR)<input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="0" /></label>
        <label className="field">Due date<input className="input" type="date" value={due} onChange={(e) => setDue(e.target.value)} /></label>
        <label className="field">Paid from
          <select className="input" value={pot} onChange={(e) => setPot(e.target.value)}>
            <option value="">No pot</option>
            {choices.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || !name.trim()} onClick={save}>{c ? 'Save' : 'Add bill'}</button>
        {c && <button className="btn danger block" disabled={busy} onClick={async () => { await api.deleteCommitment(c.id); refresh(); toast('Bill deleted'); onClose(); }}><Trash2 size={16} /> Delete</button>}
      </div>
    </Sheet>
  );
}

export default function Plan() {
  const toast = useToast();
  const limits = useLoad(api.limits);
  const bills = useLoad(() => api.commitments());
  const pots = useLoad(api.pots);
  const loans = useLoad(api.loans);
  const [sheet, setSheet] = useState<null | { limit: Pot | null } | { bill?: Commitment }>(null);
  const overall = (limits.data ?? []).filter((l) => l.pot_id === null);
  const perPot = (limits.data ?? []).filter((l) => l.pot_id !== null);
  const userPots = (pots.data ?? []).filter((p) => p.kind === 'user' && !p.archived);
  const totalDue = (bills.data ?? []).reduce((s, c) => s + toPaisa(c.amount), 0) / 100;

  return (
    <div className="page" style={{ maxWidth: 900 }}>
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
            <div className="list">
              {bills.data.map((c) => {
                const p = pots.data!.find((x) => x.id === c.pot_id);
                const overdue = c.due_date < todayISO();
                return (
                  <div key={c.id} className="item">
                    <button className="grow" style={{ background: 'none', border: 0, padding: 0, textAlign: 'left', cursor: 'pointer' }} onClick={() => setSheet({ bill: c })}>
                      <b>{c.name}</b>
                      <div className="sub row" style={{ gap: 6 }}>
                        {p && <span className="swatch" style={{ background: potColor(p, pots.data) }} />}
                        <span style={overdue ? { color: 'var(--danger)', fontWeight: 600 } : undefined}>{dueLabel(c.due_date)}</span>{p ? ` · ${p.name}` : ''}
                      </div>
                    </button>
                    <span className="amt">{pkr(c.amount)}</span>
                    <button className="btn sm" aria-label={`Mark ${c.name} paid`} onClick={async () => { await api.updateCommitment(c.id, { done: true }); refresh(); toast(`${c.name} marked paid`); }}><Check size={15} /> Paid</button>
                  </div>
                );
              })}
              {bills.data.length === 0 && <p className="small muted" style={{ padding: '0 16px 16px', margin: 0 }}>Add bills you know are coming, like the mess bill. “Can I afford it?” then counts them in.</p>}
            </div>
          </section>

          <section className="card pad stack">
            <div className="row">
              <span className="tile-icon"><Gauge size={18} /></span>
              <span className="grow"><b>Spending limits</b><div className="small muted">Warn at 80%, never block</div></span>
              <button className="btn sm" onClick={() => setSheet({ limit: null })}>Overall</button>
            </div>
            {overall.map((l) => <LimitBar key={l.id} l={l} label={l.period === 'day' ? 'All spending today' : 'All spending this month'} />)}
            {overall.length === 0 && <p className="small muted" style={{ margin: 0 }}>No overall limit yet.</p>}
            <div className="list" style={{ borderTop: '1px solid var(--line)', marginTop: 4 }}>
              {userPots.map((p) => {
                const ls = perPot.filter((l) => l.pot_id === p.id);
                return (
                  <button key={p.id} className="item" style={{ padding: '12px 0', display: 'block' }} onClick={() => setSheet({ limit: p })}>
                    <div className="row" style={{ marginBottom: ls.length ? 8 : 0 }}><span className="swatch" style={{ background: potColor(p, pots.data) }} /><b className="grow">{p.name}</b>{!ls.length && <span className="small muted">Set limit</span>}</div>
                    <div className="stack" style={{ gap: 8 }}>{ls.map((l) => <LimitBar key={l.id} l={l} />)}</div>
                  </button>
                );
              })}
            </div>
          </section>
          {(loans.data?.length ?? 0) > 0 && (
            <section className="card stack" style={{ gap: 0 }}>
              <div className="row" style={{ padding: '16px 16px 8px' }}>
                <span className="tile-icon"><HandCoins size={18} /></span>
                <span className="grow"><b>Money people owe you</b><div className="small muted">From payments you sorted as Loan given or Loan repaid</div></span>
              </div>
              <div className="list">
                {loans.data!.map((l) => {
                  const o = toPaisa(l.outstanding);
                  return (
                    <div key={l.name + l.counterparty_id} className="item">
                      <Avatar name={l.name} />
                      <span className="grow"><b>{l.name}</b><div className="sub">Lent {pkr(l.lent)} · repaid {pkr(l.repaid)}</div></span>
                      {o > 0 ? <span className="amt">{pkr(l.outstanding)}</span> : <span className="pill ok">Settled</span>}
                    </div>
                  );
                })}
              </div>
              <p className="tiny muted" style={{ padding: '8px 16px 14px', margin: 0 }}>Tally never marks a loan repaid on its own. Sort the incoming payment as Loan repaid in Review.</p>
            </section>
          )}
        </div>
      )}
      {sheet && 'limit' in sheet && limits.data && <LimitSheet pot={sheet.limit} limits={limits.data} onClose={() => setSheet(null)} />}
      {sheet && !('limit' in sheet) && pots.data && <CommitmentSheet pots={pots.data} c={sheet.bill} onClose={() => setSheet(null)} />}
    </div>
  );
}
