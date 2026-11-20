import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeftRight, Bell, CalendarClock, HandCoins, Home, Inbox, Landmark, Layers, LineChart, MoreHorizontal, Settings, Wand2 } from 'lucide-react';
import { api } from '../api/client';
import { useLoad } from '../lib/data';
import { useSession } from '../lib/session';
import { Avatar } from './ui';
import Tour from './Tour';

const SIDE = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/review', label: 'Review', icon: Inbox, badge: true },
  { to: '/pots', label: 'Pots', icon: Layers },
  { to: '/accounts', label: 'Accounts', icon: Landmark },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/loans', label: 'Loans', icon: HandCoins },
  { to: '/plan', label: 'Bills & limits', icon: CalendarClock },
  { to: '/rules', label: 'Rules', icon: Wand2 },
  { to: '/summaries', label: 'Summaries', icon: LineChart },
  { to: '/settings', label: 'Settings', icon: Settings },
];

const TABS = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/review', label: 'Review', icon: Inbox, badge: true },
  { to: '/pots', label: 'Pots', icon: Layers },
  { to: '/loans', label: 'Loans', icon: HandCoins },
  { to: '/accounts', label: 'Accounts', icon: Landmark },
  { to: '/more', label: 'More', icon: MoreHorizontal },
];

/** Unread notifications for the bell (REQ-NOT-02): checked every minute and whenever the app comes back. */
function useUnread() {
  const [n, setN] = useState(0);
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => {
    let alive = true;
    const load = () => api.unread().then((r) => { if (alive) setN(r.unread); }).catch(() => undefined);
    // Opened from a push notification: that one is read now.
    const id = Number(new URLSearchParams(loc.search).get('n'));
    if (id) {
      void api.markRead([id]).finally(load);
      const q = new URLSearchParams(loc.search);
      q.delete('n');
      nav({ pathname: loc.pathname, search: q.toString() ? `?${q}` : '' }, { replace: true });
    } else void load();
    const t = window.setInterval(load, 60_000);
    const vis = () => { if (document.visibilityState === 'visible') void load(); };
    document.addEventListener('visibilitychange', vis);
    window.addEventListener('tally:notifications', load);
    return () => { alive = false; window.clearInterval(t); document.removeEventListener('visibilitychange', vis); window.removeEventListener('tally:notifications', load); };
  }, [loc.pathname, loc.search, nav]);
  useEffect(() => {
    // The number on the installed app's icon, where the phone supports it.
    const nv = navigator as Navigator & { setAppBadge?: (n: number) => Promise<void>; clearAppBadge?: () => Promise<void> };
    if (n > 0) void nv.setAppBadge?.(n).catch(() => undefined); else void nv.clearAppBadge?.().catch(() => undefined);
  }, [n]);
  return n;
}

export default function Layout() {
  const { user } = useSession();
  const { data: s } = useLoad(api.summary);
  const { data: pending } = useLoad(() => api.transactions('pending', 500));
  const { data: transfers } = useLoad(api.transfersNeedingPots);
  const { data: unpaired } = useLoad(api.transfersUnpaired);
  const count = (pending?.length ?? 0) + (s?.review_items ?? 0) + (transfers?.length ?? 0) + (unpaired?.length ?? 0);
  const unread = useUnread();
  const here = useLocation();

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
          <NavLink to="/notifications">
            <Bell size={18} /> Notifications
            {unread > 0 && <span className="count" aria-label={`${unread} unread`}>{unread}</span>}
          </NavLink>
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
          <Link to="/notifications" className="bell mobile-only" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}>
            <Bell size={20} />{unread > 0 && <span className="bell-dot">{unread > 9 ? '9+' : unread}</span>}
          </Link>
        )}
        <Outlet />
      </main>
      <nav className="tabbar" aria-label="Main">
        {TABS.map(({ to, label, icon: I, end, badge }) => (
          <NavLink key={to} to={to} end={end}>
            <I size={21} />
            {label}
            {badge && count > 0 && <span className="dot">{count}</span>}
          </NavLink>
        ))}
      </nav>
      <Tour />
    </div>
  );
}
