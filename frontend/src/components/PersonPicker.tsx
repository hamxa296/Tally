import { useId, useMemo, useState } from 'react';
import { Plus, X } from 'lucide-react';
import { api } from '../api/client';
import type { Person } from '../api/types';
import { useLoad } from '../lib/data';
import { Avatar } from './ui';

/** Who a loan is with: someone already on the Loans page (id), or a new person the user added on purpose
 * (id null). null means nobody is chosen yet. The bank's payee name is never filled in by itself, so one
 * friend can't turn into "Hassan Raza" and "HASSAN RAZA SHAIKH". */
export type PersonPick = { id: number | null; name: string } | null;

export const nameWords = (s: string | null | undefined) =>
  (s ?? '').toLowerCase().replace(/[^\p{L}\p{N} ]/gu, ' ').split(/\s+/).filter((w) => w.length > 1);
const key = (s: string) => s.trim().toLowerCase().replace(/\s+/g, ' ');

/** Every typed word starts one of the name's words: "has ra" finds Hassan Raza. */
function matches(name: string, q: string) {
  const ws = nameWords(name);
  const qs = nameWords(q).length ? nameWords(q) : q.trim().toLowerCase() ? [q.trim().toLowerCase()] : [];
  return qs.every((x) => ws.some((w) => w.startsWith(x)));
}

/** The bank's name for someone and a person on the list share all the words of the shorter one:
 * "HASSAN RAZA SHAIKH" is probably Hassan Raza. Only a hint; the user still picks. */
export function looksLike(person: string, payee: string | null | undefined) {
  const a = new Set(nameWords(person)), b = new Set(nameWords(payee));
  if (!a.size || !b.size) return false;
  const [s, l] = a.size <= b.size ? [a, b] : [b, a];
  return [...s].every((w) => l.has(w));
}

export function PersonPicker({ value, onChange, payee, label, placeholder, people: given }: {
  value: PersonPick; onChange: (p: PersonPick) => void; payee?: string | null; label: string; placeholder?: string; people?: Person[];
}) {
  const loaded = useLoad(api.people, [], 'people');
  const people = useMemo(() => given ?? loaded.data ?? [], [given, loaded.data]);
  const [q, setQ] = useState('');
  const id = useId();
  const hints = useMemo(() => (payee ? people.filter((p) => looksLike(p.name, payee)) : []), [people, payee]);
  const list = useMemo(() => {
    if (!q.trim()) {
      const rest = [...people].filter((p) => !hints.includes(p)).sort((a, b) => b.loans - a.loans).slice(0, Math.max(0, 5 - hints.length));
      return [...hints, ...rest];
    }
    return people.filter((p) => matches(p.name, q)).sort((a, b) => Number(hints.includes(b)) - Number(hints.includes(a))).slice(0, 6);
  }, [people, q, hints]);
  const exact = people.find((p) => key(p.name) === key(q));

  if (value) {
    return (
      <div className="field pp">
        <span>{label}</span>
        <div className="pp-chosen" data-testid="person-chosen">
          <Avatar name={value.name} size={34} />
          <span className="grow" style={{ minWidth: 0 }}>
            <b className="ellipsis" style={{ display: 'block' }}>{value.name}</b>
            <span className="tiny muted">{value.id == null ? 'New person' : 'Already on your loans'}</span>
          </span>
          <button type="button" className="icon-btn" aria-label={`Change from ${value.name}`} onClick={() => { setQ(''); onChange(null); }}><X size={16} /></button>
        </div>
      </div>
    );
  }
  return (
    <div className="field pp">
      <label htmlFor={id}>{label}</label>
      <input id={id} className="input" maxLength={120} value={q} autoComplete="off" placeholder={placeholder ?? 'Type a name'}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== 'Enter') return;
          e.preventDefault();
          if (exact) onChange({ id: exact.id, name: exact.name });
          else if (list.length === 1) onChange({ id: list[0].id, name: list[0].name });
        }} />
      {payee && <span className="tiny muted">The bank calls them “{payee}”</span>}
      {(list.length > 0 || q.trim()) && (
        <div className="pp-list" role="listbox" aria-label="People">
          {list.map((p) => (
            <button key={p.id} type="button" role="option" aria-selected={false} className="pp-opt" onClick={() => onChange({ id: p.id, name: p.name })}>
              <Avatar name={p.name} size={30} />
              <span className="grow ellipsis">{p.name}</span>
              {hints.includes(p) && <span className="pp-hint">Same name as the bank’s</span>}
            </button>
          ))}
          {q.trim() && !exact && (
            <button type="button" className="pp-opt pp-new" onClick={() => onChange({ id: null, name: q.trim().replace(/\s+/g, ' ') })}>
              <span className="pp-plus" aria-hidden><Plus size={16} /></span>
              <span className="grow ellipsis">Add “{q.trim()}” as a new person</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
