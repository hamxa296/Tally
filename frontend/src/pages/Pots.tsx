import { useMemo, useState } from 'react';
import { ArrowLeftRight, Layers, Lock, MoreHorizontal, Plus } from 'lucide-react';
import { api } from '../api/client';
import type { Pot, Transaction } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { monthKey, thisMonth } from '../lib/dates';
import { pkr, toPaisa } from '../lib/money';
import { potColor, potSubtitle } from '../lib/pots';
import { ErrorNote, PageHead, Sheet, Skeleton, Switch, useToast } from '../components/ui';
import { MoveMoneySheet, NewPotSheet } from '../components/forms';
import { LimitBar, LimitSheet } from './Plan';


export function spentThisMonth(txns: Transaction[] | undefined) {
  const now = thisMonth();
  const m = new Map<number, { out: number; inn: number; n: number }>();
  for (const t of txns ?? []) {
    if (t.pot_id == null || monthKey(t.occurred_at) !== now) continue;
    const e = m.get(t.pot_id) ?? { out: 0, inn: 0, n: 0 };
    if (t.direction === 'debit') e.out += toPaisa(t.amount); else e.inn += toPaisa(t.amount);
    e.n += 1;
    m.set(t.pot_id, e);
  }
  return m;
}
const fromPaisa = (p: number) => (p / 100).toFixed(2);

function EditPot({ pot, onClose }: { pot: Pot; onClose: () => void }) {
  const toast = useToast();
  const [name, setName] = useState(pot.name);
  const [prot, setProt] = useState(pot.protected);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const sys = pot.kind !== 'user';
  const [limits, setLimits] = useState(false);
  const { data: limitData } = useLoad(api.limits);
  const save = async (patch: Parameters<typeof api.updatePot>[1], msg: string) => {
    setBusy(true);
    try { await api.updatePot(pot.id, patch); refresh(); toast(msg); onClose(); } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Sheet title={sys ? pot.name : 'Edit pot'} onClose={onClose}>
      {sys ? <p className="muted">{pot.kind === 'pending'
        ? 'Pending holds transactions you haven’t sorted yet. It empties as you review them.'
        : 'Unallocated is money that hasn’t been given a job yet. Move it into pots any time.'}</p> : (
        <div className="stack">
          <label className="field">Name<input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} /></label>
          <div className="row"><span className="grow">Protected<div className="small muted">Ask before money leaves this pot</div></span><Switch checked={prot} onChange={setProt} label="Protected" /></div>
          <ErrorNote error={error} />
          <button className="btn primary block" disabled={busy || !name.trim()} onClick={() => save({ name: name.trim(), protected: prot }, 'Pot updated')}>Save</button>
          <button className="btn block" onClick={() => setLimits(true)}>Spending limits</button>
          {limits && limitData && <LimitSheet pot={pot} limits={limitData} onClose={() => { setLimits(false); onClose(); }} />}
          <button className="btn block" disabled={busy || toPaisa(pot.balance) !== 0} onClick={() => save({ archived: true }, `${pot.name} archived`)}>
            Archive pot
          </button>
          {toPaisa(pot.balance) !== 0 && <p className="tiny muted" style={{ margin: 0 }}>Move its money out before archiving.</p>}
        </div>
      )}
    </Sheet>
  );
}

