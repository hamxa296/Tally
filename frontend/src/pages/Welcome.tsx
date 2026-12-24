import { useState } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowLeft, CalendarClock, Check, HandCoins, Layers, Mail, PencilLine, Wallet, X, type LucideIcon } from 'lucide-react';
import { api } from '../api/client';
import type { Part } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { ALL_PARTS, partsOf, tabsFor } from '../lib/features';
import { useSession } from '../lib/session';
import { ErrorNote, TallyMark, TallyProgress } from '../components/ui';

/** Where a friend's loan link was heading before sign-up (REQ-P2P-02, see Private in main.tsx). */
export function pendingPage(): string | null {
  try { return sessionStorage.getItem('tally.after'); } catch { return null; }
}

function Choice({ icon: I, title, sub, on, single, onClick }: { icon: LucideIcon; title: string; sub: string; on: boolean; single?: boolean; onClick: () => void }) {
  return (
    <button type="button" className={`choice${on ? ' on' : ''}`} role={single ? 'radio' : 'checkbox'} aria-checked={on} onClick={onClick}>
      <span className="choice-icon"><I size={21} /></span>
      <span className="grow"><b>{title}</b><span className="small muted">{sub}</span></span>
      <span className="choice-tick" aria-hidden>{on && <Check size={15} strokeWidth={3} />}</span>
    </button>
  );
}

/** Every tab any Tally can have, in order. The preview keeps them all mounted so they can slide in and out. */
const EVERY_TAB = (() => {
  const full = tabsFor(new Set(ALL_PARTS)), simple = tabsFor(new Set<Part>(['money']));
  return [...full.slice(0, 3), ...simple.filter((t) => !full.some((f) => f.to === t.to)), ...full.slice(3)];
})();

/** The person's own tab bar, taking shape where the real one will be as they answer. */
function BarPreview({ parts }: { parts: ReadonlySet<Part> }) {
  const tabs = tabsFor(parts);
  return (
    <div className={`tabbar preview${parts.size ? '' : ' bare'}`} aria-hidden style={{ ['--tabs' as string]: tabs.length }}>
      <span className="tab-lens" />
      {EVERY_TAB.map(({ to, label, icon: I }) => {
        const i = tabs.findIndex((t) => t.to === to);
        return <span key={to} className={`tab${i < 0 ? ' off' : ''}${i === 0 && parts.size ? ' active' : ''}`}><I size={21} /><span className="tab-label">{label}</span></span>;
      })}
    </div>
  );
}

type Step = 'want' | 'extras' | 'bank' | 'ask';

/**
 * A few short questions after sign-up decide which parts of Tally this person sees; the rest stays hidden.
 * Reached again from You, Your Tally with ?again=1, with the current answers filled in.
 */
