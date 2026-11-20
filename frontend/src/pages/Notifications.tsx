import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { BellRing, CalendarClock, Gauge, HandCoins, Inbox, Wallet } from 'lucide-react';
import { api } from '../api/client';
import type { AppNotification } from '../api/types';
import { useLoad } from '../lib/data';
import { currentSubscription, enablePush, isInstalled, isIos, pushSupported } from '../lib/pwa';
import { ErrorNote, PageHead, Skeleton, useToast } from '../components/ui';

const ICON = { money: Wallet, review: Inbox, limit: Gauge, friend: HandCoins, due: CalendarClock } as const;

export function ago(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'Asia/Karachi' });
}

const dayOf = (iso: string) => new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' });
export const changed = () => window.dispatchEvent(new Event('tally:notifications'));

/** Ask once, in context, to send these to the phone too (REQ-NOT-03). */
export function PushOffer({ compact = false }: { compact?: boolean }) {
  const toast = useToast();
  const cfg = useLoad(api.notifySettings);
  const [on, setOn] = useState<boolean | null>(null);
  const [error, setError] = useState<unknown>();
  useEffect(() => { void currentSubscription().then((s) => setOn(!!s)); }, []);
  if (!cfg.data?.push_key || on !== false) return null;
  if (!pushSupported()) {
    // iPhones only allow web push for apps added to the Home Screen (iOS 16.4+).
    if (!isIos() || isInstalled()) return null;
    return (
      <div className="soft small" role="note">
        <b>Get these on your iPhone:</b> tap Share, then <b>Add to Home Screen</b>, open Tally from there and turn notifications on.
      </div>
    );
  }
  if (typeof Notification !== 'undefined' && Notification.permission === 'denied') {
    return compact ? null : <div className="soft small">Notifications are blocked for Tally in this browser. Allow them in the site settings to get alerts on this device.</div>;
  }
  return (
    <div className="soft row" style={{ alignItems: 'center' }}>
      <BellRing size={20} style={{ color: 'var(--primary)', flex: 'none' }} />
      <span className="grow small"><b>Get these on this device</b><br />Bank alerts, limits and due dates, even when Tally is closed.</span>
      <button className="btn primary sm" onClick={async () => {
        setError(undefined);
        try {
          const r = await enablePush(cfg.data!.push_key!);
          if (r === 'on') { setOn(true); toast('Notifications are on'); cfg.reload(); }
          else if (r === 'denied') setError(new Error('Notifications were not allowed. You can allow them in your browser settings.'));
        } catch (e) { setError(e); }
      }}>Turn on</button>
      <ErrorNote error={error} />
    </div>
  );
}

export default function Notifications() {
  const nav = useNavigate();
  const list = useLoad(api.notifications);
  const [error, setError] = useState<unknown>();
  const items = list.data?.items ?? [];

  async function open(n: AppNotification) {
    if (!n.read_at) {
      try { await api.markRead([n.id]); } catch (e) { setError(e); }
      changed();
    }
    nav(n.link || '/');
  }

  const today = dayOf(new Date().toISOString());
  const groups: [string, AppNotification[]][] = [];
  for (const n of items) {
    const label = dayOf(n.created_at) === today ? 'Today' : 'Earlier';
    const g = groups.at(-1);
    if (g && g[0] === label) g[1].push(n); else groups.push([label, [n]]);
  }

  return (
    <div className="page" style={{ maxWidth: 720 }}>
      <PageHead back title="Notifications" actions={(list.data?.unread ?? 0) > 0 && (
        <button className="btn sm" onClick={async () => {
          try { await api.markRead(); list.reload(); changed(); } catch (e) { setError(e); }
        }}>Mark all read</button>
      )} />
      <ErrorNote error={error || list.error} />
      <PushOffer />
      {list.loading && !list.data ? <Skeleton h={60} n={3} /> : items.length === 0 ? (
        <div className="muted small" style={{ padding: '40px 4px', textAlign: 'center' }}>
          Nothing yet. Tally will tell you here when a bank alert comes in, a limit gets close or something is due.
        </div>
      ) : groups.map(([label, ns]) => (
        <section key={label} aria-label={label}>
          <p className="note-group">{label}</p>
          <ul className="notes">
            {ns.map((n) => {
              const I = ICON[n.kind as keyof typeof ICON] ?? Inbox;
              return (
                <li key={n.id}>
                  <button className={`note${n.read_at ? '' : ' unread'}`} onClick={() => void open(n)}>
                    <span className="tile-icon"><I size={17} /></span>
                    <span className="grow" style={{ minWidth: 0 }}>
                      <b>{n.title}</b>
                      {n.body && <div className="small muted">{n.body}</div>}
                      <div className="tiny muted" style={{ marginTop: 2 }}>{ago(n.created_at)}</div>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
