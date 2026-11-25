import { useCallback, useEffect, useRef, useState } from 'react';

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
}

/*
 * Speed (NFR-PRF-04): data loaded under a key is kept in memory, so going back to a screen shows it at
 * once and reloads quietly. Keys listed in PERSIST are also kept on this device between visits, so the
 * app opens with the last numbers it showed and updates them a moment later. Cleared on sign-out.
 */
const PERSIST = new Set(['home']);
const STORE = 'tally.cache.v1';
const mem = new Map<string, unknown>();
let owner: string | null = null;

function disk(): Record<string, unknown> {
  try { const raw = JSON.parse(localStorage.getItem(STORE) || 'null'); return raw && raw.owner === owner ? raw.data : {}; } catch { return {}; }
}
function save(key: string, value: unknown) {
  mem.set(key, value);
  loadedAt.set(key, Date.now());
  if (!PERSIST.has(key) || !owner) return;
  try { localStorage.setItem(STORE, JSON.stringify({ owner, data: { ...disk(), [key]: value } })); } catch { /* full or private mode */ }
}
export function cached<T>(key: string): T | undefined {
  if (mem.has(key)) return mem.get(key) as T;
  const d = disk()[key] as T | undefined;
  if (d !== undefined) mem.set(key, d);
  return d;
}
/** Whose data the cache holds: set on sign-in, cleared on sign-out (a shared phone shows nothing). */
export function setCacheOwner(id: string | null) {
  if (id !== owner) { mem.clear(); loadedAt.clear(); inflight.clear(); }
  owner = id;
  if (id === null) { try { localStorage.removeItem(STORE); } catch { /* ignore */ } }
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
  const load = useCallback(() => {
    let alive = true;
    setLoading(true);
    (key ? shared(key, fnRef.current) : fnRef.current())
      .then((d) => { if (key) save(key, d); if (alive) { setData(d); setError(undefined); } })
      .catch((e) => { if (alive) setError(e); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (skip) { setLoading(false); return; }
    const at = key && fresh ? loadedAt.get(key) : undefined;
    let cancel = () => {};
    if (at !== undefined && Date.now() - at < fresh && mem.has(key!)) {
      setData(mem.get(key!) as T); setLoading(false);
    } else cancel = load();
    listeners.set(load, on);
    return () => { cancel(); listeners.delete(load); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, skip]);
  return { data, error, loading, reload: load };
}
