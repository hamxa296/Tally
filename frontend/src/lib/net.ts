import { useSyncExternalStore } from 'react';

/*
 * How well Tally can reach its server right now, so the app says so instead of leaving a blank screen
 * for the user to puzzle over. Fed by every API request (api/client.ts) and the browser's online events.
 *
 *   ok           nothing to say
 *   slow         a request has been out for a few seconds, or the phone reports a 2G-class link
 *   reconnecting the last request couldn't reach the server; Tally retries on its own, backing off
 *   offline      the phone itself says it has no connection
 *   back         just recovered: shown for a moment, then ok
 */
export type NetState = 'ok' | 'slow' | 'reconnecting' | 'offline' | 'back';

const SLOW_MS = 3500;
let state: NetState = typeof navigator !== 'undefined' && navigator.onLine === false ? 'offline' : 'ok';
let failing = false;
let pending = 0;
let slowTimer = 0;
let backTimer = 0;
let retryTimer = 0;
let retryDelay = 2000;
let probe: () => Promise<boolean> = async () => true;
const subs = new Set<() => void>();
const recovered = new Set<() => void>();

function set(next: NetState) {
  if (next === state) return;
  const wasDown = state === 'offline' || state === 'reconnecting';
  window.clearTimeout(backTimer);
  if (wasDown && next === 'ok') {
    state = 'back';
    backTimer = window.setTimeout(() => { if (state === 'back') { state = 'ok'; subs.forEach((f) => f()); } }, 1800);
    recovered.forEach((f) => f());
  } else state = next;
  subs.forEach((f) => f());
}

function weakLink() {
  const c = (navigator as Navigator & { connection?: { effectiveType?: string; saveData?: boolean } }).connection;
  return !!c && (c.effectiveType === 'slow-2g' || c.effectiveType === '2g');
}

function settle() {
  if (navigator.onLine === false) return set('offline');
  if (failing) return set('reconnecting');
  if (pending > 0 && (Date.now() - oldest > SLOW_MS || weakLink())) return set('slow');
  set(state === 'back' ? 'back' : 'ok');
}

let oldest = 0;
const started: number[] = [];

/** Called by the API client around every request. Returns the function to call when it ends. */
export function track(): (reached: boolean) => void {
  pending++;
  started.push(Date.now());
  oldest = started[0];
  window.clearTimeout(slowTimer);
  slowTimer = window.setTimeout(settle, SLOW_MS + 50);
  if (weakLink()) settle();
  let done = false;
  const at = started[started.length - 1];
  return (reached) => {
    if (done) return;
    done = true;
    pending--;
    started.splice(started.indexOf(at), 1);
    oldest = started[0] ?? 0;
    if (reached) { failing = false; retryDelay = 2000; window.clearTimeout(retryTimer); }
    else if (navigator.onLine !== false) { failing = true; scheduleRetry(); }
    if (pending > 0) { window.clearTimeout(slowTimer); slowTimer = window.setTimeout(settle, Math.max(50, oldest + SLOW_MS - Date.now() + 50)); }
    settle();
  };
}

/** While the server can't be reached, ask it again now and then (2 s, 4 s, 8 s ... at most 20 s apart). */
function scheduleRetry() {
  window.clearTimeout(retryTimer);
  retryTimer = window.setTimeout(async () => {
    if (!failing || navigator.onLine === false) return;
    const ok = await probe().catch(() => false);
    if (ok) { failing = false; retryDelay = 2000; settle(); }
    else { retryDelay = Math.min(retryDelay * 2, 20_000); scheduleRetry(); }
  }, retryDelay);
}

/** Start listening. `check` asks the server if it's there (a cheap GET /health). */
export function startNet(check: () => Promise<boolean>) {
  probe = check;
  window.addEventListener('offline', () => { failing = false; settle(); });
  window.addEventListener('online', () => {
    // The phone says it's back; make sure Tally's server agrees before saying so.
    void probe().then((ok) => { failing = !ok; if (!ok) scheduleRetry(); settle(); }).catch(() => { failing = true; scheduleRetry(); settle(); });
  });
  // Coming back to the app after a while: try straight away rather than waiting out the back-off.
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && failing) { retryDelay = 2000; scheduleRetry(); }
  });
}

/** Run `fn` whenever the connection comes back after being down (to reload what's on screen). */
export function onReconnect(fn: () => void) { recovered.add(fn); return () => { recovered.delete(fn); }; }

export const netState = () => state;
const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; };
export const useNet = () => useSyncExternalStore(subscribe, netState, netState);

/** True when an error only means "couldn't reach the server" (no answer, or no answer in time). */
export const isNetworkError = (e: unknown) => (e as { status?: number } | null)?.status === 0;
