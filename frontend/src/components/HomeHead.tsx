import { useState, type ReactNode } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { api } from '../api/client';
import type { HomeData } from '../api/types';
import { refresh } from '../lib/data';
import { useSession } from '../lib/session';
import { AskTallySheet } from './AskTally';
import { ErrorNote, Sheet, TallyMark } from './ui';

/** The top of the front page: today's date and a greeting. Shared by Home and by Loans when it is the front page. */
export function HomeHead({ children }: { children?: ReactNode }) {
  const { user } = useSession();
  const h24 = Number(new Date().toLocaleString('en-GB', { hour: 'numeric', hour12: false, timeZone: 'Asia/Karachi' }));
  const part = h24 < 5 ? 'Evening' : h24 < 12 ? 'Morning' : h24 < 17 ? 'Afternoon' : 'Evening';
  const first = user?.full_name?.trim().split(/\s+/)[0];
  return (
    <header className="home-head">
      <span className="home-avatar" aria-hidden><TallyMark size={24} color="var(--cta)" /></span>
      <div className="grow">
        <div className="eyebrow-caps">{new Date().toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'Asia/Karachi' })}</div>
        <div className="home-hello">{first ? `${part}, ${first}` : `Good ${part.toLowerCase()}`}</div>
      </div>
      {children}
    </header>
  );
}

/** Whether the big amounts are blurred, remembered on this phone. */
export function useHidden() {
  const [hide, setHide] = useState(() => { try { return localStorage.getItem('tally.hide') === '1'; } catch { return false; } });
  const button = (
    <button className="bc-eye" aria-label={hide ? 'Show amounts' : 'Hide amounts'} aria-pressed={hide}
      onClick={() => setHide((v) => { try { localStorage.setItem('tally.hide', v ? '0' : '1'); } catch { /* private mode */ } return !v; })}>
      {hide ? <EyeOff size={16} /> : <Eye size={16} />}
    </button>
  );
  return { hide, button };
}

/** First tap on Ask Tally with AI help off: say what the AI sees, then turn it on (REQ-AI-01 opt-in). */
function AiOptInSheet({ onClose, onOn }: { onClose: () => void; onOn: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  return (
    <Sheet title="Turn on AI help?" onClose={onClose}>
      <div className="stack">
        <p style={{ margin: 0 }}>Say or type things like “paid 450 for lunch” or “put my last payment back in Review”, and Tally does it.</p>
        <p className="small muted" style={{ margin: 0 }}>The AI sees your words, the names of your accounts, pots and people, and your totals. It never sees account numbers or emails. You can undo what it does, and it asks first when something can’t be undone. You can turn this off any time in Settings.</p>
        <ErrorNote error={err} />
        <button className="btn primary" disabled={busy} onClick={async () => { setBusy(true); setErr(null); try { await onOn(); } catch (e) { setErr(e); setBusy(false); } }}>Turn on AI help</button>
        <button className="btn" onClick={onClose}>Not now</button>
      </div>
    </Sheet>
  );
}

/** Ask Tally from the front page: the chat, or the question about turning it on first. */
export function AskSheets({ home, voice, onClose }: { home: HomeData; voice?: boolean; onClose: () => void }) {
  const { user, setUser } = useSession();
  if (!user?.llm_opt_in) return <AiOptInSheet onClose={onClose} onOn={async () => { setUser(await api.updateMe({ llm_opt_in: true })); refresh('data'); }} />;
  return <AskTallySheet accounts={home.accounts} pots={home.pots} voice={voice} onClose={onClose} />;
}
