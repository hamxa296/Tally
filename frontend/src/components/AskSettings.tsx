import type { api } from '../api/client';
import type { User } from '../api/types';
import { canSpeak, unlockVoice } from '../lib/voice';
import { InfoTip, Switch } from './ui';

/** How Ask Tally behaves (REQ-AI-16, -17). Shown under AI help once that is on. */
export function AskSettings({ user, patch }: { user: User; patch: (p: Parameters<typeof api.updateMe>[0], msg: string) => void }) {
  return (
    <section className="card pad stack" aria-label="Ask Tally">
      {canSpeak() && (
        <div className="row">
          <span className="grow"><b>Reply out loud</b><div className="small muted">When you talk to Tally, it talks back</div></span>
          <Switch checked={!!user.ask_voice} label="Reply out loud"
            onChange={(v) => { if (v) unlockVoice(); patch({ ask_voice: v }, v ? 'Tally will talk back' : 'Replies in text only'); }} />
        </div>
      )}
      <div className="row">
        <span className="grow"><b>Ask me before every change</b><InfoTip>Off: when you clearly ask for something, Tally does it and gives you an Undo. It still asks first when something can’t be undone, takes money from a protected pot, changes more than 5 payments or shows up in a friend’s Tally.</InfoTip>
          <div className="small muted">Otherwise Tally does it and you can undo</div></span>
        <Switch checked={!!user.ask_first} label="Ask me before every change" onChange={(v) => patch({ ask_first: v }, 'Saved')} />
      </div>
    </section>
  );
}
