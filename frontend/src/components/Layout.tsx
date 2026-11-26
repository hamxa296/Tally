import { Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeftRight, Bell, CalendarClock, HandCoins, Home, Inbox, Landmark, Layers, MoreHorizontal, Settings, Wand2, CircleUser } from 'lucide-react';
import { api } from '../api/client';
import { useHome } from '../lib/home';
import { refresh } from '../lib/data';
import { ConnectionStatus } from './Loading';
import { useSession } from '../lib/session';
import { Avatar, Skeleton } from './ui';
import Tour from './Tour';
import TabBar, { type Tab } from './TabBar';
import { GlassFilter } from './LiquidGlass';

const SIDE = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/review', label: 'Review', icon: Inbox, badge: true },
  { to: '/pots', label: 'Pots', icon: Layers },
  { to: '/accounts', label: 'Accounts', icon: Landmark },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/loans', label: 'Loans', icon: HandCoins },
  { to: '/plan', label: 'Bills & limits', icon: CalendarClock },
  { to: '/rules', label: 'Rules', icon: Wand2 },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/more', label: 'More', icon: MoreHorizontal },
];

const TABS: Tab[] = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/review', label: 'Review', icon: Inbox, badge: true },
  { to: '/pots', label: 'Pots', icon: Layers },
  { to: '/loans', label: 'Loans', icon: HandCoins },
  { to: '/more', label: 'You', icon: CircleUser, also: ['/accounts', '/transactions', '/rules', '/summaries', '/plan', '/afford', '/settings'] },
];

/** The bell's number and the app icon's: unread notifications (REQ-NOT-02). Shown at once from the last
 * visit, then checked on every page, every minute, when the app comes back, after any change to the money
 * (a sorted payment clears its own notification on the server) and when a push arrives. Opening a screen
 * reads the news that pointed to it; to-dos stay until they're done. */
function useUnread(initial: number | undefined) {
  const [n, setN] = useState(initial ?? 0);
  useEffect(() => { if (initial !== undefined) setN(initial); }, [initial]);
  const loc = useLocation();
  const nav = useNavigate();
  const nRef = useRef(n);
  nRef.current = n;
  useEffect(() => {
    let alive = true;
    const take = (r: { unread: number } | undefined) => { if (alive && r) setN(r.unread); };
    const load = () => api.unread().then(take).catch(() => undefined);
    // Opened from a push notification: that one is read now.
    const id = Number(new URLSearchParams(loc.search).get('n'));
    if (id) {
      setN((x) => Math.max(0, x - 1));   // the icon drops straight away, before the server answers
      void api.markRead([id]).then(take, load);
      const q = new URLSearchParams(loc.search);
      q.delete('n');
      nav({ pathname: loc.pathname, search: q.toString() ? `?${q}` : '' }, { replace: true });
    } else if (nRef.current > 0 && loc.pathname !== '/notifications') {
      void api.markSeen(loc.pathname).then(take, load);   // also answers with the fresh count
    } else void load();
    const t = window.setInterval(load, 60_000);
    const vis = () => { if (document.visibilityState === 'visible') void load(); };
    // A push came in while the app was open: new money, so reload what's on screen and the count.
    const msg = (e: MessageEvent) => { if (e.data?.type === 'tally:push') { refresh('data'); void load(); } };
    document.addEventListener('visibilitychange', vis);
    window.addEventListener('tally:notifications', load);
    navigator.serviceWorker?.addEventListener('message', msg);
    return () => {
      alive = false; window.clearInterval(t); document.removeEventListener('visibilitychange', vis);
      window.removeEventListener('tally:notifications', load); navigator.serviceWorker?.removeEventListener('message', msg);
    };
  }, [loc.pathname, loc.search, nav]);
  useEffect(() => {
    // The number on the installed app's icon, where the phone supports it.
    const nv = navigator as Navigator & { setAppBadge?: (n: number) => Promise<void>; clearAppBadge?: () => Promise<void> };
    if (n > 0) void nv.setAppBadge?.(n).catch(() => undefined); else void nv.clearAppBadge?.().catch(() => undefined);
  }, [n]);
  return n;
}

