import { useEffect, useState } from 'react';
import type { Pot } from '../api/types';
import { parseAmount, pkr, toPaisa } from '../lib/money';
import { potColor, potLabel } from '../lib/pots';
import { fill, setShare, toggleShare, type Share } from '../lib/shares';
import { Slider } from './ui';

const plain = (p: number) => (p / 100).toFixed(2).replace(/\.00$/, '');
const grouped = (p: number) => pkr(plain(p)).replace('PKR ', '');
export type PotAmount = { pot_id: number; amount: string };

/** What to send once the picked pots cover the payment exactly, else null. Pots left at zero are dropped. */
export function sharesReady(shares: Share[], total: number, pots: Pot[]): PotAmount[] | null {
  const holds = holdsOf(pots);
  const amounts = fill(shares, total, holds);
  if (amounts.reduce((a, b) => a + b, 0) !== total || shares.some((s, i) => amounts[i] > holds(s.pot))) return null;
  return shares.map((s, i) => ({ pot_id: s.pot, amount: (amounts[i] / 100).toFixed(2) })).filter((_, i) => amounts[i] > 0);
}

const holdsOf = (pots: Pot[]) => (id: number) => Math.max(0, toPaisa(pots.find((p) => p.id === id)?.balance ?? '0'));

/** REQ-REV-15: a payment paid by several pots together. Tap the pots, then slide or type what each one puts in. */
export function PotShares({ total, pots, choices, shares, onChange }: { total: number; pots: Pot[]; choices: Pot[]; shares: Share[]; onChange: (s: Share[]) => void }) {
  const holds = holdsOf(choices);
  const amounts = fill(shares, total, holds);
  const left = total - amounts.reduce((a, b) => a + b, 0);
  return (
    <>
      <div className="ro-pots">
        {choices.map((p) => {
          const on = shares.some((s) => s.pot === p.id);
          const empty = holds(p.id) <= 0;
          return (
            <button key={p.id} type="button" aria-pressed={on} className={`ro-pot${on ? ' on' : ''}${empty && !on ? ' short' : ''}`} disabled={empty && !on}
              onClick={() => onChange(toggleShare(shares, p.id))}>
              <span className="dot8" style={{ background: potColor(p, pots), width: 10, height: 10, borderRadius: 5 }} />
              <span className="ellipsis">{potLabel(p)}</span>
              <span className="chip-note">has {pkr(p.balance)}</span>
            </button>
          );
        })}
      </div>
      {shares.length > 0 && (
        <div className="pot-shares">
          {shares.map((s, i) => {
            const p = choices.find((x) => x.id === s.pot);
            const others = shares.reduce((n, x, j) => (j !== i && x.set != null ? n + x.set : n), 0);
            return p && <ShareRow key={s.pot} pot={p} color={potColor(p, pots)} value={amounts[i]} holds={holds(s.pot)}
              max={Math.max(0, Math.min(holds(s.pot), shares.length > 2 ? total - others : total))} onSet={(v) => onChange(setShare(shares, s.pot, v))} />;
          })}
          <div className={`ps-left${left === 0 ? ' done' : ''}`} role="status">
            <span>{left === 0 ? 'Covers all of it' : left > 0 ? 'Still to cover' : 'Too much by'}</span>
            <b>{pkr(plain(left === 0 ? total : Math.abs(left)))}</b>
          </div>
        </div>
      )}
    </>
  );
}

function ShareRow({ pot, color, value, holds, max, onSet }: { pot: Pot; color: string; value: number; holds: number; max: number; onSet: (paisa: number) => void }) {
  const name = potLabel(pot);
  const [text, setText] = useState(grouped(value));
  const [typing, setTyping] = useState(false);
  useEffect(() => { if (!typing) setText(grouped(value)); }, [value, typing]);
  return (
    <div className="ps-row" data-testid="pot-share">
      <div className="row" style={{ gap: 10 }}>
        <span className="dot8" style={{ background: color, width: 10, height: 10, borderRadius: 5 }} />
        <span className="grow ellipsis ps-name">{name}</span>
        <label className="ps-amt"><small>PKR</small>
          <input inputMode="decimal" aria-label={`From ${name}`} value={text} style={{ width: `${Math.max(text.length, 1) + 1}ch` }}
            onFocus={(e) => { setTyping(true); e.target.select(); }} onBlur={() => setTyping(false)}
            onChange={(e) => {
              setText(e.target.value);
              const a = parseAmount(e.target.value);
              onSet(a ? toPaisa(a) : 0);
            }} />
        </label>
      </div>
      {/* whole rupees on the way, and the exact figure at the end of the track */}
      <Slider label={`Slide ${name}`} max={Math.ceil(max / 100)} value={Math.ceil(Math.min(value, max) / 100)} onChange={(v) => onSet(Math.min(v * 100, max))} />
      {value > holds && <div className="tiny" style={{ color: 'var(--danger, #b3261e)' }}>{name} only has {pkr(pot.balance)}</div>}
    </div>
  );
}
