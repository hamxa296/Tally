import { useRef, useState, type PointerEvent } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import type { LucideIcon } from 'lucide-react';

export interface Tab { to: string; label: string; icon: LucideIcon; end?: boolean; badge?: boolean; also?: string[] }

const PAD = 4; // the bar's side padding, matches .tabbar padding

const under = (path: string, to: string) => path === to || path.startsWith(`${to}/`);

/** Which tab the current page belongs to (pages opened from You count as You), or -1. */
function activeIndex(tabs: Tab[], path: string) {
  const i = tabs.findIndex((t) => (t.end ? path === t.to : under(path, t.to)));
  return i >= 0 ? i : tabs.findIndex((t) => t.also?.some((a) => under(path, a)));
}

/**
 * Floating glass tab bar with an iOS-style lens: it slides between tabs when the page changes,
 * and you can press anywhere on the bar and drag the lens across the icons; letting go opens
 * the tab under your finger. A plain tap still works like a link.
 */
export default function TabBar({ tabs, compact, count }: { tabs: Tab[]; compact: boolean; count: number }) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const bar = useRef<HTMLElement>(null);
  const drag = useRef<{ id: number; x0: number; on: boolean } | null>(null);
  const swallowClick = useRef(false);
  const [pos, setPos] = useState<number | null>(null); // lens position in tab units while dragging

  const current = activeIndex(tabs, pathname);
  const hover = pos === null ? null : Math.round(pos);
  const lensAt = pos ?? current;

  const toIndex = (clientX: number) => {
    const r = bar.current!.getBoundingClientRect();
    const slot = (r.width - PAD * 2) / tabs.length;
    return Math.min(tabs.length - 1, Math.max(0, (clientX - r.left - PAD) / slot - 0.5));
  };

  const down = (e: PointerEvent) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    drag.current = { id: e.pointerId, x0: e.clientX, on: false };
  };
  const move = (e: PointerEvent) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    if (!d.on) {
      if (Math.abs(e.clientX - d.x0) < 8) return;
      d.on = true;
      bar.current?.setPointerCapture(e.pointerId);
    }
    setPos(toIndex(e.clientX));
  };
  const up = (e: PointerEvent) => {
    const d = drag.current;
    drag.current = null;
    if (!d || d.id !== e.pointerId || !d.on) return;
    const i = Math.round(toIndex(e.clientX));
    swallowClick.current = true; // the drag ends with a click on whatever was pressed first
    setTimeout(() => { swallowClick.current = false; }, 0);
    setPos(null);
    if (i !== current) navigate(tabs[i].to);
  };
  const cancel = () => { drag.current = null; setPos(null); };

  const cls = ['tabbar', compact && 'compact', pos !== null && 'dragging'].filter(Boolean).join(' ');
  return (
    <nav
      ref={bar} className={cls} aria-label="Main"
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={cancel} onLostPointerCapture={cancel}
      onClickCapture={(e) => { if (swallowClick.current) { e.preventDefault(); e.stopPropagation(); } }}
    >
      <span
        className="tab-lens" aria-hidden
        style={{ transform: `translateX(${Math.max(0, lensAt) * 100}%)`, opacity: lensAt < 0 ? 0 : 1 }}
      />
      {tabs.map(({ to, label, icon: I, end, badge }, i) => (
        <NavLink key={to} to={to} end={end} draggable={false} className={() => [current === i && 'active', hover === i && 'lensed'].filter(Boolean).join(' ') || undefined}
          aria-current={current === i ? 'page' : undefined}>
          <I size={21} />
          <span className="tab-label">{label}</span>
          {badge && count > 0 && <span className="dot">{count}</span>}
        </NavLink>
      ))}
    </nav>
  );
}
