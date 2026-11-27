import { Children, isValidElement, useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Check } from 'lucide-react';

/** Tally's own dropdown. A drop-in for <select>: same props, the same <option> children, and
 * onChange still hands back `e.target.value`, so call sites only change the tag. The native one
 * shows the operating system's menu (a grey Windows list on PCs), which doesn't match the app. */
interface Opt { value: string; label: ReactNode; text: string; disabled?: boolean }
type Change = { target: { value: string }; currentTarget: { value: string } };

interface Props {
  value?: string | number | readonly string[];
  onChange?: (e: Change) => void;
  children?: ReactNode;
  className?: string;
  style?: CSSProperties;
  disabled?: boolean;
  required?: boolean;
  id?: string;
  'aria-label'?: string;
}

const textOf = (n: ReactNode): string => {
  if (n == null || typeof n === 'boolean') return '';
  if (typeof n === 'string' || typeof n === 'number') return String(n);
  if (Array.isArray(n)) return n.map(textOf).join('');
  if (isValidElement<{ children?: ReactNode }>(n)) return textOf(n.props.children);
  return '';
};

function collect(children: ReactNode, out: Opt[] = []): Opt[] {
  Children.forEach(children, (c) => {
    if (!isValidElement<{ value?: string | number; children?: ReactNode; disabled?: boolean }>(c)) return;
    if (c.type === 'option') {
      const text = textOf(c.props.children);
      out.push({ value: c.props.value != null ? String(c.props.value) : text, label: c.props.children, text, disabled: c.props.disabled });
    } else collect(c.props.children, out);
  });
  return out;
}

export function Select({ value, onChange, children, className = '', style, disabled, required, id, 'aria-label': ariaLabel }: Props) {
  const opts = collect(children);
  const v = value == null ? '' : String(value);
  const chosen = opts.find((o) => o.value === v) ?? opts.find((o) => !o.disabled && o.value === '') ?? null;
  const [open, setOpen] = useState(false);
  const [hi, setHi] = useState(0);
  const [pos, setPos] = useState<CSSProperties>({});
  const btn = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const listId = useId();
  const typed = useRef({ s: '', t: 0 });

  const place = useCallback(() => {
    const b = btn.current?.getBoundingClientRect();
    if (!b) return;
    const vh = window.innerHeight, vw = window.innerWidth;
    const want = Math.min(320, opts.length * 44 + 12);
    const below = vh - b.bottom - 12, above = b.top - 12;
    const up = below < want && above > below;
    const width = Math.max(b.width, 200);
    const left = Math.max(8, Math.min(b.left, vw - width - 8));
    setPos({ left, width, maxHeight: Math.max(120, Math.min(320, up ? above - 6 : below - 6)), ...(up ? { bottom: vh - b.top + 6 } : { top: b.bottom + 6 }) });
  }, [opts.length]);

  const show = () => {
    if (disabled) return;
    const i = Math.max(0, opts.findIndex((o) => o.value === v));
    setHi(i); place(); setOpen(true);
  };
  const close = (focus = true) => { setOpen(false); if (focus) btn.current?.focus(); };
  const choose = (o: Opt) => {
    if (o.disabled) return;
    close();
    if (o.value !== v) onChange?.({ target: { value: o.value }, currentTarget: { value: o.value } });
  };

  useLayoutEffect(() => { if (open) list.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }); }, [open]);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!list.current?.contains(t) && !btn.current?.contains(t)) close(false);
    };
    const scroll = (e: Event) => { if (!list.current?.contains(e.target as Node)) close(false); };
    document.addEventListener('pointerdown', away, true);
    window.addEventListener('scroll', scroll, true);
    window.addEventListener('resize', place);
    return () => { document.removeEventListener('pointerdown', away, true); window.removeEventListener('scroll', scroll, true); window.removeEventListener('resize', place); };
  }, [open, place]);

  const step = (from: number, d: number) => {
    for (let i = from + d; i >= 0 && i < opts.length; i += d) if (!opts[i].disabled) return i;
    return from;
  };
  const key = (e: React.KeyboardEvent) => {
    if (!open) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(e.key)) { e.preventDefault(); show(); }
      return;
    }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === 'Tab') close(false);
    else if (e.key === 'ArrowDown') { e.preventDefault(); setHi((i) => step(i, 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setHi((i) => step(i, -1)); }
    else if (e.key === 'Home') { e.preventDefault(); setHi(step(-1, 1)); }
    else if (e.key === 'End') { e.preventDefault(); setHi(step(opts.length, -1)); }
    else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (opts[hi]) choose(opts[hi]); }
    else if (e.key.length === 1) {
      const now = Date.now(), t = typed.current;
      t.s = (now - t.t > 700 ? '' : t.s) + e.key.toLowerCase(); t.t = now;
      const i = opts.findIndex((o) => !o.disabled && o.text.toLowerCase().startsWith(t.s));
      if (i >= 0) setHi(i);
    }
  };
  useEffect(() => { if (open) list.current?.querySelector<HTMLElement>(`[data-i="${hi}"]`)?.scrollIntoView({ block: 'nearest' }); }, [hi, open]);

  return (
    <>
      <button type="button" ref={btn} id={id} className={`${className} select-btn${chosen && chosen.value === '' ? ' placeholder' : ''}`} style={style}
        disabled={disabled} aria-label={ariaLabel} data-value={v} aria-haspopup="listbox" aria-expanded={open} aria-controls={open ? listId : undefined}
        aria-activedescendant={open && opts[hi] ? `${listId}-o${hi}` : undefined}
        onClick={(e) => { e.preventDefault(); if (open) close(false); else show(); }} onKeyDown={key}>
        <span className="select-val">{chosen?.label ?? ' '}</span>
      </button>
      {/* Keeps the browser's "please fill this in" check on forms that need an answer. */}
      {required && <input className="select-req" tabIndex={-1} aria-hidden required value={v} onChange={() => {}}
        onInvalid={(e) => { e.preventDefault(); btn.current?.focus(); show(); }} />}
      {open && createPortal(
        <div className="select-pop" ref={list} id={listId} role="listbox" aria-label={ariaLabel ?? chosen?.text} style={pos}>
          {opts.map((o, i) => (
            <div key={o.value + i} id={`${listId}-o${i}`} data-i={i} role="option" aria-selected={o.value === v} aria-disabled={o.disabled || undefined}
              className={`select-opt${i === hi ? ' hi' : ''}`} onPointerMove={() => !o.disabled && setHi(i)}
              onPointerDown={(e) => e.preventDefault()} onClick={() => choose(o)}>
              <span className="grow ellipsis">{o.label}</span>
              {o.value === v && <Check size={16} className="select-check" />}
            </div>
          ))}
        </div>, document.body)}
    </>
  );
}
