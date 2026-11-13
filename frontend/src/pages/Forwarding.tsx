import { useState } from 'react';
import { Check, ExternalLink, Lock, RefreshCw } from 'lucide-react';
import { api } from '../api/client';
import { refresh, useLoad } from '../lib/data';
import { relative } from '../lib/dates';
import { CopyButton, ErrorNote, PageHead, Sheet, Skeleton, useToast } from '../components/ui';

const BANK: Record<string, string> = { meezan: 'Meezan', nayapay: 'NayaPay', askari: 'Askari' };

export default function Forwarding() {
  const toast = useToast();
  const fwd = useLoad(api.forwarding);
  const filters = useLoad(api.forwardingFilters);
  const [bank, setBank] = useState<string | null>(null);
  const [confirmNew, setConfirmNew] = useState(false);
  const [error, setError] = useState<unknown>();
  const f = fwd.data;
  const banks = Object.keys(filters.data?.filters ?? {});
  const current = bank ?? banks[0];
  const status = f?.status ?? 'not_set';
  const step = status === 'active' ? 4 : status === 'awaiting_confirmation' ? 3 : 2;

  return (
    <div className="page" style={{ maxWidth: 640 }}>
      <PageHead back eyebrow="Settings" title="Email forwarding" />
      <ErrorNote error={fwd.error || filters.error || error} />
      {!f || !filters.data ? <Skeleton h={120} n={3} /> : (
        <div className="stack">
          {status === 'active' && (
            <div className="soft row"><Check size={18} /><span><b>Working.</b> <span className="small">Last alert {relative(f.last_alert_at)}{f.source ? ` from ${f.source}` : ''}.</span></span></div>
          )}

          <section className="card pad stack">
            <div className="row"><span className="step-num done"><Check size={15} /></span><b className="grow">Copy your Tally address</b><span className="pill ok">Done</span></div>
            <div className="copy-row"><code>{f.address}</code><CopyButton text={f.address} /></div>
            <p className="tiny muted" style={{ margin: 0 }}>Private to you. Only alerts forwarded from your own Gmail are accepted.</p>
          </section>

          <section className={`card pad stack step-card${step === 2 ? ' current' : ''}`}>
            <div className="row"><span className={`step-num${step > 2 ? ' done' : ''}`}>{step > 2 ? <Check size={15} /> : 2}</span><b className="grow">Add a Gmail filter</b></div>
            {banks.length === 0 ? (
              <p className="small muted" style={{ margin: 0 }}>Add a Meezan, NayaPay or Askari account first, then the filter for that bank appears here.</p>
            ) : (
              <>
                <div className="chips">
                  {banks.map((b) => <button key={b} className={`chip${current === b ? ' on' : ''}`} onClick={() => setBank(b)}>{BANK[b] ?? b}</button>)}
                </div>
                <div className="code-box">{filters.data.filters[current]?.query}</div>
                <CopyButton text={filters.data.filters[current]?.query ?? ''} label={`Copy ${BANK[current] ?? ''} filter`} />
                <ol className="small muted" style={{ margin: 0, paddingLeft: 18 }}>
                  {filters.data.steps.map((s) => <li key={s} style={{ marginBottom: 4 }}>{s}</li>)}
                </ol>
              </>
            )}
          </section>

          <section className={`card pad stack step-card${step === 3 ? ' current' : ''}`}>
            <div className="row">
              <span className={`step-num${step > 3 ? ' done' : ''}`}>{step > 3 ? <Check size={15} /> : 3}</span>
              <b className="grow">Confirm in Gmail</b>
              <span className={`pill ${status === 'active' ? 'ok' : status === 'awaiting_confirmation' ? 'warn' : ''}`}>
                {status === 'active' ? 'Done' : status === 'awaiting_confirmation' ? (f.confirmation_code ? 'Code ready' : 'Link ready') : 'Waiting'}
              </span>
            </div>
            {f.confirmation_url && f.confirmation_url.startsWith('https://mail.google.com/mail/vf-') && (
              <>
                <p className="small" style={{ margin: 0 }}>Gmail sent a confirmation link{f.source ? ` for ${f.source}` : ''}. Open it and click <b>Confirm</b> to start forwarding.</p>
                <a className="btn primary block" href={f.confirmation_url} target="_blank" rel="noopener noreferrer"><ExternalLink size={16} /> Confirm forwarding in Gmail</a>
              </>
            )}
            {f.confirmation_code ? (
              <>
                <p className="small" style={{ margin: 0 }}>Gmail sent a confirmation code{f.source ? ` for ${f.source}` : ''}. Enter it in Gmail → Settings → Forwarding:</p>
                <div className="copy-row"><code style={{ fontSize: 20, letterSpacing: '.08em' }}>{f.confirmation_code}</code><CopyButton text={f.confirmation_code} /></div>
              </>
            ) : !f.confirmation_url && (
              <p className="small muted" style={{ margin: 0 }}>
                {status === 'active' ? 'Forwarding is confirmed.' : 'When you add the address in Gmail, its confirmation shows up here within about 5 minutes.'}
              </p>
            )}
            {status !== 'active' && <button className="btn sm" onClick={() => refresh()}><RefreshCw size={15} /> Check again</button>}
          </section>

          <div className="soft row" style={{ alignItems: 'flex-start' }}>
            <Lock size={18} style={{ marginTop: 2 }} />
            <span><b>We never keep OTP or password emails</b><div className="small">They’re thrown away unread, before anything is saved. Tally never asks for your Gmail password.</div></span>
          </div>

          <button className="btn" onClick={() => setConfirmNew(true)}><RefreshCw size={16} /> Get a new address</button>
        </div>
      )}
      {confirmNew && (
        <Sheet title="Get a new address?" onClose={() => setConfirmNew(false)}>
          <div className="stack">
            <p className="muted" style={{ margin: 0 }}>The current address stops working right away. You’ll need to update the forwarding address in Gmail and confirm it again.</p>
            <button className="btn primary block" onClick={async () => {
              try { await api.regenerateForwarding(); refresh(); toast('New address ready'); } catch (e) { setError(e); }
              setConfirmNew(false);
            }}>Yes, new address</button>
            <button className="btn block" onClick={() => setConfirmNew(false)}>Cancel</button>
          </div>
        </Sheet>
      )}
    </div>
  );
}
