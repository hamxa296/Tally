import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowLeft, Check, CircleHelp, Copy, X } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import { initials } from '../lib/pots';
import { pkr } from '../lib/money';
import { LoadingLine } from './Loading';

export function PageHead({ title, back, actions }: { eyebrow?: ReactNode; title: string; back?: string | boolean; actions?: ReactNode }) {
  const nav = useNavigate();
  // Go back to wherever you came from (Home, after a search); the fixed path is only for a page opened directly.
  const fresh = useLocation().key === 'default';
  const goBack = () => (typeof back === 'string' && fresh ? nav(back) : nav(-1));
  return (
    <header className="page-head">
      {back && (
        <button className={`back${back === '/more' ? ' mobile-back' : ''}`} aria-label="Back" onClick={goBack}>
          <ArrowLeft size={18} />
        </button>
      )}
      <div className="titles">
        <h1>{title}</h1>
      </div>
      {actions && <div className="head-actions">{actions}</div>}
    </header>
  );
}

export function Avatar({ name, light, square, size }: { name: string | null | undefined; light?: boolean; square?: boolean; size?: number }) {
  // Matte and neutral: initials on the surface colour, the same for everyone.
  void light;
  return (
    <span className={`avatar${light ? ' light' : ''}${square ? ' sq' : ''}`} style={size ? { width: size, height: size } : undefined} aria-hidden>
      {initials(name)}
    </span>
  );
}

export function Sheet({ title, onClose, children, actions }: { title: string; onClose: () => void; children: ReactNode; actions?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  // Read before autoFocus moves it, so closing hands focus back to what opened the sheet.
  const [opener] = useState(() => document.activeElement as HTMLElement | null);
  // Kept in a ref: a parent that re-renders passes a new onClose, and that must not move the focus
  // (it took the keyboard away while typing).
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close.current();
    document.addEventListener('keydown', onKey);
    const box = ref.current;
    if (!box?.contains(document.activeElement)) box?.querySelector<HTMLElement>('input, select, textarea, button:not(.icon-btn)')?.focus();
    return () => { document.removeEventListener('keydown', onKey); opener?.focus?.(); };
  }, [opener]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <div className="sheet-head">
          <h2>{title}</h2>
          {actions}
          <button className="icon-btn" aria-label="Close" onClick={onClose}><X size={18} /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

/** Tally's own "are you sure?" (instead of the browser's grey confirm box). */
export function ConfirmSheet({ title, body, action, onConfirm, onClose }: { title: string; body?: ReactNode; action: string; onConfirm: () => Promise<void> | void; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  return (
    <Sheet title={title} onClose={onClose}>
      <div className="stack">
        {body && <p className="muted" style={{ margin: 0 }}>{body}</p>}
        <ErrorNote error={error} />
        <button className="btn danger block" disabled={busy} onClick={async () => { setBusy(true); setError(undefined); try { await onConfirm(); } catch (e) { setError(e); setBusy(false); } }}>{action}</button>
        <button className="btn block" onClick={onClose}>Cancel</button>
      </div>
    </Sheet>
  );
}

export function ErrorNote({ error }: { error?: unknown }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : String(error);
  return <div className="alert error" role="alert">{msg}</div>;
}

export function Skeleton({ h = 72, n = 1, line = true }: { h?: number; n?: number; line?: boolean }) {
  return (
    <div className="stack">
      {Array.from({ length: n }, (_, i) => <div key={i} className="skeleton" style={{ height: h }} />)}
      {line && <LoadingLine />}
    </div>
  );
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <span className="switch">
      <input type="checkbox" role="switch" aria-label={label} checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span />
    </span>
  );
}

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  const toast = useToast();
  return (
    <button
      className="btn sm"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          setTimeout(() => setDone(false), 1600);
        } catch {
          toast('Could not copy. Select the text and copy it instead.');
        }
      }}
    >
      {done ? <Check size={16} /> : <Copy size={16} />} {done ? 'Copied' : label}
    </button>
  );
}

