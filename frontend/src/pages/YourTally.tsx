import { useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CalendarClock, ChevronRight, HandCoins, Layers, ListChecks, Mail, Sparkles, Wallet, type LucideIcon } from 'lucide-react';
import { api } from '../api/client';
import type { Part } from '../api/types';
import { ConfirmSheet, ErrorNote, PageHead, Switch, useToast } from '../components/ui';
import { useLoad } from '../lib/data';
import { PART_NAME, toggled, useFeatures, useSaveParts } from '../lib/features';
import { useHome } from '../lib/home';
import { toPaisa } from '../lib/money';
import { useSession } from '../lib/session';

function PartRow({ icon: I, title, sub, control }: { icon: LucideIcon; title: string; sub: string; control: ReactNode }) {
  return (
    <div className="item">
      <span className="tile-icon"><I size={18} /></span>
      <span className="grow"><b>{title}</b><div className="small muted">{sub}</div></span>
      {control}
    </div>
  );
}

/** Which parts of Tally this person sees. Off means hidden, never deleted. */
export default function YourTally() {
  const { user, setUser } = useSession();
  const { parts, has } = useFeatures();
  const save = useSaveParts();
  const toast = useToast();
  const home = useHome();
  const ai = useLoad(api.assistantStatus, [], 'assistant-status');
  const [error, setError] = useState<unknown>();
  const [asking, setAsking] = useState<{ part: Part; title: string; body: string } | null>(null);
  if (!user) return null;

  const apply = async (part: Part, on: boolean) => {
    const before = [...parts];
    const next = toggled(parts, part, on);
    if (!next) { toast('Keep loans or your own money on'); return; }
    await save(next);
    toast(`${PART_NAME[part]} ${on ? 'on' : 'hidden'}`, { label: 'Undo', run: () => { save(before).catch(setError); } });
  };
  const flip = (part: Part, on: boolean) => {
    setError(undefined);
    if (!on && toggled(parts, part, false)) {
      // Say so when hiding a part means missing something that is happening now.
      const reading = has('bank') && home.data?.forwarding_status === 'active';
      const open = home.data && (toPaisa(home.data.loans.owed_to_me) > 0 || toPaisa(home.data.loans.i_owe) > 0);
      if (reading && (part === 'bank' || part === 'money')) {
        setAsking({ part, title: part === 'bank' ? 'Stop adding bank payments?' : 'Hide your own money?',
          body: 'New payments from your bank won’t be added while this is off. Everything already in Tally stays.' });
        return;
      }
      if (part === 'loans' && open) {
        setAsking({ part, title: 'Hide your loans?', body: 'You still have open loans. They stay saved, but you won’t see them or get reminders while this is off.' });
        return;
      }
    }
    apply(part, on).catch(setError);
  };
  const sw = (part: Part) => <Switch checked={has(part)} label={PART_NAME[part]} onChange={(v) => flip(part, v)} />;

  return (
    <div className="page your-tally">
      <PageHead back="/more" title="Your Tally" />
      <div className="stack" style={{ maxWidth: 640 }}>
        <p className="muted" style={{ margin: 0 }}>Keep only what you use. Turning something off hides it and deletes nothing.</p>
        <ErrorNote error={error} />
        <div className="card list">
          <PartRow icon={HandCoins} title="Loans" sub="Who owes who, with friends" control={sw('loans')} />
        </div>
        <div className="card list">
          <PartRow icon={Wallet} title="My own money" sub="Accounts, payments and spending" control={sw('money')} />
          {has('money') && <>
            <PartRow icon={Layers} title="Pots" sub="Money set aside for a purpose" control={sw('pots')} />
            <PartRow icon={CalendarClock} title="Bills and limits" sub="What’s due, and what’s left to spend" control={sw('plan')} />
            <PartRow icon={Mail} title="Bank alert emails" sub="Payments add themselves" control={sw('bank')} />
          </>}
        </div>
        {ai.data?.available && (
          <div className="card list">
            <PartRow icon={Sparkles} title="Ask Tally" sub="Talk or type instead of tapping" control={
              <Switch checked={user.llm_opt_in} label="Ask Tally" onChange={async (v) => { try { setUser(await api.updateMe({ llm_opt_in: v })); home.reload(); toast(`Ask Tally ${v ? 'on' : 'off'}`); } catch (e) { setError(e); } }} />} />
          </div>
        )}
        <Link to="/welcome?again=1" className="card item">
          <span className="tile-icon"><ListChecks size={18} /></span><span className="grow">Answer the questions again</span><ChevronRight size={18} className="muted" />
        </Link>
      </div>
      {asking && <ConfirmSheet title={asking.title} body={asking.body} action="Turn it off" onClose={() => setAsking(null)}
        onConfirm={async () => { await apply(asking.part, false); setAsking(null); }} />}
    </div>
  );
}

/** In place of a screen that belongs to a part this person turned off (an old bookmark or shared link). */
export function NotInYours({ part }: { part: Part }) {
  const { parts } = useFeatures();
  const save = useSaveParts();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  return (
    <div className="page">
      <div className="card empty" style={{ maxWidth: 520, margin: '72px auto 0' }}>
        <h1 style={{ fontSize: 22, margin: '0 0 6px' }}>{PART_NAME[part]} {part === 'money' ? 'is' : 'are'} off</h1>
        <p className="muted small" style={{ margin: '0 0 16px' }}>Not part of your Tally right now.</p>
        <ErrorNote error={error} />
        <div className="row" style={{ justifyContent: 'center' }}>
          <button className="btn" onClick={() => nav('/')}>Go home</button>
          <button className="btn primary" disabled={busy} onClick={async () => { setBusy(true); try { await save(toggled(parts, part, true)!); } catch (e) { setError(e); setBusy(false); } }}>Turn it on</button>
        </div>
      </div>
    </div>
  );
}
