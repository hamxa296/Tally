import { useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeftRight, Bell, CalendarClock, Check, Download, ChevronRight, CircleHelp, Landmark, LineChart, LogOut, Mail, Minus, Moon, Settings as Cog, SlidersHorizontal, Sparkles, Trash2, Wand2 } from 'lucide-react';
import { api } from '../api/client';
import { refresh, useLoad } from '../lib/data';
import { shows, useFeatures } from '../lib/features';
import { useSession } from '../lib/session';
import { Avatar, ErrorNote, InfoTip, PageHead, Sheet, Switch, useToast } from '../components/ui';
import { startTour } from '../components/Tour';
import { AskSettings } from '../components/AskSettings';
import { IncomeDaySheet } from './Home';
import { nextIncomeFor, shortDate } from '../lib/allowance';
import { useTheme } from '../lib/theme';

const ordinal = (n: number) => `${n}${n % 10 === 1 && n !== 11 ? 'st' : n % 10 === 2 && n !== 12 ? 'nd' : n % 10 === 3 && n !== 13 ? 'rd' : 'th'}`;
import { canPrompt, currentSubscription, disablePush, enablePush, isInstalled, isIos, onPwaChange, promptInstall, pushSupported } from '../lib/pwa';

/** Dark mode toggle card — sits right above Notifications. */
function DarkModeSection() {
  const { theme, toggleTheme } = useTheme();
  return (
    <section className="card pad row" aria-label="Appearance">
      <span className="tile-icon"><Moon size={19} /></span>
      <span className="grow"><b>Dark mode</b>
        <div className="small muted">Switch between light and dark themes</div>
      </span>
      <Switch checked={theme === 'dark'} label="Toggle dark mode" onChange={toggleTheme} />
    </section>
  );
}

/** REQ-NOT-03/04: this device on or off, and which kinds reach the phone. */
function NotifySection() {
  const toast = useToast();
  const cfg = useLoad(api.notifySettings, [], 'notify-settings', { on: ['settings'] });
  const [here, setHere] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  useEffect(() => { void currentSubscription().then((s) => setHere(!!s)); }, []);
  const c = cfg.data;
  if (!c) return null;
  const blocked = typeof Notification !== 'undefined' && Notification.permission === 'denied';
  const why = !c.push_key ? 'Push notifications aren\u2019t set up on this server yet. You\u2019ll still see everything under the bell.'
    : !pushSupported() ? (isIos() && !isInstalled() ? 'On iPhone, add Tally to your Home Screen first (Share \u2192 Add to Home Screen), then turn this on from there.' : 'This browser can\u2019t receive push notifications.')
    : blocked ? 'Notifications are blocked for Tally. Allow them in this browser\u2019s site settings.' : null;

  async function toggle(v: boolean) {
    setBusy(true); setError(undefined);
    try {
      if (v) {
        const r = await enablePush(c!.push_key!);
        if (r === 'denied') throw new Error('Notifications were not allowed. You can allow them in your browser settings.');
        setHere(r === 'on'); if (r === 'on') toast('Notifications on for this device');
      } else { await disablePush(); setHere(false); toast('Notifications off for this device'); }
      cfg.reload();
    } catch (e) { setError(e); } finally { setBusy(false); }
  }

  return (
    <section className="card pad stack" aria-label="Notifications">
      <div className="row">
        <span className="tile-icon"><Bell size={19} /></span>
        <span className="grow"><b>Notifications on this device</b>
          {why ? <div className="small muted">{why}</div> : c.devices > 1 && <div className="small muted">On for {c.devices} devices</div>}</span>
        {!why && <Switch checked={!!here} label="Notifications on this device" onChange={(v) => { if (!busy) void toggle(v); }} />}
      </div>
      <ErrorNote error={error} />
      {c.devices > 0 && (
        <div className="stack" style={{ gap: 8 }}>
          <span className="small muted">Send to my phone:</span>
          {c.kinds.map((k) => (
            <label key={k.kind} className="row" style={{ justifyContent: 'space-between' }}>
              <span className="small">{k.label}</span>
              <Switch checked={k.push} label={k.label} onChange={async (v) => {
                const off = c.kinds.filter((x) => (x.kind === k.kind ? !v : !x.push)).map((x) => x.kind);
                try { await api.setPushOff(off); cfg.reload(); } catch (e) { setError(e); }
              }} />
            </label>
          ))}
          <button className="btn sm" style={{ alignSelf: 'flex-start' }} onClick={async () => {
            try { await api.pushTest(); toast('Sent. It should arrive in a few seconds.'); } catch (e) { setError(e); }
          }}>Send a test</button>
        </div>
      )}
    </section>
  );
}