/* ---------- toast ---------- */
type ToastFn = (msg: string, action?: { label: string; run: () => void }) => void;
const ToastCtx = createContext<ToastFn>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [t, setT] = useState<{ msg: string; action?: { label: string; run: () => void }; id: number } | null>(null);
  const show = useCallback<ToastFn>((msg, action) => setT({ msg, action, id: Date.now() }), []);
  useEffect(() => {
    if (!t) return;
    const h = setTimeout(() => setT(null), t.action ? 6000 : 3200);
    return () => clearTimeout(h);
  }, [t]);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {t && (
        <div className="toast" role="status" key={t.id}>
          <span>{t.msg}</span>
          {t.action && <button onClick={() => { t.action!.run(); setT(null); }}>{t.action.label}</button>}
        </div>
      )}
    </ToastCtx.Provider>
  );
}

/** A small ⓘ that shows a short explanation when tapped, so screens don't carry paragraphs of help text. */
export function InfoTip({ children, label = 'What is this?' }: { children: ReactNode; label?: string }) {
  const [at, setAt] = useState<{ top?: number; bottom?: number; left: number; width: number } | null>(null);
  const ref = useRef<HTMLSpanElement>(null);
  const open = at !== null;
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => { if (!ref.current?.contains(e.target as Node)) setAt(null); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setAt(null); };
    const y0 = window.scrollY;
    const scrolled = () => { if (Math.abs(window.scrollY - y0) > 40) setAt(null); };   // a nudge doesn't close it
    const close = () => setAt(null);
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', esc);
    window.addEventListener('scroll', scrolled, { passive: true });
    window.addEventListener('resize', close);
    return () => {
      document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', esc);
      window.removeEventListener('scroll', scrolled); window.removeEventListener('resize', close);
    };
  }, [open]);
  const toggle = (e: React.MouseEvent<HTMLButtonElement>) => {
    e.preventDefault(); e.stopPropagation();
    if (open) { setAt(null); return; }
    // Placed above the icon (6px gap), kept on screen. Falls back below if too close to viewport top.
    const r = e.currentTarget.getBoundingClientRect();
    const width = Math.min(280, window.innerWidth - 24);
    const left = Math.max(12, Math.min(r.left - 12, window.innerWidth - width - 12));
    if (r.top < 140) {
      setAt({ top: r.bottom + 6, left, width });
    } else {
      setAt({ bottom: window.innerHeight - r.top + 6, left, width });
    }
  };
  return (
    <span className="info-tip" ref={ref}>
      <button type="button" className="info-btn" aria-label={label} aria-expanded={open} onClick={toggle}>
        <CircleHelp size={15} />
      </button>
      {at && <span className="info-pop" role="note" style={{ top: at.top, bottom: at.bottom, left: at.left, width: at.width }}>{children}</span>}
    </span>
  );
}

/** An amount the way the brand shows it: a small grey "PKR", the number, and any paisa in grey.
 * With `count`, the number rolls up to its value when it first shows or changes. */
export function Money({ value, className, sign, count }: { value: string; className?: string; sign?: '-' | '+' | ''; count?: boolean }) {
  const shown = useCountUp(value, !!count);
  const [, cur, num] = /^(.*?PKR) (.*)$/.exec(pkr(shown, sign === undefined ? {} : { sign })) ?? [];
  const [whole, cents] = (num ?? '').split('.');
  return <span className={`money${className ? ` ${className}` : ''}`}><small>{cur}</small> {whole}{cents !== undefined && <span className="cents">.{cents}</span>}</span>;
}

const reduceMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** The roll up from zero plays once per app open; after that amounts show straight away. */
const COUNTED = 'tally.counted';
const hasCounted = () => { try { return sessionStorage.getItem(COUNTED) === '1'; } catch { return false; } };
const markCounted = () => { try { sessionStorage.setItem(COUNTED, '1'); } catch { /* private mode */ } };