/**
 * Safari-style tab bar: shrinks when you scroll down to read, comes back when you scroll up,
 * reach the end of the page, or change page. One passive listener, at most one check per frame.
 */
function useCompactBar(path: string) {
  const [compact, setCompact] = useState(false);
  const last = useRef(0);
  useEffect(() => { setCompact(false); last.current = window.scrollY; }, [path]);
  useEffect(() => {
    let frame = 0;
    last.current = window.scrollY;
    const check = () => {
      frame = 0;
      const y = window.scrollY;
      const dy = y - last.current;
      if (Math.abs(dy) < 6) return;
      last.current = y;
      const atEnd = window.innerHeight + y >= document.documentElement.scrollHeight - 24;
      // Keep the bar full size while the guided tour is pointing at it.
      const touring = !!document.querySelector('.tour-spot');
      setCompact(dy > 0 && y > 48 && !atEnd && !touring);
    };
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(check); };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => { window.removeEventListener('scroll', onScroll); cancelAnimationFrame(frame); };
  }, []);
  return compact;
}

/** True once the page has scrolled: the frosted strip at the top fades in so text slides under glass. */
function useScrolled() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let frame = 0;
    const check = () => { frame = 0; setOn(window.scrollY > 8); };
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(check); };
    check();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => { window.removeEventListener('scroll', onScroll); cancelAnimationFrame(frame); };
  }, []);
  return on;
}

export default function Layout() {
  const { user } = useSession();
  const { data: home } = useHome();
  const count = home?.to_review ?? 0;
  const unread = useUnread(home?.unread);
  const here = useLocation();
  const compact = useCompactBar(here.pathname);
  const scrolled = useScrolled();
  // Entrance motion plays on the first screen only; from the first page change on, pages just fade in (styles.css, .settled).
  const first = useRef(here.pathname);
  useEffect(() => { if (here.pathname !== first.current) document.documentElement.classList.add('settled'); }, [here.pathname]);
  // A new page opens at the top, before it paints. Without this it inherited the last page's
  // scroll, so content jumped and the tab bar sprang back from compact mid-switch.
  useLayoutEffect(() => { if (here.pathname !== first.current) window.scrollTo(0, 0); }, [here.pathname]);

  return (
    <div className="app">
      <aside className="sidebar" aria-label="Main">
        <div className="brand"><img className="logo" src="/favicon.svg" alt="" />Tally</div>
        <nav className="nav">
          {SIDE.map(({ to, label, icon: I, end, badge }) => (
            <NavLink key={to} to={to} end={end}>
              <I size={18} /> {label}
              {badge && count > 0 && <span className="count" aria-label={`${count} to review`}>{count}</span>}
            </NavLink>
          ))}
        </nav>
        <NavLink to="/settings" className="me">
          <Avatar name={user?.full_name || user?.email} light />
          <span className="grow ellipsis">
            {user?.full_name || 'You'}
            <small className="ellipsis">{user?.email}</small>
          </span>
        </NavLink>
      </aside>
      <main className="content">
        {here.pathname !== '/notifications' && (
          <Link to="/notifications" className="bell" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}>
            <Bell size={20} />{unread > 0 && <span className="bell-dot">{unread > 9 ? '9+' : unread}</span>}
          </Link>
        )}
        <div className="route" key={here.pathname}>
          <Suspense fallback={<div className="page"><Skeleton h={90} n={3} /></div>}><Outlet /></Suspense>
        </div>
      </main>
      <div className={`top-glass${scrolled ? ' on' : ''}`} aria-hidden />
      <ConnectionStatus />
      <TabBar tabs={TABS} compact={compact} count={count} />
      <Tour />
      <GlassFilter />
    </div>
  );
}