/** REQ-LBL-04: the user's own labels, defined once and reused everywhere. */
function LabelsSection() {
  const toast = useToast();
  const all = useLoad(() => api.labels(true), [], 'labels-all', { on: ['labels'] });
  const [name, setName] = useState('');
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState('');
  const [showOld, setShowOld] = useState(false);
  const [error, setError] = useState<unknown>();
  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setError(undefined);
    try { await fn(); refresh('labels'); toast(msg); } catch (e) { setError(e); }
  };
  const live = (all.data ?? []).filter((l) => !l.archived);
  const old = (all.data ?? []).filter((l) => l.archived);
  return (
    <section className="card pad stack" aria-label="Labels">
      <div><b>Labels</b><InfoTip>What money was spent on, like Food or Laundry. Tally fills them in from the payee and remembers your changes.</InfoTip></div>
      <ul className="label-admin">
        {live.map((l) => (
          <li key={l.id}>
            <span className="swatch" style={{ background: l.color }} />
            {editing === l.id ? (
              <form className="row grow" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); void run(() => api.changeLabel(l.id, { name: draft }), 'Renamed').then(() => setEditing(null)); }}>
                <input className="input" autoFocus maxLength={40} value={draft} onChange={(e) => setDraft(e.target.value)} aria-label={`New name for ${l.name}`} />
                <button className="btn sm primary">Save</button>
              </form>
            ) : (
              <>
                <button className="grow link-plain" onClick={() => { setEditing(l.id); setDraft(l.name); }} aria-label={`Rename ${l.name}`}>{l.name}</button>
                <button className="btn sm" onClick={() => void run(() => api.changeLabel(l.id, { archived: true }), `${l.name} archived`)}>Archive</button>
              </>
            )}
          </li>
        ))}
      </ul>
      <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); if (name.trim()) void run(() => api.createLabel(name.trim()), 'Label added').then(() => setName('')); }}>
        <input className="input grow" maxLength={40} placeholder="New label, e.g. Gym" value={name} onChange={(e) => setName(e.target.value)} aria-label="New label" />
        <button className="btn primary" disabled={!name.trim()}>Add</button>
      </form>
      {old.length > 0 && (
        <button className="link-btn" style={{ alignSelf: 'flex-start' }} onClick={() => setShowOld((v) => !v)}>{showOld ? 'Hide' : 'Show'} archived ({old.length})</button>
      )}
      {showOld && old.map((l) => (
        <div key={l.id} className="row small"><span className="swatch" style={{ background: l.color }} /><span className="grow muted">{l.name}</span>
          <button className="btn sm" onClick={() => void run(() => api.changeLabel(l.id, { archived: false }), `${l.name} is back`)}>Restore</button></div>
      ))}
      <ErrorNote error={error} />
    </section>
  );
}

/** REQ-PWA-01: Tally on the home screen like any other app. */
function InstallSection() {
  const [, bump] = useState(0);
  useEffect(() => onPwaChange(() => bump((n) => n + 1)), []);
  if (isInstalled()) return null;
  const ios = isIos();
  if (!canPrompt() && !ios) return null;
  return (
    <section className="card pad row" aria-label="Install Tally">
      <img src="/icons/icon-192.png" alt="" width={40} height={40} style={{ borderRadius: 10, flex: 'none' }} />
      <span className="grow"><b>Install Tally</b>
        {ios && <div className="small muted">Share → Add to Home Screen</div>}</span>
      {!ios && <button className="btn primary sm" onClick={() => void promptInstall()}><Download size={16} /> Install</button>}
    </section>
  );
}

function DeleteSheet({ onClose }: { onClose: () => void }) {
  const { signOut } = useSession();
  const [text, setText] = useState('');
  const [error, setError] = useState<unknown>();
  return (
    <Sheet title="Delete my data" onClose={onClose}>
      <div className="stack">
        <p className="muted" style={{ margin: 0 }}>This permanently deletes your account and everything in it, including anything you’ve hidden. It cannot be undone.</p>
        <label className="field">Type DELETE to confirm<input className="input" value={text} onChange={(e) => setText(e.target.value)} autoCapitalize="characters" /></label>
        <ErrorNote error={error} />
        <button className="btn danger block" disabled={text !== 'DELETE'} onClick={async () => {
          try { await api.deleteMe(); signOut(); } catch (e) { setError(e); }
        }}><Trash2 size={17} /> Delete everything</button>
      </div>
    </Sheet>
  );
}

