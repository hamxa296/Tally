import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ChevronLeft, ChevronRight, Download, Inbox } from 'lucide-react';
import { api } from '../api/client';
import type { Period, Report } from '../api/types';
import { useLoad } from '../lib/data';
import { useFeatures } from '../lib/features';
import { pkr, toPaisa } from '../lib/money';
import { useSession } from '../lib/session';
import { ExportSheet } from '../components/Export';
import { Avatar, ErrorNote, InfoTip, PageHead, Skeleton, useToast } from '../components/ui';

const PERIODS: [Period, string][] = [['day', 'Day'], ['week', 'Week'], ['month', 'Month']];
const pk = (s: string) => toPaisa(s);
const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' });

/** Move a YYYY-MM-DD date one period back or forward. */
function shift(date: string, period: Period, by: number): string {
  const d = new Date(`${date}T12:00:00Z`);
  if (period === 'day') d.setUTCDate(d.getUTCDate() + by);
  else if (period === 'week') d.setUTCDate(d.getUTCDate() + 7 * by);
  else { d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + by); }
  return d.toISOString().slice(0, 10);
}

function Change({ now, before, label }: { now: number; before: number; label: string }) {
  if (!before || !now) return null;
  const c = Math.round(((now - before) / before) * 100);
  if (Math.abs(c) < 1) return <span className="tiny muted">Same as {label}</span>;
  return <span className={`tiny change ${c > 0 ? 'up' : 'down'}`}>{c > 0 ? '▲' : '▼'} {Math.abs(c)}% vs {label}</span>;
}