/** Rolls a money string from where it was to its new value over ~0.7s (from zero only on the first open). */
function useCountUp(value: string, on: boolean) {
  const [first] = useState(() => on && !reduceMotion() && !hasCounted());
  const [shown, setShown] = useState(first ? '0' : value);
  const from = useRef(first ? 0 : Number(value) || 0);
  useEffect(() => {
    const target = Number(value);
    if (!on || reduceMotion() || !Number.isFinite(target)) { setShown(value); return; }
    markCounted();
    const start = from.current, t0 = performance.now(), dur = 720;
    if (start === target) { setShown(value); return; }
    const dp = value.includes('.') ? 2 : 0;
    let raf = 0;
    const tick = (t: number) => {
      const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 4);
      const v = start + (target - start) * e;
      setShown(k < 1 ? v.toFixed(dp) : value);
      if (k < 1) raf = requestAnimationFrame(tick); else from.current = target;
    };
    raf = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(raf); from.current = target; };
  }, [value, on]);
  return shown;
}

/** A range slider with a filled track and a springy thumb. */
export function Slider({ value, min = 0, max, step = 1, onChange, label }: { value: number; min?: number; max: number; step?: number; onChange: (v: number) => void; label: string }) {
  const pct = max > min ? ((Math.min(Math.max(value, min), max) - min) / (max - min)) * 100 : 0;
  return (
    <input type="range" className="slider" aria-label={label} min={min} max={max} step={step} value={Math.min(value, max)}
      style={{ ['--p' as string]: `${pct}%` }} onChange={(e) => onChange(Number(e.target.value))} />
  );
}

/** Slide the knob to the end to confirm. A tap or Enter works too, so it never blocks anyone. */
export function SwipeConfirm({ children, onConfirm, disabled, type = 'button' }: { children: ReactNode; onConfirm?: () => void; disabled?: boolean; type?: 'button' | 'submit' }) {
  const track = useRef<HTMLButtonElement>(null);
  const [x, setX] = useState(0);
  const [drag, setDrag] = useState(false);
  const [done, setDone] = useState(false);
  const start = useRef<{ px: number; max: number; moved: boolean } | null>(null);
  const finish = () => {
    setDone(true);
    if (type === 'submit') track.current?.form?.requestSubmit(); else onConfirm?.();
    window.setTimeout(() => { setDone(false); setX(0); }, 900);
  };
  return (
    <button ref={track} type="button" className={`swipe${drag ? ' dragging' : ''}${done ? ' done' : ''}`} disabled={disabled}
      style={{ ['--x' as string]: `${x}px` }}
      onClick={() => { if (start.current?.moved) { start.current = null; return; } finish(); }}
      onPointerDown={(e) => {
        const el = track.current!; const max = el.clientWidth - 56;
        start.current = { px: e.clientX - x, max, moved: false }; setDrag(true); el.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        const s = start.current; if (!s || !drag) return;
        const nx = Math.max(0, Math.min(s.max, e.clientX - s.px));
        if (Math.abs(nx) > 4) s.moved = true;
        setX(nx);
      }}
      onPointerUp={() => {
        const s = start.current; setDrag(false);
        if (!s) return;
        if (s.moved && x >= s.max * 0.85) { setX(s.max); finish(); } else setX(0);
      }}
      onPointerCancel={() => { setDrag(false); setX(0); start.current = null; }}>
      <span className="swipe-label" style={{ opacity: Math.max(0, 1 - x / 160) }}>{children}</span>
      <span className="swipe-chev" aria-hidden>›››</span>
      <span className="swipe-knob" aria-hidden><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14M13 6l6 6-6 6" /></svg></span>
    </button>
  );
}

/** The tally-mark logo: four strokes and a slash. */
export function TallyMark({ size = 26, color = 'var(--cta)' }: { size?: number; color?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2} strokeLinecap="round" aria-hidden>
      <path d="M6 5v14M10 5v14M14 5v14M18 5v14M3 16.5L21 7.5" />
    </svg>
  );
}

/** Progress as tally marks: one stroke per item, lit as they are done (Review). */
export function TallyProgress({ done, total }: { done: number; total: number }) {
  const n = Math.min(total, 12);
  return (
    <span className="tally-progress" aria-hidden>
      {Array.from({ length: n }, (_, i) => <i key={i} className={i < Math.round((done / Math.max(total, 1)) * n) ? 'on' : ''} />)}
    </span>
  );
}