export default function Pots() {
  const pots = useLoad(api.pots);
  const s = useLoad(api.summary);
  const txns = useLoad(() => api.transactions('assigned', 500));
  const limits = useLoad(api.limits);
  const [sheet, setSheet] = useState<null | 'new' | { move: number } | { edit: Pot }>(null);
  const spent = useMemo(() => spentThisMonth(txns.data), [txns.data]);
  const pendingTx = useLoad(() => api.transactions('pending', 500));
  const visible = (pots.data ?? []).filter((p) => !p.archived && (p.kind !== 'pending' || (pendingTx.data?.length ?? 0) > 0));
  const user = visible.filter((p) => p.kind === 'user');
  const unalloc = visible.find((p) => p.kind === 'unallocated');
  const inPots = user.reduce((a, p) => a + toPaisa(p.balance), 0);

  return (
    <div className="page">
      <PageHead eyebrow={s.data ? `${pkr(s.data.combined_balance)} across ${user.length} pot${user.length === 1 ? '' : 's'}` : ' '} title="Pots"
        actions={<>
          <button className="btn" onClick={() => setSheet('new')}><Plus size={17} /> New pot</button>
          <button className="btn primary" onClick={() => setSheet({ move: unalloc?.id ?? 0 })}><ArrowLeftRight size={17} /> Move money</button>
        </>} />
      <ErrorNote error={pots.error} />
      {!pots.data || !s.data ? <Skeleton h={120} n={2} /> : (
        <>
          <div className="grid cols-3">
            <div className="card pad row"><span className="tile-icon"><Layers size={18} /></span><span><span className="small muted">In your pots</span><div className="amt" style={{ fontSize: 20 }}>{pkr(fromPaisa(inPots))}</div></span></div>
            <div className="card pad row"><span className="tile-icon"><Plus size={18} /></span><span><span className="small muted">Ready to assign</span><div className="amt" style={{ fontSize: 20 }}>{pkr(unalloc?.balance ?? '0')}</div></span></div>
            <div className="card pad row"><span className="tile-icon" style={{ background: 'var(--asoft)', color: 'var(--accent)' }}><Lock size={18} /></span><span><span className="small muted">Protected</span><div className="amt" style={{ fontSize: 20 }}>{pkr(s.data.reserved)}</div></span></div>
          </div>

          <h2>Your pots</h2>
          <div className="grid cols-3">
            {visible.map((p) => {
              const e = spent.get(p.id);
              const bal = toPaisa(p.balance);
              const used = e && e.out + Math.max(bal, 0) > 0 ? Math.min(100, Math.round((e.out / (e.out + Math.max(bal, 0))) * 100)) : 0;
              return (
                <article key={p.id} className="card pot-card">
                  <div className="head">
                    <span className="pot-dot" style={{ background: potColor(p, pots.data) }} />
                    <div className="grow"><b>{p.name}</b> {p.protected && <Lock size={13} style={{ color: 'var(--accent)' }} />}<div className="small muted">{potSubtitle(p)}</div></div>
                    <button className="icon-btn" style={{ border: 0 }} aria-label={`${p.name} options`} onClick={() => setSheet({ edit: p })}><MoreHorizontal size={18} /></button>
                  </div>
                  {p.kind === 'pending'
                    ? <div className="big">{pendingTx.data?.length ?? 0} <span className="small muted" style={{ fontWeight: 400 }}>to review</span></div>
                    : <div className="big" style={bal < 0 ? { color: 'var(--danger)' } : undefined}>{pkr(p.balance)}</div>}
                  {(() => {
                    const lim = limits.data?.find((l) => l.pot_id === p.id && l.period === 'month');
                    return lim ? <LimitBar l={lim} /> : <div className="bar"><div style={{ width: `${p.kind === 'user' ? 100 - used : 100}%`, background: potColor(p, pots.data) }} /></div>;
                  })()}
                  <div className="small muted">
                    {p.kind === 'pending' ? 'Clears when you review them'
                      : e?.out ? `Spent ${pkr(fromPaisa(e.out))} this month`
                        : e?.inn ? `Added ${pkr(fromPaisa(e.inn))} this month` : 'Nothing spent this month'}
                  </div>
                  {p.kind !== 'pending' && (
                    <button className="btn sm soft" onClick={() => setSheet({ move: p.id })}><ArrowLeftRight size={15} /> Move money</button>
                  )}
                </article>
              );
            })}
            <button className="pot-new" onClick={() => setSheet('new')}>
              <span className="icon-btn"><Plus size={18} /></span><b>New pot</b><span className="small muted">Books, Eid, trip home…</span>
            </button>
          </div>
        </>
      )}
      {sheet === 'new' && <NewPotSheet onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === 'object' && 'move' in sheet && pots.data && (
        <MoveMoneySheet pots={pots.data} from={sheet.move === unalloc?.id || !sheet.move ? unalloc?.id : sheet.move}
          to={sheet.move === unalloc?.id || !sheet.move ? user[0]?.id : unalloc?.id} onClose={() => setSheet(null)} />
      )}
      {sheet && typeof sheet === 'object' && 'edit' in sheet && <EditPot pot={sheet.edit} onClose={() => setSheet(null)} />}
    </div>
  );
}
