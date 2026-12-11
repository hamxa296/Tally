import { useMemo, useState } from 'react';
import { ArrowLeftRight, Lock, Plus } from 'lucide-react';
import { api } from '../api/client';
import type { Account, Pot } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { pkr, toPaisa } from '../lib/money';
import { MovesBanner } from '../components/Moves';
import { potColor, potLabel } from '../lib/pots';
import { ErrorNote, PageHead, Sheet, Skeleton, Switch, useToast } from '../components/ui';
import { HomeAccountField, MoveMoneySheet, NewPotSheet } from '../components/forms';
import { LimitBar, LimitSheet } from './Plan';


const fromPaisa = (p: number) => (p / 100).toFixed(2);

function EditPot({ pot, onClose }: { pot: Pot; onClose: () => void }) {
  const toast = useToast();
  const [name, setName] = useState(pot.name);
  const [prot, setProt] = useState(pot.protected);
  const [home, setHome] = useState<number | null>(pot.account_id);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const sys = pot.kind !== 'user';
  const [limits, setLimits] = useState(false);
  const { data: limitData } = useLoad(api.limits, [], 'limits');
  const save = async (patch: Parameters<typeof api.updatePot>[1], msg: string) => {
    setBusy(true);
    try { await api.updatePot(pot.id, patch); refresh('data'); toast(msg); onClose(); } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Sheet title={sys ? pot.name : 'Edit pot'} onClose={onClose}>
      {sys ? <p className="muted">{pot.kind === 'pending'
        ? 'Pending holds transactions you haven’t sorted yet. It empties as you review them.'
        : 'Money not in a pot yet hasn’t been given a job. Move it into pots any time.'}</p> : (
        <div className="stack">
          <label className="field">Name<input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} /></label>
          <HomeAccountField value={home} onChange={setHome} />
          <div className="row"><span className="grow">Protected<div className="small muted">Ask before money leaves this pot</div></span><Switch checked={prot} onChange={setProt} label="Protected" /></div>
          <ErrorNote error={error} />
          <button className="btn primary block" disabled={busy || !name.trim()} onClick={() => save({ name: name.trim(), protected: prot, account_id: home }, 'Pot updated')}>Save</button>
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

interface PotGroup { key: string; title: string; account: Account | null; pots: Pot[]; unclaimed: number }

/** Pots grouped by the account they are kept in (REQ-LED-12), then pots with no home, then system pots. */
export function groupPots(pots: Pot[], accounts: Account[]): PotGroup[] {
  const out: PotGroup[] = [];
  for (const a of accounts.filter((x) => !x.archived)) {
    const mine = pots.filter((p) => p.kind === 'user' && p.account_id === a.id);
    if (!mine.length) continue;
    const inPots = mine.reduce((t, p) => t + toPaisa(p.balance), 0);
    out.push({ key: `a${a.id}`, title: a.name, account: a, pots: mine, unclaimed: toPaisa(a.balance) - inPots });
  }
  const homeless = pots.filter((p) => p.kind === 'user' && (p.account_id == null || !out.some((g) => g.account?.id === p.account_id)));
  if (homeless.length || !out.length) out.push({ key: 'none', title: out.length ? 'Pots with no account yet' : 'Your pots', account: null, pots: homeless, unclaimed: 0 });
  const sys = pots.filter((p) => p.kind !== 'user');
  if (sys.length) out.push({ key: 'system', title: 'Not in a pot yet', account: null, pots: sys, unclaimed: 0 });
  return out;
}

export default function Pots() {
  const pots = useLoad(api.pots, [], 'pots');
  const s = useLoad(api.summary, [], 'summary');
  const limits = useLoad(api.limits, [], 'limits');
  const [sheet, setSheet] = useState<null | 'new' | { new: number | null } | { move: number } | { edit: Pot }
    | { fix: { from: number; amount: string; account: string } }>(null);
  const toast = useToast();
  const pendingTx = useLoad(() => api.transactions('pending', 1), [], 'txns:pending:1');   // only whether there is any
  const visible = (pots.data ?? []).filter((p) => !p.archived && (p.kind !== 'pending' || (pendingTx.data?.length ?? 0) > 0));
  const user = visible.filter((p) => p.kind === 'user');
  const unalloc = visible.find((p) => p.kind === 'unallocated');
  const inPots = user.reduce((a, p) => a + toPaisa(p.balance), 0);
  const accounts = useLoad(api.accounts, [], 'accounts');
  const groups = useMemo(() => groupPots(visible, accounts.data ?? []), [visible, accounts.data]);

  /** "Short" means pots kept in this account claim more than it holds. First undo any pot moves
   *  left behind by a transfer that was undone; if it's still short, take the extra out of a pot here
   *  and leave it not in a pot (no bank move needed), so the user can carry on from today. */
  const fixShort = async (g: PotGroup) => {
    try {
      const { reversed } = await api.repairPots();
      if (reversed > 0) {
        toast(`Undid ${reversed} pot move${reversed === 1 ? '' : 's'} left over from an undone transfer`);
        refresh('data');
        return;
      }
    } catch { /* fall through to the manual fix */ }
    const biggest = [...g.pots].sort((a, b) => toPaisa(b.balance) - toPaisa(a.balance))[0];
    if (!biggest) return;
    setSheet({ fix: { from: biggest.id, amount: fromPaisa(-g.unclaimed), account: g.title } });
  };

  const card = (p: Pot) => {
    const out = toPaisa(p.spent_month ?? '0');   // totalled by the server
    const bal = toPaisa(p.balance);
    const owed = toPaisa(p.owed ?? '0');
    const used = out + Math.max(bal, 0) > 0 ? Math.min(100, Math.round((out / (out + Math.max(bal, 0))) * 100)) : 0;
    return (
      <button key={p.id} type="button" className="item pot-row" aria-label={`${p.name} options`} onClick={() => setSheet({ edit: p })}>
        <span className="pot-dot" style={{ background: potColor(p, pots.data), width: 28, height: 28 }} />
        <span className="grow" style={{ minWidth: 0 }}>
          <b>{potLabel(p)}</b> {p.protected && <Lock size={12} style={{ color: 'var(--accent)' }} />}
          {(owed > 0 || out > 0) ? (
            <div className="tiny muted">{owed > 0 ? `${pkr(p.owed)} owed` : `${pkr(p.spent_month ?? '0')} spent this month`}</div>
          ) : null}
          {(() => {
            const lim = limits.data?.find((l) => l.pot_id === p.id && l.period === 'month');
            if (lim) return <LimitBar l={lim} />;
            return p.kind === 'user' && out > 0
              ? <div className="bar" style={{ marginTop: 4 }} role="img" aria-label={`${100 - used}% left`}><div style={{ width: `${100 - used}%`, background: potColor(p, pots.data) }} /></div>
              : null;
          })()}
        </span>
        <span className="amt" style={bal < 0 ? { color: 'var(--danger)' } : undefined}>{pkr(p.balance)}</span>
      </button>
    );
  };

  return (
    <div className="page">
      <PageHead eyebrow={s.data ? `${pkr(s.data.combined_balance)} across ${user.length} pot${user.length === 1 ? '' : 's'}` : ' '} title="Pots"
        actions={<>
          <button className="btn" onClick={() => setSheet('new')}><Plus size={17} /> New pot</button>
          <button className="btn primary" onClick={() => setSheet({ move: unalloc?.id ?? 0 })}><ArrowLeftRight size={17} /> Move money</button>
        </>} />
      <ErrorNote error={pots.error} />
      <MovesBanner />
      {!pots.data || !s.data ? <Skeleton h={120} n={2} /> : (
        <>
          <div className="card pad pot-sum">
            <span><span className="tiny muted">In pots</span><b>{pkr(fromPaisa(inPots))}</b></span>
            <span><span className="tiny muted">Not in a pot</span><b>{pkr(unalloc?.balance ?? '0')}</b></span>
            {toPaisa(s.data.reserved) > 0 && <span><span className="tiny muted">Protected</span><b>{pkr(s.data.reserved)}</b></span>}
          </div>

          {groups.filter((g) => g.key !== 'system').map((g) => (
            <section key={g.key}>
              <div className="row" style={{ margin: '14px 0 6px', alignItems: 'baseline' }}>
                <h2 className="grow" style={{ margin: 0 }}>{g.title}</h2>
                {g.account && <span className="small muted">{pkr(g.account.balance)}</span>}
              </div>
              {g.key === 'none' && g.pots.length > 0 && (accounts.data ?? []).filter((a) => !a.archived).length > 1 && (
                <p className="tiny muted" style={{ margin: '0 0 6px' }}>Tap a pot to choose its account.</p>
              )}
              {g.account && g.unclaimed > 0 && (
                <button type="button" className="chip" style={{ marginBottom: 6 }} onClick={() => setSheet({ move: unalloc?.id ?? 0 })}>{pkr(fromPaisa(g.unclaimed))} not in a pot · Sort it</button>
              )}
              {g.account && g.unclaimed < 0 && (
                <button type="button" className="short-chip" onClick={() => fixShort(g)}>
                  {pkr(fromPaisa(-g.unclaimed))} short: pots here hold more than the account · Fix it
                </button>
              )}
              <div className="card list">
                {g.pots.map(card)}
                <button className="item" onClick={() => setSheet({ new: g.account?.id ?? null })}>
                  <span className="tile-icon" style={{ width: 28, height: 28 }}><Plus size={16} /></span><span className="grow muted">New pot</span>
                </button>
              </div>
            </section>
          ))}
        </>
      )}
      {sheet === 'new' && <NewPotSheet onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === 'object' && 'new' in sheet && <NewPotSheet accountId={sheet.new} onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === 'object' && 'move' in sheet && pots.data && (
        <MoveMoneySheet pots={pots.data} from={sheet.move === unalloc?.id || !sheet.move ? unalloc?.id : sheet.move}
          to={sheet.move === unalloc?.id || !sheet.move ? user[0]?.id : unalloc?.id} onClose={() => setSheet(null)} />
      )}
      {sheet && typeof sheet === 'object' && 'edit' in sheet && <EditPot pot={sheet.edit} onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === 'object' && 'fix' in sheet && pots.data && (
        <MoveMoneySheet pots={pots.data} from={sheet.fix.from} to={unalloc?.id} amount={sheet.fix.amount}
          note={`Pots in ${sheet.fix.account} hold ${pkr(sheet.fix.amount)} more than the account has. Choose the pot that has too much; the extra goes to Not in a pot, and nothing has to move between banks.`}
          onClose={() => setSheet(null)} />
      )}
    </div>
  );
}
