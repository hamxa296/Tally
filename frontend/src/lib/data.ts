import { useCallback, useEffect, useRef, useState } from 'react';

/** Any write calls refresh(); every mounted useLoad reloads, so totals never go stale. */
const listeners = new Set<() => void>();
export const refresh = () => listeners.forEach((fn) => fn());

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | undefined>();
  const [error, setError] = useState<Error | undefined>();
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const load = useCallback(() => {
    let alive = true;
    setLoading(true);
    fnRef.current()
      .then((d) => { if (alive) { setData(d); setError(undefined); } })
      .catch((e) => { if (alive) setError(e); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, []);
  useEffect(() => {
    const cancel = load();
    listeners.add(load);
    return () => { cancel(); listeners.delete(load); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading, reload: load };
}
