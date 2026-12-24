import { useState } from 'react';
import { DateField } from './DateField';
import { Download, Share } from 'lucide-react';
import { downloadExport, type ExportKind } from '../api/client';
import { useFeatures } from '../lib/features';
import { ErrorNote, InfoTip, Sheet } from './ui';

const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' });
const addDays = (d: string, n: number) => {
  const x = new Date(`${d}T12:00:00Z`);
  x.setUTCDate(x.getUTCDate() + n);
  return x.toISOString().slice(0, 10);
};

const FILES: [ExportKind, string][] = [
  ['all', 'All of them (zip)'], ['transactions', 'Payments'], ['by_label', 'By label'], ['by_pot', 'By pot'], ['by_month', 'By month'],
];

type Range = 'view' | '3m' | 'year' | 'all' | 'custom';

function rangeOf(r: Range, view: [string, string], custom: [string, string]): [string, string] {
  const t = today();
  switch (r) {
    case 'view': return view;
    case '3m': return [`${addDays(`${t.slice(0, 7)}-15`, -61).slice(0, 7)}-01`, t];
    case 'year': return [`${t.slice(0, 4)}-01-01`, t];
    case 'all': return [addDays(t, -3650), t];
    default: return custom;
  }
}

function save(file: File) {
  const url = URL.createObjectURL(file);
  const a = document.createElement('a');
  a.href = url;
  a.download = file.name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Phones (and the installed app) save through the share sheet: "Save to Files", Drive, WhatsApp... */
const viaShare = (f: File) =>
  matchMedia('(pointer: coarse)').matches && typeof navigator.canShare === 'function' && navigator.canShare({ files: [f] });

/** Export spending as CSV (REQ-REP-07). `view` is the period on screen, both dates included. */
export function ExportSheet({ view, viewName, onClose }: { view: [string, string]; viewName: string; onClose: () => void }) {
  const withPots = useFeatures().has('pots');
  const [kind, setKind] = useState<ExportKind>('all');
  const [range, setRange] = useState<Range>('view');
  const [custom, setCustom] = useState<[string, string]>(view);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [ready, setReady] = useState<File | null>(null);
  const [start, end] = rangeOf(range, view, custom);
  const ranges: [Range, string][] = [['view', viewName], ['3m', 'Last 3 months'], ['year', 'This year'], ['all', 'Everything'], ['custom', 'Pick dates']];

  const go = async () => {
    setBusy(true); setError(null); setReady(null);
    try {
      const f = await downloadExport(kind, start, end);
      if (viaShare(f)) setReady(f);   // the share sheet needs a fresh tap
      else { save(f); onClose(); }
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const share = async () => {
    if (!ready) return;
    try {
      await navigator.share({ files: [ready], title: ready.name });
      onClose();
    } catch (e) {
      if ((e as Error).name !== 'AbortError') save(ready);
    }
  };

  return (
    <Sheet title="Export spending" onClose={onClose}>
      <div className="stack">
        <div className="stack" style={{ gap: 6 }}>
          <div><b className="small">File</b>
            <InfoTip label="What's in each file?">
              Payments: one row each, with account, label and payee. {withPots ? 'By label, By pot' : 'By label'}, By month: totals spent.
              Amounts are in PKR and open as numbers in Excel or Google Sheets.
            </InfoTip>
          </div>
          <div className="chips" role="radiogroup" aria-label="File">
            {FILES.filter(([k]) => withPots || k !== 'by_pot').map(([k, l]) => (
              <button key={k} type="button" role="radio" aria-checked={kind === k} className={`chip${kind === k ? ' on' : ''}`}
                onClick={() => { setKind(k); setReady(null); }}>{l}</button>
            ))}
          </div>
        </div>
        <div className="stack" style={{ gap: 6 }}>
          <b className="small">Dates</b>
          <div className="chips" role="radiogroup" aria-label="Dates">
            {ranges.map(([k, l]) => (
              <button key={k} type="button" role="radio" aria-checked={range === k} className={`chip${range === k ? ' on' : ''}`}
                onClick={() => { setRange(k); setReady(null); }}>{l}</button>
            ))}
          </div>
          {range === 'custom' && (
            <div className="grid cols-2">
              <div className="field">From
                <DateField value={custom[0]} max={today()} label="From" onChange={(v) => { setCustom([v, custom[1]]); setReady(null); }} />
              </div>
              <div className="field">To
                <DateField value={custom[1]} max={today()} label="To" onChange={(v) => { setCustom([custom[0], v]); setReady(null); }} />
              </div>
            </div>
          )}
        </div>
        <ErrorNote error={error} />
        {ready ? (
          <button className="btn primary" onClick={share}><Share size={17} /> Save or share {ready.name.endsWith('.zip') ? 'zip' : 'CSV'}</button>
        ) : (
          <button className="btn primary" disabled={busy || !start || !end} onClick={go}>
            <Download size={17} /> {busy ? 'Preparing…' : 'Download'}
          </button>
        )}
      </div>
    </Sheet>
  );
}
