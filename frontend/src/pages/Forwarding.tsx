import { useEffect, useState, type ReactNode } from 'react';
import { Check, Download, ExternalLink, Lock, Plus, RefreshCw, Smartphone, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { ForwardingFilters, ForwardingSource } from '../api/types';
import { refresh, useLoad } from '../lib/data';
import { relative } from '../lib/dates';
import { CopyButton, ErrorNote, InfoTip, PageHead, Sheet, Skeleton, useToast } from '../components/ui';

const BANK: Record<string, string> = { meezan: 'Meezan', nayapay: 'NayaPay', askari: 'Askari', hbl: 'HBL', easypaisa: 'Easypaisa' };
const GMAIL = 'https://mail.google.com/mail/u/0/';
const CONFIRMED_KEY = 'tally.fwd.confirmed';

const OUTCOME: Record<string, [string, 'ok' | 'warn' | '']> = {
  posted: ['Added', 'ok'],
  duplicate: ['Already in Tally', ''],
  review: ['Sent to Review', 'warn'],
  discarded: ['Not kept: looked like a code or password', ''],
  ignored: ['Not a transaction', ''],
  unsupported: ['Bank not supported yet', 'warn'],
  paused: ['Skipped while bank alerts were off', ''],
  rejected_forwarder: ['Refused: from an inbox you haven’t approved', 'warn'],
  needs_approval: ['Waiting for your OK on this inbox', 'warn'],
  rejected_unverified: ["Refused: couldn't confirm it came from the bank", 'warn'],
};

/** The last emails that reached this address and what happened to each (REQ-ING-14). Content is never kept. */
function AlertLog() {
  const log = useLoad(api.forwardingLog, [], 'forwarding-log', { on: ['forwarding'] });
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

type Provider = 'gmail' | 'outlook' | 'icloud' | 'other';
const PROVIDERS: [Provider, string][] = [['gmail', 'Gmail'], ['outlook', 'Outlook'], ['icloud', 'iCloud'], ['other', 'Other']];
const PROVIDER_NAME: Record<string, string> = { gmail: 'Gmail', outlook: 'Outlook', icloud: 'iCloud Mail', other: 'Email' };
const SOURCE_STATUS: Record<string, [string, 'ok' | 'warn' | '']> = {
  active: ['Working', 'ok'], confirming: ['Waiting for Gmail', 'warn'], approval: ['Needs your OK', 'warn'], blocked: ['Blocked', ''],
};

/** Bank sender addresses and Gmail searches: always reachable, not only during setup. */
function BankFilters({ filters, provider, onDownload }: { filters: ForwardingFilters; provider: Provider; onDownload: () => void }) {
  const banks = Object.keys(filters.filters);
  if (provider !== 'gmail') {
    return (
      <div className="stack" style={{ gap: 6 }}>
        <p className="small muted" style={{ margin: 0 }}>Bank alert senders to use in your rule:</p>
        {banks.map((b) => (
          <div key={b} className="copy-row"><span className="small"><b>{BANK[b] ?? b}</b> <code>{filters.filters[b].from}</code></span><CopyButton text={filters.filters[b].from} /></div>
        ))}
      </div>
    );
  }
  return (
    <div className="stack">
      <p className="small" style={{ margin: 0 }}>One file sets up {banks.map((b) => BANK[b] ?? b).join(', ')}.</p>
      <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
        <li>Download the filter file.</li>
        <li>Open Gmail, click the gear icon → <b>See all settings</b> → <b>Filters and Blocked Addresses</b> → <b>Import filters</b> at the bottom.</li>
        <li><b>Choose file</b> → pick <code>tally-gmail-filters.xml</code> → <b>Open file</b> → <b>Create filters</b>.</li>
      </ol>
      <button className="btn primary block" onClick={onDownload}><Download size={16} /> Download filter file</button>
      <details className="small">
        <summary style={{ cursor: 'pointer', color: 'var(--primary)', fontWeight: 600 }}>Or create the filters by hand</summary>
        <div className="stack" style={{ marginTop: 10 }}>
          <p className="muted" style={{ margin: 0 }}>For each bank: open its search, click the sliders icon in the search bar → <b>Create filter</b> → tick <b>Forward it to</b> your Tally address → <b>Create filter</b>.</p>
          {banks.map((b) => (
            <div key={b} className="stack" style={{ gap: 6 }}>
              <b>{BANK[b] ?? b}</b>
              <div className="code-box">{filters.filters[b].query}</div>
              <div className="row wrap" style={{ gap: 8 }}>
                <CopyButton text={filters.filters[b].query} label={`Copy ${BANK[b] ?? b} filter`} />
                <a className="btn sm" href={`${GMAIL}#search/${encodeURIComponent(filters.filters[b].query)}`} target="_blank" rel="noopener noreferrer"><ExternalLink size={14} /> Open this search in Gmail</a>
              </div>
            </div>
          ))}
        </div>
      </details>
    </div>
  );
}

/** Outlook, iCloud and other inboxes: a redirect rule, then the user approves the inbox in Tally. */
function OtherProviderGuide({ provider, address, filters }: { provider: Exclude<Provider, 'gmail'>; address: string; filters: ForwardingFilters }) {
  const steps: Record<typeof provider, ReactNode> = {
    outlook: (
      <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
        <li>Open <b>outlook.live.com</b> in a browser (the Outlook phone app can’t make rules), click the gear icon → <b>Mail</b> → <b>Rules</b> → <b>Add new rule</b>.</li>
        <li>Name it <b>Tally</b>. Condition: <b>From</b>, and add each bank sender below.</li>
        <li>Action: <b>Redirect to</b> (not “Forward to”, which hides the bank as the sender), paste your Tally address, then <b>Save</b>.</li>
      </ol>
    ),
    icloud: (
      <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
        <li>Open <b>icloud.com/mail</b> in a browser, click the gear icon → <b>Settings</b> → <b>Rules</b> → <b>Add a rule</b>.</li>
        <li>If a message <b>is from</b> a bank sender below, then <b>Forward to an email address</b>: paste your Tally address. One rule per bank.</li>
        <li>Click <b>Done</b>.</li>
      </ol>
    ),
    other: (
      <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
        <li>In your email’s web settings, find <b>Rules</b> or <b>Filters</b>.</li>
        <li>Make a rule for each bank sender below that <b>redirects</b> (or forwards) the email to your Tally address.</li>
        <li>Work or university email may not allow forwarding outside it; your IT team decides that.</li>
      </ol>
    ),
  };
  return (
    <section className="card pad stack" aria-label={`Set up ${PROVIDER_NAME[provider]}`}>
      <div className="row"><b className="grow">Set up {PROVIDER_NAME[provider]}</b><span className="pill">Beta</span></div>
      <div className="copy-row"><code>{address}</code><CopyButton text={address} /></div>
      {steps[provider]}
      <BankFilters filters={filters} provider={provider} onDownload={() => {}} />
      <p className="small muted" style={{ margin: 0 }}>When the next bank alert arrives, Tally asks here whether the inbox is yours. Approve it and alerts after that are added on their own. The first one isn’t used, so add it by hand if you need it.</p>
    </section>
  );
}

function ApprovalCard({ src, onDone }: { src: ForwardingSource; onDone: (e?: unknown) => void }) {
  const act = async (fn: () => Promise<unknown>) => { try { await fn(); onDone(); } catch (e) { onDone(e); } };
  return (
    <section className="card pad stack step-card current" aria-label={`Approve ${src.address}`}>
      <b>Is {src.address} yours?</b>
      <p className="small muted" style={{ margin: 0 }}>This {PROVIDER_NAME[src.provider] ?? 'email'} inbox started forwarding to your Tally address. Nothing from it is used until you say it’s yours.</p>
      <div className="row wrap" style={{ gap: 8 }}>
        <button className="btn primary grow" onClick={() => act(() => api.approveForwardingSource(src.id))}><Check size={16} /> Yes, it’s mine</button>
        <button className="btn grow" onClick={() => act(() => api.blockForwardingSource(src.id))}>No, block it</button>
      </div>
    </section>
  );
}

export default function Forwarding() {
  const toast = useToast();
  const fwd = useLoad(api.forwarding, [], 'forwarding', { on: ['forwarding'] });
  const filters = useLoad(api.forwardingFilters, [], 'forwarding-filters', { on: ['forwarding'] });
  const [confirmNew, setConfirmNew] = useState(false);
  const [removing, setRemoving] = useState<ForwardingSource | null>(null);
  const [adding, setAdding] = useState(false);
  const [provider, setProvider] = useState<Provider>('gmail');
  const [error, setError] = useState<unknown>();
  const f = fwd.data;
  const sources = f?.sources ?? [];
  const pending = sources.find((s) => s.status === 'confirming');
  const approvals = sources.filter((s) => s.status === 'approval');
  const anyActive = sources.some((s) => s.status === 'active');
  const [confirmed, setConfirmed] = useState(() => { try { return localStorage.getItem(CONFIRMED_KEY) === `${f?.address}|${pending?.address}`; } catch { return false; } });
  useEffect(() => { try { setConfirmed(localStorage.getItem(CONFIRMED_KEY) === `${f?.address}|${pending?.address}`); } catch { /* private mode */ } }, [f?.address, pending?.address]);
  // Tally hears from Gmail within seconds, so keep checking while setup is in progress.
  const settingUp = !anyActive || adding || approvals.length > 0;
  useEffect(() => {
    if (!settingUp) return;
    const t = setInterval(() => refresh('forwarding'), 5000);
    return () => clearInterval(t);
  }, [settingUp]);

  const active = anyActive && !adding;
  const current = pending ? (confirmed ? 3 : 2) : 1;
  const st = (n: number) => (n < current ? 'done' : n === current ? 'current' : 'todo') as 'done' | 'current' | 'todo';
  const markConfirmed = () => { try { localStorage.setItem(CONFIRMED_KEY, `${f!.address}|${pending?.address}`); } catch { /* private mode */ } setConfirmed(true); };
  const download = () => {
    const url = URL.createObjectURL(new Blob([filters.data!.import_xml], { type: 'application/xml' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: 'tally-gmail-filters.xml' });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast('Filter file downloaded');
  };
  const done = (e?: unknown) => { if (e) setError(e); refresh('forwarding'); };

  return (
    <div className="page">
      <PageHead back eyebrow="Settings" title="Email forwarding" />
      <ErrorNote error={fwd.error || filters.error || error} />
      {!f || !filters.data ? <Skeleton h={120} n={3} /> : (
        <div className="stack">
          {approvals.map((s) => <ApprovalCard key={s.id} src={s} onDone={done} />)}

          {active ? (
            <>
              <div className="soft row"><Check size={18} /><span><b>Working.</b> <span className="small">Last alert {relative(f.last_alert_at)}.</span></span></div>
              <section className="card list" aria-label="Your inboxes">
                <div className="item"><b className="grow">Your inboxes</b><InfoTip>Every inbox here can forward bank alerts to your Tally address. Mail from any other inbox is refused.</InfoTip></div>
                {sources.filter((s) => s.status !== 'approval').map((s) => {
                  const [label, tone] = SOURCE_STATUS[s.status] ?? [s.status, ''];
                  return (
                    <div key={s.id} className="item">
                      <span className="grow" style={{ minWidth: 0 }}><b style={{ overflowWrap: 'anywhere' }}>{s.address}</b><div className="sub">{PROVIDER_NAME[s.provider] ?? s.provider}{s.last_alert_at ? ` · last alert ${relative(s.last_alert_at)}` : ''}</div></span>
                      <span className={`pill ${tone}`}>{label}</span>
                      <button className="btn sm" aria-label={`Remove ${s.address}`} onClick={() => setRemoving(s)}><Trash2 size={14} /></button>
                    </div>
                  );
                })}
                <div className="item"><button className="btn block" onClick={() => { setAdding(true); setProvider('gmail'); }}><Plus size={16} /> Add another inbox</button></div>
              </section>
              <section className="card pad stack" aria-label="Your Tally address">
                <b>Your Tally address</b>
                <div className="copy-row"><code>{f.address}</code><CopyButton text={f.address} /></div>
              </section>
              <details className="card pad">
                <summary style={{ cursor: 'pointer', fontWeight: 600 }}>Bank filters</summary>
                <div style={{ marginTop: 10 }}><BankFilters filters={filters.data} provider="gmail" onDownload={download} /></div>
              </details>
              <AlertLog />
            </>
          ) : (
            <>
              {adding && (
                <div className="row"><b className="grow">Add another inbox</b><button className="btn sm" onClick={() => setAdding(false)}>Done</button></div>
              )}
              <div className="seg" role="tablist" aria-label="Your email">
                {PROVIDERS.map(([v, label]) => (
                  <button key={v} role="tab" aria-selected={provider === v} className={provider === v ? 'on' : ''} onClick={() => setProvider(v)}>{label}</button>
                ))}
              </div>
              {provider !== 'gmail' ? (
                <OtherProviderGuide provider={provider} address={f.address} filters={filters.data} />
              ) : (
                <>
                  <div className="row small muted" style={{ gap: 6 }}>
                    <Smartphone size={16} style={{ flex: 'none' }} /> On a phone?
                    <InfoTip>The Gmail app doesn’t have these settings. Open Gmail in your browser and choose Desktop site in the browser menu if the settings don’t appear.</InfoTip>
                  </div>

                  <Step n={1} title="Add your Tally address in Gmail" state={st(1)}>
                    <div className="copy-row"><code>{f.address}</code><CopyButton text={f.address} /></div>
                    <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
                      <li>Copy the address above.</li>
                      <li>Open Gmail, click the gear icon → <b>See all settings</b> → <b>Forwarding and POP/IMAP</b>.</li>
                      <li>Click <b>Add a forwarding address</b>, paste it, then <b>Next → Proceed → OK</b>. Leave “Disable forwarding” selected.</li>
                    </ol>
                    {/* Not a #settings/fwdandpop deep link: opened cold, Gmail renders that tab without the
                        "Add a forwarding address" button (only a text box that rejects unverified addresses). */}
                    <Out href={`${GMAIL}#inbox`} primary={current === 1}>Open Gmail</Out>
                  </Step>

                  <Step n={2} title="Confirm it’s you" state={st(2)} pill={<span className="pill warn">{pending?.confirmation_url || pending?.confirmation_code ? 'Ready' : 'Waiting for Gmail'}</span>}>
                    {pending?.confirmation_url && pending.confirmation_url.startsWith('https://mail.google.com/mail/vf-') ? (
                      <>
                        <p className="small" style={{ margin: 0 }}>Gmail asked Tally to confirm for {pending.address}. Open the link, click <b>Confirm</b>, then come back.</p>
                        <a className="btn primary block" href={pending.confirmation_url} target="_blank" rel="noopener noreferrer" onClick={() => setTimeout(markConfirmed, 1500)}><ExternalLink size={16} /> Confirm forwarding in Gmail</a>
                      </>
                    ) : pending?.confirmation_code ? (
                      <>
                        <p className="small" style={{ margin: 0 }}>Enter this code in Gmail’s forwarding settings for {pending.address}, then click Verify:</p>
                        <div className="copy-row"><code style={{ fontSize: 20, letterSpacing: '.08em' }}>{pending.confirmation_code}</code><CopyButton text={pending.confirmation_code} /></div>
                      </>
                    ) : (
                      <p className="small muted" style={{ margin: 0 }}>Expired. Click <b>Re-send email</b> in Gmail’s forwarding settings.</p>
                    )}
                    <button className="btn sm" onClick={markConfirmed}>I’ve confirmed it</button>
                  </Step>

                  <Step n={3} title="Turn on your bank alerts" state={st(3)} pill={current === 3 ? <span className="pill warn">Waiting for an alert</span> : undefined}>
                    <BankFilters filters={filters.data} provider="gmail" onDownload={download} />
                  </Step>
                </>
              )}
            </>
          )}

          <div className="soft row" style={{ alignItems: 'flex-start' }}>
            <Lock size={18} style={{ marginTop: 2 }} />
            <span className="small"><b>OTP and password emails are never kept</b><InfoTip>They’re thrown away unread, before anything is saved. Tally never asks for your email password.</InfoTip></span>
          </div>

          <div className="row wrap" style={{ gap: 8 }}>
            {settingUp && <button className="btn grow" onClick={() => refresh('forwarding')}><RefreshCw size={16} /> Check again</button>}
            <button className="btn grow" onClick={() => setConfirmNew(true)}><RefreshCw size={16} /> Get a new address</button>
          </div>
        </div>
      )}
      {removing && (
        <Sheet title="Remove this inbox?" onClose={() => setRemoving(null)}>
          <div className="stack">
            <p className="muted" style={{ margin: 0 }}>{removing.address} stops adding alerts. If it keeps forwarding, Tally asks you again before using anything from it. To stop it completely, also remove the forwarding rule in that inbox.</p>
            <button className="btn primary block" onClick={async () => {
              try { await api.removeForwardingSource(removing.id); refresh('forwarding'); toast('Inbox removed'); } catch (e) { setError(e); }
              setRemoving(null);
            }}>Remove</button>
            <button className="btn block" onClick={() => setRemoving(null)}>Cancel</button>
          </div>
        </Sheet>
      )}
      {confirmNew && (
        <Sheet title="Get a new address?" onClose={() => setConfirmNew(false)}>
          <div className="stack">
            <p className="muted" style={{ margin: 0 }}>The old one stops working, and you’ll set up every inbox again.</p>
            <button className="btn primary block" onClick={async () => {
              try { await api.regenerateForwarding(); refresh('forwarding'); toast('New address ready'); } catch (e) { setError(e); }
              setConfirmNew(false);
            }}>Yes, new address</button>
            <button className="btn block" onClick={() => setConfirmNew(false)}>Cancel</button>
          </div>
        </Sheet>
      )}
    </div>
  );
}
