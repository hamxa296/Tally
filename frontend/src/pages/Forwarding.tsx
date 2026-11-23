import { useEffect, useState, type ReactNode } from 'react';
import { Check, Download, ExternalLink, Lock, RefreshCw, Smartphone } from 'lucide-react';
import { api } from '../api/client';
import { refresh, useLoad } from '../lib/data';
import { relative } from '../lib/dates';
import { CopyButton, ErrorNote, InfoTip, PageHead, Sheet, Skeleton, useToast } from '../components/ui';

const BANK: Record<string, string> = { meezan: 'Meezan', nayapay: 'NayaPay', askari: 'Askari' };
const GMAIL = 'https://mail.google.com/mail/u/0/';
const CONFIRMED_KEY = 'tally.fwd.confirmed';

const OUTCOME: Record<string, [string, 'ok' | 'warn' | '']> = {
  posted: ['Added', 'ok'],
  duplicate: ['Already in Tally', ''],
  review: ['Sent to Review', 'warn'],
  discarded: ['Not kept: looked like a code or password', ''],
  ignored: ['Not a transaction', ''],
  unsupported: ['Bank not supported yet', 'warn'],
  rejected_forwarder: ['Refused: forwarded from another Gmail', 'warn'],
  rejected_unverified: ["Refused: couldn't confirm it came from the bank", 'warn'],
};

/** The last emails that reached this address and what happened to each (REQ-ING-14). Content is never kept. */
function AlertLog() {
  const log = useLoad(api.forwardingLog);
  if (!log.data?.length) return null;
  return (
    <section className="card list" aria-label="Recent emails">
      <div className="item"><b className="grow">Recent emails</b><span className="tiny muted">last 30 days</span></div>
      {log.data.slice(0, 15).map((r, i) => {
        const [label, tone] = OUTCOME[r.outcome] ?? [r.outcome.replace(/_/g, ' '), ''];
        const bank = Object.keys(BANK).find((k) => r.sender.toLowerCase().includes(k));
        return (
          <div key={i} className="item">
            <span className="grow"><b>{bank ? BANK[bank] : r.sender}</b><div className="sub">{relative(r.received_at)}</div></span>
            <span className={`pill ${tone}`}>{label}</span>
          </div>
        );
      })}
    </section>
  );
}

function Step({ n, title, state, pill, keep, children }: { n: number; title: string; state: 'done' | 'current' | 'todo'; pill?: ReactNode; keep?: boolean; children?: ReactNode }) {
  return (
    <section className={`card pad stack step-card${state === 'current' ? ' current' : ''}`} aria-label={`Step ${n}: ${title}`} aria-current={state === 'current' ? 'step' : undefined}>
      <div className="row">
        <span className={`step-num${state === 'done' ? ' done' : ''}`}>{state === 'done' ? <Check size={15} /> : n}</span>
        <b className="grow">{title}</b>
        {state === 'done' ? <span className="pill ok">Done</span> : pill}
      </div>
      {(state === 'current' || keep) && children}
    </section>
  );
}

const Out = ({ href, children, primary }: { href: string; children: ReactNode; primary?: boolean }) => (
  <a className={`btn block${primary ? ' primary' : ''}`} href={href} target="_blank" rel="noopener noreferrer"><ExternalLink size={16} /> {children}</a>
);

