import { useCallback, useEffect, useRef, useState } from 'react';

/** Any write calls refresh(); every mounted useLoad reloads, so totals never go stale. */
const listeners = new Set<() => void>();
export const refresh = () => listeners.forEach((fn) => fn());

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
  if (id !== owner) mem.clear();
  owner = id;
  if (id === null) { try { localStorage.removeItem(STORE); } catch { /* ignore */ } }
}

/** A request already started before React rendered (see main.tsx), picked up by the first useLoad. */
const early = new Map<string, Promise<unknown>>();
export function prefetch<T>(key: string, fn: () => Promise<T>) { early.set(key, fn()); }

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = [], key?: string) {
  const [data, setData] = useState<T | undefined>(() => (key ? cached<T>(key) : undefined));
  const [error, setError] = useState<Error | undefined>();
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const load = useCallback(() => {
    let alive = true;
    setLoading(true);
    const head = key ? early.get(key) as Promise<T> | undefined : undefined;
    if (key) early.delete(key);
    (head ?? fnRef.current())
      .then((d) => { if (key) save(key, d); if (alive) { setData(d); setError(undefined); } })
      .catch((e) => { if (alive) setError(e); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    const cancel = load();
    listeners.add(load);
    return () => { cancel(); listeners.delete(load); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading, reload: load };
}
