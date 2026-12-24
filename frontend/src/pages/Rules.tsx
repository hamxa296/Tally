import { Select } from '../components/Select';
import { useState } from 'react';
import { ArrowDown, ArrowUp, Plus, Trash2, Wand2 } from 'lucide-react';
import { api } from '../api/client';
import type { Account, Intent, Pot, Rule, RuleInput } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { useFeatures } from '../lib/features';
import { parseAmount, pkr } from '../lib/money';
import { INTENT_LABEL, onlyPot, potColor, potLabel } from '../lib/pots';
import { ErrorNote, PageHead, Sheet, Skeleton, Switch, useToast } from '../components/ui';

const SOURCES: Record<string, string> = { email: 'Bank alert emails', 'email:meezan': 'Meezan alerts', 'email:nayapay': 'NayaPay alerts', 'email:askari': 'Askari alerts', 'email:hbl': 'HBL alerts', 'email:easypaisa': 'Easypaisa alerts', csv: 'CSV imports', manual: 'Added by hand' };

/** "Money out to anything containing "Ali Store" → Spending, Mess" */
export function describeRule(r: Rule, pots: Pot[], accounts: Account[]): { when: string; then: string } {
  const parts: string[] = [];
  parts.push(r.direction === 'debit' ? 'Money out' : r.direction === 'credit' ? 'Money in' : 'Any transaction');
  if (r.counterparty_text) parts.push(`with “${r.counterparty_text}”`);
  if (r.account_id) parts.push(`on ${accounts.find((a) => a.id === r.account_id)?.name ?? 'an account'}`);
  if (r.source) parts.push(`from ${SOURCES[r.source] ?? r.source}`);
  if (r.min_amount && r.max_amount) parts.push(`between ${pkr(r.min_amount)} and ${pkr(r.max_amount)}`);
  else if (r.min_amount) parts.push(`of ${pkr(r.min_amount)} or more`);
  else if (r.max_amount) parts.push(`up to ${pkr(r.max_amount)}`);
  const pot = pots.find((p) => p.id === r.pot_id);
  return { when: parts.join(' '), then: pot ? `${INTENT_LABEL[r.intent]} · ${pot.name}` : INTENT_LABEL[r.intent] };
}

const RULE_INTENTS: Intent[] = ['purchase', 'income', 'own_transfer', 'reversal', 'other'];

export function RuleSheet({ pots, accounts, initial, rule, onClose }: {
  pots: Pot[]; accounts: Account[]; initial?: Partial<RuleInput>; rule?: Rule; onClose: () => void;
}) {
  const toast = useToast();
  const { has } = useFeatures();
  const withPots = has('pots');
  const base = rule ?? initial ?? {};
  const [who, setWho] = useState(base.counterparty_text ?? '');
  const [dir, setDir] = useState<string>(rule ? rule.direction ?? '' : initial?.direction ?? 'debit');
  const [acct, setAcct] = useState<string>(base.account_id ? String(base.account_id) : '');
  const [source, setSource] = useState(base.source ?? '');
  const [min, setMin] = useState(base.min_amount ?? '');
  const [max, setMax] = useState(base.max_amount ?? '');
  const [intent, setIntent] = useState<Intent>(base.intent ?? 'purchase');
  const [pot, setPot] = useState<number | null>(base.pot_id ?? (withPots ? null : onlyPot(pots)));
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const noPot = intent === 'own_transfer' || intent === 'reversal';
  const choices = pots.filter((p) => p.kind !== 'pending' && !p.archived && !(p.protected && dir !== 'credit'));

  const save = async () => {
    const mn = min ? parseAmount(String(min)) : null;
    const mx = max ? parseAmount(String(max)) : null;
    if ((min && !mn) || (max && !mx)) { setError(new Error('Amounts must be numbers greater than zero.')); return; }
    const body: RuleInput = {
      counterparty_text: who.trim() || null, direction: (dir || null) as Rule['direction'], account_id: acct ? +acct : null,
      source: source || null, min_amount: mn, max_amount: mx, intent, pot_id: noPot ? null : pot,
    };
    setBusy(true); setError(undefined);
    try {
      if (rule) { await api.updateRule(rule.id, body); toast('Rule updated'); }
      else {
        const r = await api.createRule({ ...body, apply_now: true });
        toast(r.sorted_now ? `Rule saved. It sorted ${r.sorted_now} waiting transaction${r.sorted_now === 1 ? '' : 's'}.` : 'Rule saved');
      }
      refresh('data'); onClose();
    } catch (e) { setError(e); setBusy(false); }
  };

  return (
    <Sheet title={rule ? 'Edit rule' : 'New rule'} onClose={onClose}>
      <div className="stack">
        <b className="small">When a transaction…</b>
        <div className="chips">
          {[['debit', 'Money out'], ['credit', 'Money in'], ['', 'Either']].map(([v, l]) => (
            <button key={v} className={`chip${dir === v ? ' on' : ''}`} onClick={() => setDir(v)}>{l}</button>))}
        </div>
        <label className="field">Name contains<input className="input" value={who} onChange={(e) => setWho(e.target.value)} placeholder="Ali Store, Daewoo, Careem…" maxLength={200} /></label>
        <div className="grid cols-2" style={{ gridTemplateColumns: '1fr 1fr' }}>
          <label className="field">Account
            <Select className="input" value={acct} onChange={(e) => setAcct(e.target.value)}>
              <option value="">Any account</option>
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </Select>
          </label>
          <label className="field">Came from
            <Select className="input" value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="">Anywhere</option>
              {Object.entries(SOURCES).filter(([v]) => has('bank') || !v.startsWith('email')).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </Select>
          </label>
          <label className="field">Amount from (PKR)<input className="input" inputMode="decimal" value={min ?? ''} onChange={(e) => setMin(e.target.value)} placeholder="Any" /></label>
          <label className="field">Amount up to (PKR)<input className="input" inputMode="decimal" value={max ?? ''} onChange={(e) => setMax(e.target.value)} placeholder="Any" /></label>
        </div>
        <b className="small" style={{ marginTop: 6 }}>…sort it as</b>
        <div className="chips">{RULE_INTENTS.map((i) => <button key={i} className={`chip${intent === i ? ' on' : ''}`} onClick={() => setIntent(i)}>{INTENT_LABEL[i]}</button>)}</div>
        {!noPot && withPots && (
          <div className="chips">{choices.map((p) => (
            <button key={p.id} className={`chip${pot === p.id ? ' on' : ''}`} onClick={() => setPot(p.id)}>
              <span className="swatch" style={{ background: pot === p.id ? 'var(--bg)' : potColor(p, pots) }} />{potLabel(p)}
            </button>))}
          </div>
        )}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy || (!noPot && pot == null)} onClick={save}>{rule ? 'Save rule' : 'Create rule'}</button>
        {rule && (
          <button className="btn danger block" disabled={busy} onClick={async () => {
            try { await api.deleteRule(rule.id); refresh('data'); toast('Rule deleted'); onClose(); } catch (e) { setError(e); }
          }}><Trash2 size={16} /> Delete rule</button>
        )}
      </div>
    </Sheet>
  );
}

