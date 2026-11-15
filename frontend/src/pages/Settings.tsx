import { useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeftRight, CalendarClock, Check, ChevronRight, CircleHelp, HandCoins, LineChart, LogOut, Mail, Minus, Settings as Cog, Sparkles, Trash2, Wand2 } from 'lucide-react';
import { api } from '../api/client';
import { useLoad } from '../lib/data';
import { useSession } from '../lib/session';
import { Avatar, ErrorNote, PageHead, Sheet, Switch, useToast } from '../components/ui';
import { startTour } from '../components/Tour';

function DeleteSheet({ onClose }: { onClose: () => void }) {
  const { signOut } = useSession();
  const [text, setText] = useState('');
  const [error, setError] = useState<unknown>();
  return (
    <Sheet title="Delete my data" onClose={onClose}>
      <div className="stack">
        <p className="muted" style={{ margin: 0 }}>This permanently deletes your account, accounts, pots and every transaction. It cannot be undone.</p>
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
  const { user, setUser, signOut } = useSession();
  const toast = useToast();
  const fwd = useLoad(api.forwarding);
  const [name, setName] = useState(user?.full_name ?? '');
  const [del, setDel] = useState(false);
  const [error, setError] = useState<unknown>();
  if (!user) return null;
  const fwdOn = fwd.data?.status === 'active';

  const patch = async (p: Parameters<typeof api.updateMe>[0], msg: string) => {
    try { setUser(await api.updateMe(p)); toast(msg); } catch (e) { setError(e); }
  };

  return (
    <div className="page">
      <PageHead back="/more" eyebrow="Account and privacy" title="Settings" />
      <ErrorNote error={error} />
      <div className="split">
        <div className="stack">
          <Link to="/settings/forwarding" className="card pad row">
            <span className="tile-icon"><Mail size={19} /></span>
            <span className="grow"><b>Email forwarding</b><div className="small muted">Bank alerts reach Tally on their own</div></span>
            <span className={`pill ${fwdOn ? 'ok' : 'warn'}`}>{fwdOn ? 'Working' : fwd.data?.status === 'awaiting_confirmation' ? 'Confirm in Gmail' : 'Set up'}</span>
            <ChevronRight size={18} className="muted" />
          </Link>

          <section className="card pad row" style={{ alignItems: 'flex-start' }}>
            <span className="tile-icon"><Sparkles size={19} /></span>
            <span className="grow"><b>AI suggestions</b>
              <div className="small muted">Tally already suggests pots from your own history, on its own servers. Turn this on to also let an AI model help with new merchants. It gets only the amount, merchant and date, never account numbers, and you still confirm every one.</div></span>
            <Switch checked={user.llm_opt_in} label="AI suggestions" onChange={(v) => patch({ llm_opt_in: v }, v ? 'AI suggestions on' : 'AI suggestions off')} />
          </section>

          <section className="card pad stack">
            <b>Your name, as your bank shows it</b>
            <p className="small muted" style={{ margin: 0 }}>Used to recognise transfers between your own accounts.</p>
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
            {['Amounts, dates and merchants', 'Last 4 to 6 digits of accounts', 'Your pots, rules and notes'].map((x) => (
              <div key={x} className="row small" style={{ gap: 8 }}><Check size={15} style={{ color: 'var(--primary)' }} />{x}</div>))}
            <b style={{ marginTop: 10 }}>Never kept</b>
            {['OTP codes and passwords', 'Full account or card numbers', 'Your bank login'].map((x) => (
              <div key={x} className="row small" style={{ gap: 8 }}><Minus size={15} style={{ color: 'var(--danger)' }} />{x}</div>))}
            {user.security_discards > 0 && (
              <p className="tiny muted" style={{ margin: '8px 0 0' }}>{user.security_discards} email{user.security_discards === 1 ? '' : 's'} that looked like a code or password {user.security_discards === 1 ? 'was' : 'were'} thrown away unread.</p>
            )}
          </section>
          <section className="card pad stack">
            <b>Delete my data</b>
            <p className="small muted" style={{ margin: 0 }}>Removes everything. This cannot be undone.</p>
            <div className="row">
              <button className="btn sm danger" onClick={() => setDel(true)}><Trash2 size={15} /> Delete my data</button>
              <span className="grow" />
              <button className="btn sm" onClick={signOut}><LogOut size={15} /> Log out</button>
            </div>
          </section>
          <section className="card pad row" data-tour="replay">
            <span className="grow"><b>Tour of the app</b><div className="small muted">See what every part of Tally does.</div></span>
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
  const { user, signOut } = useSession();
  const nav = useNavigate();
  const fwd = useLoad(api.forwarding);
  const rules = useLoad(api.rules);
  const Row = ({ to, icon: I, label, extra }: { to: string; icon: typeof Mail; label: string; extra?: ReactNode }) => (
    <Link to={to} className="item"><span className="tile-icon" style={{ background: 'var(--bg)', color: 'var(--ink)' }}><I size={18} /></span><span className="grow">{label}</span>{extra}<ChevronRight size={18} className="muted" /></Link>
  );
  return (
    <div className="page">
      <PageHead title="More" />
      <div className="stack">
        <Link to="/settings" className="card item">
          <Avatar name={user?.full_name || user?.email} light />
          <span className="grow ellipsis"><b>{user?.full_name || 'You'}</b><div className="sub ellipsis">{user?.email}</div></span>
          <ChevronRight size={18} className="muted" />
        </Link>
        <div className="group-label" style={{ padding: '6px 4px 0' }}>Money</div>
        <div className="card list">
          <Row to="/transactions" icon={ArrowLeftRight} label="Transactions" />
          <Row to="/rules" icon={Wand2} label="Rules" extra={rules.data?.length ? <span className="pill">{rules.data.length} rule{rules.data.length === 1 ? '' : 's'}</span> : undefined} />
          <Row to="/summaries" icon={LineChart} label="Summaries" />
          <Row to="/plan" icon={CalendarClock} label="Bills & limits" />
          <Row to="/loans" icon={HandCoins} label="Loans" />
          <Row to="/afford" icon={CircleHelp} label="Can I afford it?" />
        </div>
        <div className="group-label" style={{ padding: '6px 4px 0' }}>Setup</div>
        <div className="card list">
          <Row to="/settings/forwarding" icon={Mail} label="Email forwarding" extra={<span className={`pill ${fwd.data?.status === 'active' ? 'ok' : 'warn'}`}>{fwd.data?.status === 'active' ? 'On' : 'Off'}</span>} />
          <Row to="/settings" icon={Cog} label="Settings and privacy" />
        </div>
        <div className="card list">
          <button className="item" onClick={() => { signOut(); nav('/login'); }}><span className="tile-icon" style={{ background: 'var(--bg)', color: 'var(--ink)' }}><LogOut size={18} /></span><span className="grow">Log out</span></button>
        </div>
      </div>
    </div>
  );
}
