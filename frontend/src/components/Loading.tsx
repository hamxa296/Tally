import { useEffect, useState } from 'react';
import { CloudOff, RefreshCw, Signal, Check } from 'lucide-react';
import { useNet } from '../lib/net';

/*
 * What a wait looks like. Nothing at all for the first moment (most loads finish before you'd notice),
 * then Tally's four marks and a slash drawing themselves, and one calm line that changes every couple
 * of seconds. Apps aren't made faster, they're made to feel faster.
 */
const LINES = [
  'Counting your rupees…',
  'Fetching your numbers…',
  'Checking for new bank alerts…',
  'Adding up this week…',
  'Lining up your payments…',
  'Tallying up…',
  'Waking the server up…',
  'Almost there…',
];
const SLOW_LINES = ['Weak connection, still trying…', 'Taking longer than usual…', 'Hang on, the signal is slow…'];
const OFF_LINES = ['No connection right now…', 'Waiting for a signal…'];

function useLine(lines: string[], every = 2200) {
  const [i, setI] = useState(() => Math.floor(Math.random() * lines.length));
  useEffect(() => { const t = window.setInterval(() => setI((n) => n + 1), every); return () => window.clearInterval(t); }, [every]);
  return lines[i % lines.length];
}

function useAfter(ms: number) {
  const [on, setOn] = useState(ms <= 0);
  useEffect(() => { if (ms <= 0) return; const t = window.setTimeout(() => setOn(true), ms); return () => window.clearTimeout(t); }, [ms]);
  return on;
}

function linesFor(net: string, lines?: string[]) {
  if (net === 'offline' || net === 'reconnecting') return OFF_LINES;
  if (net === 'slow') return SLOW_LINES;
  return lines ?? LINES;
}

/** The tally marks: four strokes, then the slash across them, drawn in turn. */
export function Marks({ size = 34 }: { size?: number }) {
  return (
    <svg className="marks" width={size} height={size} viewBox="0 0 36 36" aria-hidden>
      {[7, 13, 19, 25].map((x, i) => <line key={x} x1={x} y1={8} x2={x} y2={28} style={{ animationDelay: `${i * 120}ms` }} />)}
      <line className="slash" x1={4} y1={24} x2={30} y2={11} />
    </svg>
  );
}

/** One changing line, for under a skeleton. Appears only if the wait goes on. */
export function LoadingLine({ delay = 700, lines }: { delay?: number; lines?: string[] }) {
  const net = useNet();
  const show = useAfter(delay);
  const pool = linesFor(net, lines);
  const line = useLine(pool);
  if (!show) return null;
  return <p className="loading-line" role="status" aria-live="polite"><span key={line}>{line}</span></p>;
}

/** A whole screen still on its way: marks and a line, centred. */
export function Loader({ delay = 250, lines, full = false }: { delay?: number; lines?: string[]; full?: boolean }) {
  const show = useAfter(delay);
  if (!show) return <div className={full ? 'loader full' : 'loader'} aria-busy />;
  return (
    <div className={full ? 'loader full on' : 'loader on'} aria-busy>
      <Marks />
      <LoadingLine delay={0} lines={lines} />
    </div>
  );
}

/**
 * The connection, said plainly at the top of the screen: offline, reconnecting, weak, then "Back online"
 * for a moment. Saved numbers stay on screen underneath the whole time.
 */
export function ConnectionStatus() {
  const net = useNet();
  const [shown, setShown] = useState(net);
  // A weak connection is only worth mentioning if it lasts; the others are said straight away.
  useEffect(() => {
    if (net === 'slow') { const t = window.setTimeout(() => setShown('slow'), 900); return () => window.clearTimeout(t); }
    setShown(net);
  }, [net]);
  const info = {
    offline: { icon: CloudOff, text: 'Offline · showing saved numbers' },
    reconnecting: { icon: RefreshCw, text: 'Can’t reach Tally · reconnecting' },
    slow: { icon: Signal, text: 'Weak connection · still loading' },
    back: { icon: Check, text: 'Back online' },
    ok: null,
  }[shown];
  return (
    <div className={`net${info ? ' on' : ''} net-${shown}`} role={info ? 'status' : undefined} aria-live="polite">
      {info && <><info.icon size={14} className={shown === 'reconnecting' ? 'spin' : undefined} /><span>{info.text}</span></>}
    </div>
  );
}