export default function Settings() {
  const { has } = useFeatures();
  const { user, setUser, signOut } = useSession();
  const toast = useToast();
  const fwd = useLoad(api.forwarding, [], 'forwarding', { on: ['forwarding'], skip: !has('bank') });
  const [name, setName] = useState(user?.full_name ?? '');
  const [del, setDel] = useState(false);
  const [income, setIncome] = useState(false);
  const [error, setError] = useState<unknown>();
  if (!user) return null;
  const next = nextIncomeFor(user);
  const fwdOn = fwd.data?.status === 'active';
  const sorts = has('pots') || has('bank');   // something for Tally to sort

  const patch = async (p: Parameters<typeof api.updateMe>[0], msg: string) => {
    try { setUser(await api.updateMe(p)); toast(msg); } catch (e) { setError(e); }
  };

  return (
    <div className="page">
      <PageHead back="/more" eyebrow="Account and privacy" title="Settings" />
      <ErrorNote error={error} />
      <div className="split">
        <div className="stack">
          <Link to="/settings/yours" className="card pad row">
            <span className="tile-icon"><SlidersHorizontal size={19} /></span>
            <span className="grow"><b>Your Tally</b><div className="small muted">Choose what you see</div></span>
            <ChevronRight size={18} className="muted" />
          </Link>
          {has('bank') && <Link to="/settings/forwarding" className="card pad row">
            <span className="tile-icon"><Mail size={19} /></span>
            <span className="grow"><b>Email forwarding</b></span>
            {fwd.data && <span className={`pill ${fwdOn ? 'ok' : 'warn'}`}>{fwdOn ? 'Working' : fwd.data?.status === 'awaiting_confirmation' ? 'Confirm in Gmail' : 'Set up'}</span>}
            <ChevronRight size={18} className="muted" />
          </Link>}

          <InstallSection />
          <DarkModeSection />
          <NotifySection />
          {has('money') && <LabelsSection />}

          <section className="card pad row" style={{ alignItems: 'flex-start' }}>
            <span className="tile-icon"><Sparkles size={19} /></span>
            <span className="grow"><b>AI help</b><InfoTip>Turns on Ask Tally and AI pot suggestions. The AI gets your words, the names of your accounts, pots and people, and your totals (pot and account balances, spending, loans) so it can answer properly; never account numbers or emails.</InfoTip>
              <div className="small muted">Ask Tally and smarter suggestions</div></span>
            <Switch checked={user.llm_opt_in} label="AI help" onChange={(v) => patch({ llm_opt_in: v }, v ? 'AI help on' : 'AI help off')} />
          </section>
          {user.llm_opt_in && <AskSettings user={user} patch={patch} />}

          {sorts && <section className="card pad stack" aria-label="How much Tally decides">
            <div><b>How much Tally decides</b><InfoTip>Your own rules always apply. This is about Tally's suggestions for everything else. Protected pots, loans and transfers always wait for you.</InfoTip></div>
            {([
              ['ask', 'Always ask me', ''],
              ['unsure', 'Only ask when unsure', 'Sorts a payee the way you always do'],
              ['auto', 'Sort it for me after a day', 'You can undo it'],
              ['off', 'No suggestions', ''],
            ] as const).map(([v, label, sub]) => (
              <label key={v} className="row" style={{ alignItems: 'flex-start', gap: 10, cursor: 'pointer' }}>
                <input type="radio" name="sort_mode" checked={user.sort_mode === v} style={{ marginTop: 3 }}
                  onChange={() => patch({ sort_mode: v }, 'Saved')} />
                <span><b style={{ fontWeight: 600 }}>{label}</b>{sub && <div className="small muted">{sub}</div>}</span>
              </label>
            ))}
          </section>}

          {has('money') && <section className="card pad row">
            <span className="grow"><b>Payday</b><InfoTip>When your allowance, pay or scholarship comes in. Home then shows what you can spend per day until then.</InfoTip></span>
            <button className="btn sm" aria-label="When your money arrives" onClick={() => setIncome(true)}>
              {!next ? 'Not set' : user.next_income_on && next.date.toISOString().slice(0, 10) === user.next_income_on ? shortDate(next.date) : `Every ${ordinal(user.income_day!)}`}
            </button>
            {income && <IncomeDaySheet day={user.income_day} on={user.next_income_on ?? null} onClose={() => setIncome(false)}
              onSave={async (p) => { setUser(await api.updateMe(p)); toast('Saved'); setIncome(false); }} />}
          </section>}

          <section className="card pad stack">
            <div><b>{has('bank') ? 'Your name, as your bank shows it' : 'Your name'}</b><InfoTip>{[has('bank') && 'Used to recognise transfers between your own accounts.', has('loans') && 'Friends you link loans with see it.'].filter(Boolean).join(' ') || 'What Tally calls you.'}</InfoTip></div>
            <div className="row">
              <input className="input grow" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} aria-label="Full name" />
              <button className="btn" disabled={name.trim() === (user.full_name ?? '')} onClick={() => patch({ full_name: name.trim() || null }, 'Name saved')}>Save</button>
            </div>
          </section>
        </div>

        <aside className="stack">
          <section className="card pad row">
            <Avatar name={user.full_name || user.email} light size={44} />
            <span className="grow ellipsis"><b>{user.full_name || 'You'}</b><div className="small muted ellipsis">{user.email}</div></span>
          </section>
          <section className="card pad stack" style={{ gap: 6 }}>
            <b>What Tally keeps</b>
            {(has('money') ? ['Amounts, dates and merchants', 'Last 4 to 6 digits of accounts', 'Your pots, rules and notes'] : ['Your loans, dates and notes', 'The names you add']).map((x) => (
              <div key={x} className="row small" style={{ gap: 8 }}><Check size={15} style={{ color: 'var(--pos)' }} />{x}</div>))}
            <b style={{ marginTop: 10 }}>Never kept</b>
            {['OTP codes and passwords', 'Full account or card numbers', 'Your bank login'].map((x) => (
              <div key={x} className="row small" style={{ gap: 8 }}><Minus size={15} style={{ color: 'var(--danger)' }} />{x}</div>))}
            {user.security_discards > 0 && (
              <p className="tiny muted" style={{ margin: '8px 0 0' }}>{user.security_discards} email{user.security_discards === 1 ? '' : 's'} that looked like a code or password {user.security_discards === 1 ? 'was' : 'were'} thrown away unread.</p>
            )}
          </section>
          <section className="card pad stack">
            <b>Delete my data</b>
            <div className="row">
              <button className="btn sm danger" onClick={() => setDel(true)}><Trash2 size={15} /> Delete my data</button>
              <span className="grow" />
              <button className="btn sm" onClick={signOut}><LogOut size={15} /> Log out</button>
            </div>
          </section>
          <section className="card pad row" data-tour="replay">
            <span className="grow"><b>Tour of the app</b></span>
            <button className="btn sm" onClick={startTour}>Replay the tour</button>
          </section>
          <a className="small muted" href="/privacy.html" target="_blank" rel="noopener" style={{ padding: '0 4px' }}>Privacy policy</a>
        </aside>
      </div>
      {del && <DeleteSheet onClose={() => setDel(false)} />}
    </div>
  );
}

