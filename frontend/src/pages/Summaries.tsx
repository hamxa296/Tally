import { useMemo, useState } from 'react';
import { api } from '../api/client';
import { useLoad } from '../lib/data';
import { monthKey, monthName, thisMonth, toDate } from '../lib/dates';
import { pkr, toPaisa } from '../lib/money';
import { potColor } from '../lib/pots';
import { Avatar, ErrorNote, PageHead, Skeleton } from '../components/ui';

const fp = (p: number) => (p / 100).toFixed(2);

/** Spending only counts real purchases: own transfers and reversals cancel out (BR-01). */
export default function Summaries() {
  const txns = useLoad(() => api.transactions(undefined, 500));
  const pots = useLoad(api.pots);
  const sum = useLoad(api.summary);
  const [month, setMonth] = useState(thisMonth());
  const [period, setPeriod] = useState<'day' | 'week' | 'month'>('month');
  const dayKey = (iso: string) => toDate(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' });
  const today = dayKey(new Date().toISOString());
  const weekStart = (() => {  // Monday of this week, Pakistan time
    const d = new Date(`${today}T12:00:00Z`);
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    return d.toISOString().slice(0, 10);
  })();
  const inPeriod = (iso: string) => period === 'day' ? dayKey(iso) === today : period === 'week' ? dayKey(iso) >= weekStart && dayKey(iso) <= today : monthKey(iso) === month;
  const label = period === 'day' ? 'Today' : period === 'week' ? 'This week' : monthName(month);

  const months = useMemo(() => {
    const s = new Set((txns.data ?? []).map((t) => monthKey(t.occurred_at)));
    s.add(thisMonth());
    return [...s].sort().reverse();
  }, [txns.data]);

  const stats = useMemo(() => {
    const rows = (txns.data ?? []).filter((t) => inPeriod(t.occurred_at) && t.intent !== 'own_transfer' && t.intent !== 'reversal');
    const byPot = new Map<number | 'pending', number>();
    const byWho = new Map<string, number>();
    let out = 0, inn = 0, fees = 0;
    for (const t of rows) {
      const p = toPaisa(t.amount);
      fees += toPaisa(t.fee || '0');
      if (t.direction === 'credit') { inn += p; continue; }
      out += p;
      const k = t.status === 'pending' ? 'pending' : t.pot_id ?? 'pending';
      byPot.set(k, (byPot.get(k) ?? 0) + p);
      const who = t.counterparty || 'Unknown';
      byWho.set(who, (byWho.get(who) ?? 0) + p);
    }
    return {
      out, inn, fees, count: rows.length,
      pots: [...byPot.entries()].sort((a, b) => b[1] - a[1]),
      who: [...byWho.entries()].sort((a, b) => b[1] - a[1]).slice(0, 5),
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [txns.data, month, period]);
  const max = Math.max(1, ...stats.pots.map(([, v]) => v));

  return (
    <div className="page" style={{ maxWidth: 900 }}>
      <PageHead back="/more" eyebrow={label} title="Summaries" actions={<>
        <div className="chips">
          {(['day', 'week', 'month'] as const).map((p) => (
            <button key={p} className={`chip${period === p ? ' on' : ''}`} onClick={() => setPeriod(p)}>{p === 'day' ? 'Today' : p === 'week' ? 'Week' : 'Month'}</button>))}
        </div>
        {period === 'month' && (
          <select className="input" style={{ height: 40, width: 'auto' }} value={month} onChange={(e) => setMonth(e.target.value)} aria-label="Month">
            {months.map((m) => <option key={m} value={m}>{monthName(m)}</option>)}
          </select>
        )}</>} />
      <ErrorNote error={txns.error} />
      {!txns.data || !pots.data ? <Skeleton h={120} n={2} /> : (
        <div className="stack">
          <div className="grid cols-3 fill">
            <div className="card pad"><span className="small muted">Spent</span><div className="big">{pkr(fp(stats.out))}</div></div>
            <div className="card pad"><span className="small muted">Came in</span><div className="big" style={{ color: 'var(--primary)' }}>{pkr(fp(stats.inn))}</div></div>
            <div className="card pad"><span className="small muted">Bank fees</span><div className="big">{pkr(fp(stats.fees))}</div></div>
          </div>
          <p className="tiny muted" style={{ margin: 0 }}>Transfers between your own accounts and reversed payments are left out.</p>
          {sum.data && (
            <div className="grid cols-2" style={{ gridTemplateColumns: '1fr 1fr' }}>
              <div className="soft"><span className="small">Free to spend now</span><div className="amt" style={{ fontSize: 18 }}>{pkr(sum.data.available)}</div></div>
              <div className="warn"><span className="small">Reserved in protected pots</span><div className="amt" style={{ fontSize: 18 }}>{pkr(sum.data.reserved)}</div></div>
            </div>
          )}

          <div className="grid cols-2">
            <section className="card pad stack">
              <b>Spending by pot</b>
              {stats.pots.length === 0 && <p className="muted small" style={{ margin: 0 }}>No spending in this period.</p>}
              {stats.pots.map(([k, v]) => {
                const p = k === 'pending' ? undefined : pots.data!.find((x) => x.id === k);
                const color = k === 'pending' ? '#9AA19C' : potColor(p, pots.data);
                return (
                  <div key={String(k)} className="stack" style={{ gap: 5 }}>
                    <div className="row small"><span className="swatch" style={{ background: color }} /><span className="grow">{k === 'pending' ? 'Not sorted yet' : p?.name ?? 'Archived pot'}</span><b>{pkr(fp(v))}</b></div>
                    <div className="bar" style={{ height: 8 }}><div style={{ width: `${(v / max) * 100}%`, background: color }} /></div>
                  </div>
                );
              })}
            </section>
            <section className="card stack" style={{ gap: 0 }}>
              <b style={{ padding: '16px 16px 6px' }}>Where it went</b>
              <div className="list">
                {stats.who.map(([who, v]) => (
                  <div key={who} className="item"><Avatar name={who} size={32} /><span className="grow ellipsis">{who}</span><span className="amt">{pkr(fp(v))}</span></div>
                ))}
                {stats.who.length === 0 && <p className="muted small" style={{ padding: '0 16px 16px', margin: 0 }}>Nothing yet.</p>}
              </div>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
