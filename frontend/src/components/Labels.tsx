import { useState } from 'react';
import { Plus } from 'lucide-react';
import { api } from '../api/client';
import type { Label } from '../api/types';
import { refresh, useLoad } from '../lib/data';

/** The user's labels (REQ-LBL-01), shared by every screen and kept in memory between them. */
export const useLabels = () => useLoad(() => api.labels(), [], 'labels');

/** Pick what a payment was for. Tap the chosen one again to clear it. New labels are made right here,
 * once, and offered everywhere after that (REQ-LBL-02). */
export function LabelPicker({ value, onChange, labels, title = 'What was it for?' }: {
  value: number | null | undefined; onChange: (id: number | null) => void; labels?: Label[]; title?: string;
}) {
  const own = useLabels();
  const list = (labels ?? own.data ?? []).filter((l) => !l.archived || l.id === value);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [error, setError] = useState<string | null>(null);

  async function add() {
    const n = name.trim();
    if (!n) return;
    try {
      const l = await api.createLabel(n);
      setName(''); setAdding(false); setError(null);
      onChange(l.id);
      refresh();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }

  return (
    <div role="group" aria-label={title}>
      {title && <div className="small muted" style={{ marginBottom: 6 }}>{title}</div>}
      <div className="chips label-chips">
        {list.map((l) => (
          <button key={l.id} type="button" className={`chip${value === l.id ? ' on' : ''}`} aria-pressed={value === l.id}
            onClick={() => onChange(value === l.id ? null : l.id)}>
            <span className="swatch" style={{ background: value === l.id ? '#fff' : l.color }} />{l.name}
          </button>
        ))}
        {adding ? (
          <span className="chip-input">
            <input className="input" autoFocus maxLength={40} placeholder="New label" value={name} aria-label="New label name"
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void add(); } if (e.key === 'Escape') setAdding(false); }} />
            <button type="button" className="btn sm primary" onClick={() => void add()}>Add</button>
          </span>
        ) : (
          <button type="button" className="chip" onClick={() => setAdding(true)} aria-label="New label"><Plus size={13} /> New</button>
        )}
      </div>
      {error && <div className="tiny" style={{ color: 'var(--danger)', marginTop: 4 }}>{error}</div>}
    </div>
  );
}

/** A small coloured tag for lists. */
export function LabelTag({ id, labels }: { id: number | null | undefined; labels?: Label[] }) {
  const own = useLabels();
  const l = (labels ?? own.data ?? []).find((x) => x.id === id);
  if (!l) return null;
  return <span className="label-tag"><span className="swatch" style={{ background: l.color }} />{l.name}</span>;
}