export function More() {
  const { parts, has } = useFeatures();
  const { user, signOut } = useSession();
  const nav = useNavigate();
  const fwd = useLoad(api.forwarding, [], 'forwarding', { on: ['forwarding'], skip: !has('bank') });
  const rules = useLoad(api.rules, [], 'rules', { skip: !shows(parts, '/rules') });
  const Row = ({ to, icon: I, label, extra }: { to: string; icon: typeof Mail; label: string; extra?: ReactNode }) => !shows(parts, to) ? null : (
    <Link to={to} className="item"><span className="tile-icon"><I size={18} /></span><span className="grow">{label}</span>{extra}<ChevronRight size={18} className="muted" /></Link>
  );
  return (
    <div className="page">
      <PageHead title="You" />
      <div className="stack">
        <Link to="/settings" className="card item">
          <Avatar name={user?.full_name || user?.email} light />
          <span className="grow ellipsis"><b>{user?.full_name || 'You'}</b><div className="sub ellipsis">{user?.email}</div></span>
          <ChevronRight size={18} className="muted" />
        </Link>
        {has('money') && <><div className="group-label" style={{ padding: '6px 4px 0' }}>Money</div>
        <div className="card list">
          <Row to="/accounts" icon={Landmark} label="Accounts" />
          {has('pots') && <Row to="/transactions" icon={ArrowLeftRight} label="Transactions" />}
          <Row to="/rules" icon={Wand2} label="Rules" extra={rules.data?.length ? <span className="pill">{rules.data.length} rule{rules.data.length === 1 ? '' : 's'}</span> : undefined} />
          <Row to="/summaries" icon={LineChart} label="Spending" />
          <Row to="/plan" icon={CalendarClock} label="Bills & limits" />
          <Row to="/afford" icon={CircleHelp} label="Can I afford it?" />
        </div></>}
        <div className="group-label" style={{ padding: '6px 4px 0' }}>Setup</div>
        <div className="card list">
          <Row to="/settings/yours" icon={SlidersHorizontal} label="Your Tally" />
          <Row to="/settings/forwarding" icon={Mail} label="Email forwarding" extra={fwd.data && <span className={`pill ${fwd.data.status === 'active' ? 'ok' : 'warn'}`}>{fwd.data.status === 'active' ? 'On' : 'Off'}</span>} />
          <Row to="/settings" icon={Cog} label="Settings and privacy" />
        </div>
        <div className="card list">
          <button className="item" onClick={() => { signOut(); nav('/login'); }}><span className="tile-icon"><LogOut size={18} /></span><span className="grow">Log out</span></button>
        </div>
      </div>
    </div>
  );
}