export default function Welcome() {
  const { user, setUser } = useSession();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const again = params.get('again') === '1' && !!user?.setup_done;
  const ai = useLoad(api.assistantStatus, [], 'assistant-status');
  const [on, setOn] = useState<ReadonlySet<Part>>(() => (again ? partsOf(user) : new Set(pendingPage()?.startsWith('/pair/') ? ['loans'] : [])));
  const [bankSaid, setBankSaid] = useState(again && partsOf(user).has('money'));
  const [ask, setAsk] = useState<boolean | null>(again ? !!user?.llm_opt_in : null);
  const [at, setAt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  if (!user) return null;
  // Answered (just now, or on another phone): on to where they were going.
  if (user.setup_done !== false && !again) return <Navigate to={pendingPage() ?? '/'} replace />;

  const money = on.has('money');
  const steps: Step[] = ['want', ...(money ? ['extras', 'bank'] as const : []), ...(ai.data?.available ? ['ask'] as const : [])];
  const step = steps[Math.min(at, steps.length - 1)];
  const last = steps.indexOf(step) === steps.length - 1;
  const set = (p: Part, v: boolean) => setOn((cur) => {
    const next = new Set(cur);
    if (v) next.add(p); else next.delete(p);
    if (!next.has('money')) (['pots', 'plan', 'bank'] as const).forEach((x) => next.delete(x));
    return next;
  });
  const flip = (p: Part) => set(p, !on.has(p));
  const ready = step === 'want' ? on.size > 0 : step === 'bank' ? bankSaid : step === 'ask' ? ask !== null : true;

  async function save(features: Part[], llm: boolean | null) {
    setBusy(true); setError(undefined);
    try {
      setUser(await api.updateMe({ features, ...(llm === null ? {} : { llm_opt_in: llm }) }));
      refresh();
      if (again) nav('/', { replace: true });   // the first time, the redirect above does it
    } catch (e) { setError(e); setBusy(false); }
  }
  const next = () => (last ? void save(ALL_PARTS.filter((p) => on.has(p)), steps.includes('ask') ? ask : null) : setAt(at + 1));

  return (
    <div className="setup">
      <header className="setup-head">
        {at > 0 ? <button type="button" className="round-btn" aria-label="Back" onClick={() => setAt(at - 1)}><ArrowLeft size={19} /></button>
          : again ? <button type="button" className="round-btn" aria-label="Close" onClick={() => nav(-1)}><X size={19} /></button>
          : <span className="home-avatar" aria-hidden><TallyMark size={24} color="var(--cta)" /></span>}
        <span className="grow" />
        {steps.length > 1 && <span className="row" style={{ gap: 10 }} aria-label={`Question ${steps.indexOf(step) + 1} of ${steps.length}`}>
          <TallyProgress done={steps.indexOf(step) + 1} total={steps.length} /></span>}
      </header>

      <main className="setup-body" key={step}>
        {step === 'want' && <>
          <h1>What do you want Tally for?</h1>
          <p className="muted">Pick one or both. You only see what you pick, and you can change it later.</p>
          <div className="choices" role="group" aria-label="What do you want Tally for?">
            <Choice icon={HandCoins} title="Loans with friends" sub="Who owes who, and who paid back" on={on.has('loans')} onClick={() => flip('loans')} />
            <Choice icon={Wallet} title="My own money" sub="What I have and what I spend" on={money} onClick={() => flip('money')} />
          </div>
        </>}
        {step === 'extras' && <>
          <h1>Anything extra?</h1>
          <p className="muted">Skip these for a simpler Tally.</p>
          <div className="choices" role="group" aria-label="Anything extra?">
            <Choice icon={Layers} title="Pots" sub="Set money aside for food, fees or a trip" on={on.has('pots')} onClick={() => flip('pots')} />
            <Choice icon={CalendarClock} title="Bills and limits" sub="What’s due, and when to stop" on={on.has('plan')} onClick={() => flip('plan')} />
          </div>
        </>}
        {step === 'bank' && <>
          <h1>How should payments get in?</h1>
          <p className="muted">Tally never asks for your bank login.</p>
          <div className="choices" role="radiogroup" aria-label="How should payments get in?">
            <Choice single icon={Mail} title="From my bank’s emails" sub="Forward alerts, Tally adds them" on={bankSaid && on.has('bank')} onClick={() => { setBankSaid(true); set('bank', true); }} />
            <Choice single icon={PencilLine} title="I’ll add them myself" sub="Nothing to connect" on={bankSaid && !on.has('bank')} onClick={() => { setBankSaid(true); set('bank', false); }} />
          </div>
        </>}
        {step === 'ask' && <>
          <h1>Want Ask Tally?</h1>
          <p className="muted">Say “lent Ali 500 for lunch” and it’s done, with an undo.</p>
          <div className="choices" role="radiogroup" aria-label="Want Ask Tally?">
            <Choice single icon={Check} title="Yes, turn it on" sub="The AI gets your words, the names in your Tally and your totals. Never account numbers or emails." on={ask === true} onClick={() => setAsk(true)} />
            <Choice single icon={X} title="No thanks" sub="Nothing is sent to an AI" on={ask === false} onClick={() => setAsk(false)} />
          </div>
        </>}
      </main>

      <footer className="setup-foot">
        <ErrorNote error={error} />
        <button type="button" className="btn primary block" disabled={!ready || busy} onClick={next}>{busy ? 'Setting it up…' : last ? (again ? 'Save' : 'Open my Tally') : 'Continue'}</button>
        {at === 0 && !again && <button type="button" className="setup-all" disabled={busy} onClick={() => void save([...ALL_PARTS], null)}>Start with everything</button>}
      </footer>
      <BarPreview parts={on} />
    </div>
  );
}