/** Daily spending as bars (a week or a month). */
function Days({ r }: { r: Report }) {
  if (r.days.length < 2) return null;
  const max = Math.max(1, ...r.days.map((d) => pk(d.spent)));
  const wk = r.period === 'week';
  // A week still under way only has days up to today: keep all seven slots so the bars don't stretch.
  const days: { date: string; spent: string; later?: boolean }[] = [...r.days];
  while (wk && days.length < 7) {
    const last = new Date(`${days[days.length - 1].date}T12:00:00Z`);
    last.setUTCDate(last.getUTCDate() + 1);
    days.push({ date: last.toISOString().slice(0, 10), spent: '0', later: true });
  }
  return (
    <section className="card pad" aria-label="Spending by day">
      <b>Day by day</b>
      <div className={`day-bars${wk ? ' week' : ''}`}>
        {days.map((d) => {
          const v = pk(d.spent);
          const day = new Date(`${d.date}T12:00:00Z`);
          return (
            <div key={d.date} className={`day-bar${d.later ? ' later' : ''}`} title={d.later ? undefined : `${d.date}: ${pkr(d.spent)}`}>
              <span style={{ height: `${Math.max(v ? 4 : 0, (v / max) * 100)}%` }} className={d.date === today() ? 'now' : undefined} />
              <small>{wk ? day.toLocaleDateString('en-GB', { weekday: 'narrow', timeZone: 'UTC' }) : (day.getUTCDate() % 5 === 1 ? day.getUTCDate() : '')}</small>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** Which reviews arrive as notifications (REQ-REP-05). */
function DigestSettings() {
  const { user, setUser } = useSession();
  const toast = useToast();
  const [error, setError] = useState<unknown>();
  if (!user) return null;
  const on = new Set(user.digests ?? []);
  const toggle = async (p: Period) => {
    const next = new Set(on);
    if (next.has(p)) next.delete(p); else next.add(p);
    try { setUser(await api.updateMe({ digests: [...next] as Period[] })); toast('Saved'); } catch (e) { setError(e); }
  };
  return (
    <section className="card pad stack" aria-label="Spending reviews">
      <div><b>Send me a review</b><InfoTip>A short notification at 9 pm: what you spent, on what, and what’s left.</InfoTip></div>
      <div className="chips">
        {([['day', 'Every evening'], ['week', 'Sunday evening'], ['month', 'End of the month']] as const).map(([p, l]) => (
          <button key={p} className={`chip${on.has(p) ? ' on' : ''}`} aria-pressed={on.has(p)} onClick={() => void toggle(p)}>{l}</button>
        ))}
      </div>
      <ErrorNote error={error} />
    </section>
  );
}

/** Spending review (SRS 4.20): where the money went in a day, week or month, and what's left. */
export default function Summaries() {
  const { has } = useFeatures();
  const withPots = has('pots');
  const [params, setParams] = useSearchParams();
  const period = (['day', 'week', 'month'].includes(params.get('period') ?? '') ? params.get('period') : 'week') as Period;
  const date = params.get('date') ?? today();
  const r = useLoad(() => api.report(period, date), [period, date], `report:${period}:${date}`);
  const go = (p: Period, d: string) => setParams({ period: p, date: d }, { replace: true });
  const data = r.data;
  const atEnd = !!data && data.end > today();   // the period holding today: no "next"
  const spent = data ? pk(data.spent) : 0;
  const prevLabel = data?.previous.title.toLowerCase() ?? '';
  const month = date.slice(0, 7);
  const [exporting, setExporting] = useState(false);
  const lastDay = (end: string) => { const d = new Date(`${end}T12:00:00Z`); d.setUTCDate(d.getUTCDate() - 1); return d.toISOString().slice(0, 10); };

  return (
    <div className="page">
      <PageHead back="/more" eyebrow="Where your money went" title="Spending"
        actions={<button className="icon-btn" aria-label="Export" title="Export as CSV" onClick={() => setExporting(true)} disabled={!data}><Download size={18} /></button>} />
      {exporting && data && (
        <ExportSheet view={[data.start, lastDay(data.end) > today() ? today() : lastDay(data.end)]} viewName={data.title} onClose={() => setExporting(false)} />
      )}
      <div className="seg" role="tablist" aria-label="Period">
        {PERIODS.map(([p, l]) => (
          <button key={p} role="tab" aria-selected={period === p} className={period === p ? 'on' : ''} onClick={() => go(p, today())}>{l}</button>
        ))}
      </div>
      <div className="period-nav">
        <button className="icon-btn" aria-label="Earlier" onClick={() => go(period, shift(data?.start ?? date, period, -1))}><ChevronLeft size={18} /></button>
        <b>{data?.title ?? '…'}</b>
        <button className="icon-btn" aria-label="Later" disabled={atEnd} onClick={() => go(period, shift(data?.start ?? date, period, 1))}><ChevronRight size={18} /></button>
      </div>
      <ErrorNote error={r.error} />
      {!data ? <Skeleton h={120} n={3} /> : (
        <div className="stack">
          <section className="card pad stack" style={{ gap: 6 }} aria-label="Totals">
            <span className="small muted">Spent</span>
            <div className="big" style={{ fontSize: 34 }}>{pkr(data.spent)}</div>
            <Change now={spent} before={pk(data.previous.spent)} label={prevLabel} />
            <div className="totals-row">
              <span><small className="muted">Came in</small><b className="amt in">{pkr(data.money_in)}</b></span>
              <span><small className="muted">{pk(data.net) >= 0 ? 'Saved' : 'More out than in'}</small><b className="amt">{pkr(String(Math.abs(Number(data.net))))}</b></span>
              {data.free_now && <span><small className="muted">{withPots ? 'Free to spend now' : 'Your money now'}</small><b className="amt">{pkr(data.free_now)}</b></span>}
            </div>
          </section>

          {pk(data.unsorted) > 0 && (
            <Link to="/review" className="card item" style={{ borderColor: 'var(--accent)' }}>
              <span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><Inbox size={18} /></span>
              <span className="grow small"><b>{pkr(data.unsorted)} not sorted yet</b></span>
              <ChevronRight size={18} className="muted" />
            </Link>
          )}

          <div className="grid cols-2">
            <section className="card pad stack" aria-label="By label">
              <b>What it was for</b>
              {data.by_label.length === 0 ? <p className="muted small" style={{ margin: 0 }}>Nothing spent yet.</p> : (
                <>
                  <div className="stackbar" aria-hidden>
                    {data.by_label.map((x) => <span key={x.label_id ?? 'none'} style={{ flex: pk(x.amount), background: x.color }} />)}
                  </div>
                  <ul className="label-rows">
                    {data.by_label.map((x) => {
                      const share = Math.round((pk(x.amount) / Math.max(spent, 1)) * 100);
                      const inner = (
                        <>
                          <span className="swatch" style={{ background: x.color }} />
                          <span className="grow"><span>{x.name}</span> <span className="tiny muted">{x.count} · {share}%</span>
                            <div><Change now={pk(x.amount)} before={pk(x.previous)} label={prevLabel} /></div></span>
                          <b className="amt">{pkr(x.amount)}</b>
                        </>
                      );
                      return (
                        <li key={x.label_id ?? 'none'}>
                          {data.period === 'month'
                            ? <Link to={`/transactions?label=${x.label_id ?? 'none'}&month=${month}`}>{inner}</Link>
                            : <div>{inner}</div>}
                        </li>
                      );
                    })}
                  </ul>
                </>
              )}
            </section>
            <div className="stack">
              <Days r={data} />
              {withPots && <section className="card pad stack" aria-label="By pot">
                <b>Which pots paid</b>
                {data.by_pot.length === 0 && <p className="muted small" style={{ margin: 0 }}>Nothing yet.</p>}
                {data.by_pot.map((x) => (
                  <div key={x.pot_id ?? 'none'} className="row small"><span className="grow">{x.name}</span><b>{pkr(x.amount)}</b></div>
                ))}
              </section>}
            </div>
          </div>

          <div className="grid cols-2">
            <section className="card stack" style={{ gap: 0 }} aria-label="Where it went">
              <b style={{ padding: '16px 16px 6px' }}>Where it went</b>
              <div className="list">
                {data.top_payees.map((x) => (
                  <div key={x.name} className="item"><Avatar name={x.name} size={32} /><span className="grow" style={{ minWidth: 0 }}><span className="ellipsis" style={{ display: 'block' }}>{x.name}</span><span className="tiny muted">{x.count === 1 ? 'once' : `${x.count} times`}</span></span><span className="amt">{pkr(x.amount)}</span></div>
                ))}
                {data.top_payees.length === 0 && <p className="muted small" style={{ padding: '0 16px 16px', margin: 0 }}>Nothing yet.</p>}
              </div>
            </section>
            <section className="card pad stack" style={{ gap: 8 }} aria-label="Also">
              <div><b>Also</b><InfoTip>Transfers between your own accounts and reversed payments aren’t spending, so they’re left out.{has('loans') && ' Loans are shown here, not in Spent.'}</InfoTip></div>
              {data.biggest && <div className="row small"><span className="grow ellipsis">Biggest: {data.biggest.payee || 'cash'}</span><b>{pkr(data.biggest.amount)}</b></div>}
              {has('loans') && data.loans.lent && <div className="row small"><span className="grow">Lent to people</span><b>{pkr(data.loans.lent)}</b></div>}
              {has('loans') && data.loans.paid_back_to_you && <div className="row small"><span className="grow">Paid back to you</span><b>{pkr(data.loans.paid_back_to_you)}</b></div>}
              {has('loans') && data.loans.borrowed && <div className="row small"><span className="grow">Borrowed</span><b>{pkr(data.loans.borrowed)}</b></div>}
              {has('loans') && data.loans.you_paid_back && <div className="row small"><span className="grow">You paid back</span><b>{pkr(data.loans.you_paid_back)}</b></div>}
              {pk(data.fees) > 0 && <div className="row small"><span className="grow">Bank fees</span><b>{pkr(data.fees)}</b></div>}
            </section>
          </div>

          <DigestSettings />
        </div>
      )}
    </div>
  );
}
