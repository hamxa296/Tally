import { NavLink, Outlet } from 'react-router-dom';
import { ArrowLeftRight, CalendarClock, HandCoins, Home, Inbox, Landmark, Layers, LineChart, MoreHorizontal, Settings, Wand2 } from 'lucide-react';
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

export default function Layout() {
  const { user } = useSession();
  const { data: s } = useLoad(api.summary);
  const { data: pending } = useLoad(() => api.transactions('pending', 500));
  const { data: transfers } = useLoad(api.transfersNeedingPots);
  const { data: unpaired } = useLoad(api.transfersUnpaired);
  const count = (pending?.length ?? 0) + (s?.review_items ?? 0) + (transfers?.length ?? 0) + (unpaired?.length ?? 0);

  return (
    <div className="app">
      <aside className="sidebar" aria-label="Main">
        <div className="brand"><span className="logo">T</span>Tally</div>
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