export default function Rules() {
  const withPots = useFeatures().has('pots');
  const toast = useToast();
  const rules = useLoad(api.rules, [], 'rules');
  const pots = useLoad(api.pots, [], 'pots');
  const accounts = useLoad(api.accounts, [], 'accounts');
  const [sheet, setSheet] = useState<null | 'new' | Rule>(null);
  const list = rules.data ?? [];

  const move = async (i: number, d: -1 | 1) => {
    const ids = list.map((r) => r.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    await api.reorderRules(ids);
    refresh('data');
  };

  return (
    <div className="page">
      <PageHead back="/more" eyebrow={`${list.length} rule${list.length === 1 ? '' : 's'} · first match wins`} title="Rules" actions={<>
        {list.length > 0 && <button className="btn" onClick={async () => {
          const r = await api.runRules(); refresh('data');
          toast(r.sorted ? `Sorted ${r.sorted} transaction${r.sorted === 1 ? '' : 's'}` : 'Nothing waiting matched a rule');
        }}><Wand2 size={17} /> Run now</button>}
        <button className="btn primary" onClick={() => setSheet('new')}><Plus size={17} /> New rule</button>
      </>} />
      <ErrorNote error={rules.error} />
      {!rules.data || !pots.data || !accounts.data ? <Skeleton h={64} n={3} /> : list.length === 0 ? (
        <div className="card empty">
          <div className="ring"><Wand2 size={40} /></div>
          <h2 style={{ margin: '0 0 6px' }}>No rules yet</h2>
          <p className="muted small" style={{ margin: '0 0 16px' }}>When you sort a transaction in Review, choose <b>Save as rule</b> and<br />Tally sorts the next ones from the same place for you.</p>
          <button className="btn soft" onClick={() => setSheet('new')}><Plus size={17} /> Create a rule</button>
        </div>
      ) : (
        <div className="card list">
          {list.map((r, i) => {
            const shown = withPots ? pots.data! : [];
            const d = describeRule(r, shown, accounts.data!);
            const pot = shown.find((p) => p.id === r.pot_id);
            return (
              <div key={r.id} className="item" style={{ opacity: r.enabled ? 1 : 0.55 }}>
                <span className="stack" style={{ gap: 2 }}>
                  <button className="icon-btn" style={{ width: 28, height: 28, border: 0 }} aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={15} /></button>
                  <button className="icon-btn" style={{ width: 28, height: 28, border: 0 }} aria-label="Move down" disabled={i === list.length - 1} onClick={() => move(i, 1)}><ArrowDown size={15} /></button>
                </span>
                <button className="grow" style={{ background: 'none', border: 0, textAlign: 'left', cursor: 'pointer', padding: 0 }} onClick={() => setSheet(r)}>
                  <b style={{ display: 'block' }}>{d.when}</b>
                  <span className="sub row" style={{ gap: 6 }}>{pot && <span className="swatch" style={{ background: potColor(pot, pots.data) }} />}→ {d.then} · used {r.times_applied} time{r.times_applied === 1 ? '' : 's'}</span>
                </button>
                <Switch checked={r.enabled} label={`Rule ${i + 1} on`} onChange={async (v) => { await api.updateRule(r.id, { enabled: v }); refresh('data'); }} />
              </div>
            );
          })}
        </div>
      )}
      {sheet && pots.data && accounts.data && (
        <RuleSheet pots={pots.data} accounts={accounts.data} rule={sheet === 'new' ? undefined : sheet} onClose={() => setSheet(null)} />
      )}
    </div>
  );
}
