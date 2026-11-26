import { useCallback, useEffect, useRef, useState } from 'react';
import { isNetworkError, onReconnect } from './net';

/*
 * Any write calls refresh() so totals never go stale. Each useLoad says which topics it shows (`on`,
 * 'data' unless told otherwise), and a write names the topics it changed, so only those lists reload:
 * renaming a label doesn't reload transactions, and sorting a payment doesn't reload every label chip.
 * refresh() with no topic reloads everything, for writes whose reach isn't known.
 */
export type Topic = 'data' | 'labels' | 'settings' | 'forwarding';
const listeners = new Map<() => void, readonly Topic[]>();
/** Bumped by every refresh, so a request that started before the write is never reused after it. */
let gen = 0;
/** When each key was last loaded and which topics it belongs to, for skipping a reload on mount. */
const loadedAt = new Map<string, number>();
const keyTopics = new Map<string, readonly Topic[]>();
export function refresh(...topics: Topic[]) {
  const hit = (on: readonly Topic[]) => !topics.length || on.some((t) => topics.includes(t));
  gen++;
  keyTopics.forEach((on, key) => { if (hit(on)) loadedAt.delete(key); });
  listeners.forEach((on, fn) => { if (hit(on)) fn(); });
  // No separate call for the bell: Layout's GET /home is on 'data' and carries the unread count, which the
  // server works out after clearing any to-do this change finished (a payment sorted, a bill paid).
}

// When the connection comes back, reload whatever is on screen.
onReconnect(() => refresh());

/*
 * Speed (NFR-PRF-04): data loaded under a key is kept in memory, so going back to a screen shows it at
 * once and reloads quietly, and on this device between visits, so the app opens with the last numbers it
 * showed (even with no signal) and updates them a moment later: stale-while-revalidate. One storage
 * entry per key, so saving the transactions list doesn't rewrite Home. Cleared on sign-out, and only
 * ever shown to the account that saved it (a shared phone shows nothing).
 */
const PREFIX = 'tally.c2.';
const OWNER = 'tally.c2:owner';
const LEGACY = 'tally.cache.v1';
/** Lists that are too big or too short-lived to be worth keeping on the device. */
const MEMORY_ONLY = new Set<string>([]);
const mem = new Map<string, unknown>();
let owner: string | null = null;

function storedKeys(): string[] {
  const out: string[] = [];
  try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k?.startsWith(PREFIX)) out.push(k); } } catch { /* blocked */ }
  return out;
}
function wipeDisk() {
  try { storedKeys().forEach((k) => localStorage.removeItem(k)); localStorage.removeItem(OWNER); localStorage.removeItem(LEGACY); } catch { /* ignore */ }
}
function fromDisk<T>(key: string): T | undefined {
  if (!owner) return undefined;
  try {
    if (localStorage.getItem(OWNER) !== owner) return undefined;
    const raw = localStorage.getItem(PREFIX + key);
    return raw === null ? undefined : (JSON.parse(raw) as T);
  } catch { return undefined; }
}
function toDisk(key: string, value: unknown) {
  if (!owner || MEMORY_ONLY.has(key)) return;
  try {
    if (localStorage.getItem(OWNER) !== owner) { wipeDisk(); localStorage.setItem(OWNER, owner); }
    localStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // Full: drop the other saved lists and try once more; the app still works without them.
    try { storedKeys().filter((k) => k !== PREFIX + 'home').forEach((k) => localStorage.removeItem(k)); localStorage.setItem(PREFIX + key, JSON.stringify(value)); } catch { /* private mode */ }
  }
}
function save(key: string, value: unknown) {
  mem.set(key, value);
  loadedAt.set(key, Date.now());
  // Off the critical path: the screen updates first, the copy for next time is written when the phone is idle.
  const idle = (window as Window & { requestIdleCallback?: (f: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
  if (idle) idle(() => toDisk(key, value), { timeout: 1500 }); else toDisk(key, value);
}
export function cached<T>(key: string): T | undefined {
  if (mem.has(key)) return mem.get(key) as T;
  const d = fromDisk<T>(key);
  if (d !== undefined) mem.set(key, d);
  return d;
}
/** Whose data the cache holds: set on sign-in, cleared on sign-out (a shared phone shows nothing). */
export function setCacheOwner(id: string | null) {
  if (id !== owner) { mem.clear(); loadedAt.clear(); inflight.clear(); }
  owner = id;
  try { localStorage.removeItem(LEGACY); } catch { /* ignore */ }
  if (id === null) wipeDisk();
}

/** A request already started before React rendered (see main.tsx), picked up by the first useLoad. */
const early = new Map<string, Promise<unknown>>();
export function prefetch<T>(key: string, fn: () => Promise<T>) { early.set(key, fn()); }
/** Put data another request already returned under its own key (e.g. the labels inside /home). */
export const seed = (key: string, value: unknown) => save(key, value);

/** One request per key at a time: twenty label chips mounting together share a single GET. */
const inflight = new Map<string, { gen: number; p: Promise<unknown> }>();
function shared<T>(key: string, fn: () => Promise<T>): Promise<T> {
  const cur = inflight.get(key);
  if (cur && cur.gen === gen) return cur.p as Promise<T>;
  const head = early.get(key) as Promise<T> | undefined;
  early.delete(key);
  const p = head ?? fn();
  const entry = { gen, p };
  inflight.set(key, entry);
  const done = () => { if (inflight.get(key) === entry) inflight.delete(key); };
  p.then(done, done);
  return p;
}

export interface LoadOptions {
  /** Topics this list shows; refresh() of any of them reloads it. Default ['data']. */
  on?: readonly Topic[];
  /** Don't load at all (the caller already has the data). */
  skip?: boolean;
  /** With a key: on mount, reuse data loaded this many ms ago instead of asking again. */
  fresh?: number;
}

const DATA: readonly Topic[] = ['data'];

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = [], key?: string, opts: LoadOptions = {}) {
  const on = opts.on ?? DATA;
  const skip = !!opts.skip;
  const fresh = opts.fresh ?? 0;
  if (key) keyTopics.set(key, on);
  const [data, setData] = useState<T | undefined>(() => (key ? cached<T>(key) : undefined));
  const [error, setError] = useState<Error | undefined>();
  const [loading, setLoading] = useState(!skip);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const keyRef = useRef(key);
  keyRef.current = key;
  const load = useCallback(() => {
    let alive = true;
    const k = keyRef.current;
    setLoading(true);
    (k ? shared(k, fnRef.current) : fnRef.current())
      .then((d) => { if (k) save(k, d); if (alive) { setData(d); setError(undefined); } })
      .catch((e) => { if (alive) setError(e); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (skip) { setLoading(false); return; }
    // A key that changed with the deps (another month's report): show what was saved for it while it loads.
    if (key) { const c = cached<T>(key); if (c !== undefined) setData(c); }
    const at = key && fresh ? loadedAt.get(key) : undefined;
    let cancel = () => {};
    if (at !== undefined && Date.now() - at < fresh && mem.has(key!)) {
      setData(mem.get(key!) as T); setLoading(false);
    } else cancel = load();
    listeners.set(load, on);
    return () => { cancel(); listeners.delete(load); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, skip]);
  // With something already on screen, "couldn't reach the server" isn't an error to show on every card:
  // the saved numbers stay, the connection status says what's going on, and it reloads once it's back.
  const shown = error && data !== undefined && isNetworkError(error) ? undefined : error;
  return { data, error: shown, loading, reload: load, stale: !!error && data !== undefined };
}