export default function Forwarding() {
  const toast = useToast();
  const fwd = useLoad(api.forwarding);
  const filters = useLoad(api.forwardingFilters);
  const [confirmNew, setConfirmNew] = useState(false);
  const [error, setError] = useState<unknown>();
  const f = fwd.data;
  const status = f?.status ?? 'not_set';
  const [confirmed, setConfirmed] = useState(() => { try { return localStorage.getItem(CONFIRMED_KEY) === f?.address; } catch { return false; } });
  useEffect(() => { try { setConfirmed(localStorage.getItem(CONFIRMED_KEY) === f?.address); } catch { /* private mode */ } }, [f?.address]);
  // Tally hears from Gmail within seconds, so keep checking while setup is in progress.
  useEffect(() => {
    if (status === 'active') return;
    const t = setInterval(() => refresh(), 5000);
    return () => clearInterval(t);
  }, [status]);

  const banks = Object.keys(filters.data?.filters ?? {});
  const active = status === 'active';
  const current = active ? 4 : status === 'not_set' ? 1 : confirmed ? 3 : 2;
  const st = (n: number) => (active || n < current ? 'done' : n === current ? 'current' : 'todo') as 'done' | 'current' | 'todo';
  const markConfirmed = () => { try { localStorage.setItem(CONFIRMED_KEY, f!.address); } catch { /* private mode */ } setConfirmed(true); };
  const download = () => {
    const url = URL.createObjectURL(new Blob([filters.data!.import_xml], { type: 'application/xml' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: 'tally-gmail-filters.xml' });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast('Filter file downloaded');
  };

  return (
    <div className="page" style={{ maxWidth: 640 }}>
      <PageHead back eyebrow="Settings" title="Email forwarding" />
      <ErrorNote error={fwd.error || filters.error || error} />
      {!f || !filters.data ? <Skeleton h={120} n={3} /> : (
        <div className="stack">
          {active ? (
            <>
              <div className="soft row"><Check size={18} /><span><b>Working.</b> <span className="small">Last alert {relative(f.last_alert_at)}{f.source ? ` from ${f.source}` : ''}.</span></span></div>
              <AlertLog />
            </>
          ) : (
            <>
              <div className="row small muted" style={{ gap: 6 }}>
                <Smartphone size={16} style={{ flex: 'none' }} /> On a phone?
                <InfoTip>The Gmail app doesn’t have these settings. The buttons below open Gmail in your browser: choose Desktop site in the browser menu if the settings don’t appear.</InfoTip>
              </div>
            </>
          )}

          <Step n={1} title="Add your Tally address in Gmail" state={st(1)} keep={active}>
            <div className="copy-row"><code>{f.address}</code><CopyButton text={f.address} /></div>
            {!active && (
              <>
                <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
                  <li>Copy the address above.</li>
                  <li>Open Gmail’s forwarding settings and click <b>Add a forwarding address</b>.</li>
                  <li>Paste it, then <b>Next → Proceed → OK</b>. Leave “Disable forwarding” selected.</li>
                </ol>
                <Out href={`${GMAIL}#settings/fwdandpop`} primary={current === 1}>Open Gmail forwarding settings</Out>
                <details className="small">
                  <summary style={{ cursor: 'pointer', color: 'var(--primary)', fontWeight: 600 }}>No “Add a forwarding address” button?</summary>
                  <div className="stack" style={{ marginTop: 10 }}>
                    <p className="muted" style={{ margin: 0 }}>Some Gmail accounts only show a text box there, and Gmail rejects any address typed into it with “Invalid forwarding address”. Add it from a filter instead:</p>
                    <ol style={{ margin: 0, paddingLeft: 18 }}>
                      <li>Open a bank search (button below, or any bank in step 3), click the sliders icon in the search bar → <b>Create filter</b>.</li>
                      <li>Next to <b>Forward it to</b>, click <b>add forwarding address</b>, paste your Tally address, then <b>Next → Proceed → OK</b>.</li>
                      <li>Come back here for the code (step 2), then finish the filter.</li>
                    </ol>
                    {banks[0] && (
                      <a className="btn sm" href={`${GMAIL}#search/${encodeURIComponent(filters.data!.filters[banks[0]].query)}`} target="_blank" rel="noopener noreferrer"><ExternalLink size={14} /> Open a bank search in Gmail</a>
                    )}
                  </div>
                </details>
              </>
            )}
          </Step>

          <Step n={2} title="Confirm it’s you" state={st(2)} pill={<span className="pill warn">{f.confirmation_url || f.confirmation_code ? 'Ready' : 'Waiting for Gmail'}</span>}>
            {f.confirmation_url && f.confirmation_url.startsWith('https://mail.google.com/mail/vf-') ? (
              <>
                <p className="small" style={{ margin: 0 }}>Gmail asked Tally to confirm{f.source ? ` for ${f.source}` : ''}. Open the link, click <b>Confirm</b>, then come back.</p>
                <a className="btn primary block" href={f.confirmation_url} target="_blank" rel="noopener noreferrer" onClick={() => setTimeout(markConfirmed, 1500)}><ExternalLink size={16} /> Confirm forwarding in Gmail</a>
              </>
            ) : f.confirmation_code ? (
              <>
                <p className="small" style={{ margin: 0 }}>Enter this code in Gmail’s forwarding settings{f.source ? ` for ${f.source}` : ''}, then click Verify:</p>
                <div className="copy-row"><code style={{ fontSize: 20, letterSpacing: '.08em' }}>{f.confirmation_code}</code><CopyButton text={f.confirmation_code} /></div>
              </>
            ) : (
              <p className="small muted" style={{ margin: 0 }}>Expired. Click <b>Re-send email</b> in Gmail’s forwarding settings.</p>
            )}
            <button className="btn sm" onClick={markConfirmed}>I’ve confirmed it</button>
          </Step>

          <Step n={3} title="Turn on your bank alerts" state={st(3)} keep={!active} pill={current === 3 ? <span className="pill warn">Waiting for an alert</span> : undefined}>
            {!active && (
              <>
                <p className="small" style={{ margin: 0 }}>One file sets up {banks.map((b) => BANK[b] ?? b).join(', ')}.</p>
                <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
                  <li>Download the filter file.</li>
                  <li>Open Gmail’s filters and click <b>Import filters</b> at the bottom.</li>
                  <li><b>Choose file</b> → pick <code>tally-gmail-filters.xml</code> → <b>Open file</b> → <b>Create filters</b>.</li>
                </ol>
                <button className="btn primary block" onClick={download}><Download size={16} /> Download filter file</button>
                <Out href={`${GMAIL}#settings/filters`}>Open Gmail filters</Out>
                <details className="small">
                  <summary style={{ cursor: 'pointer', color: 'var(--primary)', fontWeight: 600 }}>Or create the filters by hand</summary>
                  <div className="stack" style={{ marginTop: 10 }}>
                    <p className="muted" style={{ margin: 0 }}>For each bank: open its search, click the sliders icon in the search bar → <b>Create filter</b> → tick <b>Forward it to</b> your Tally address → <b>Create filter</b>.</p>
                    {banks.map((b) => (
                      <div key={b} className="stack" style={{ gap: 6 }}>
                        <b>{BANK[b] ?? b}</b>
                        <div className="code-box">{filters.data!.filters[b].query}</div>
                        <div className="row wrap" style={{ gap: 8 }}>
                          <CopyButton text={filters.data!.filters[b].query} label={`Copy ${BANK[b] ?? b} filter`} />
                          <a className="btn sm" href={`${GMAIL}#search/${encodeURIComponent(filters.data!.filters[b].query)}`} target="_blank" rel="noopener noreferrer"><ExternalLink size={14} /> Open this search in Gmail</a>
                        </div>
                      </div>
                    ))}
                  </div>
                </details>
              </>
            )}
          </Step>

          <div className="soft row" style={{ alignItems: 'flex-start' }}>
            <Lock size={18} style={{ marginTop: 2 }} />
            <span className="small"><b>OTP and password emails are never kept</b><InfoTip>They’re thrown away unread, before anything is saved. Tally never asks for your Gmail password.</InfoTip></span>
          </div>

          <div className="row wrap" style={{ gap: 8 }}>
            {!active && <button className="btn grow" onClick={() => refresh()}><RefreshCw size={16} /> Check again</button>}
            <button className="btn grow" onClick={() => setConfirmNew(true)}><RefreshCw size={16} /> Get a new address</button>
          </div>
        </div>
      )}
      {confirmNew && (
        <Sheet title="Get a new address?" onClose={() => setConfirmNew(false)}>
          <div className="stack">
            <p className="muted" style={{ margin: 0 }}>The old one stops working, and you’ll set up Gmail again.</p>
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
