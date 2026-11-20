import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { api, auth } from '../api/client';
import { setCacheOwner } from './data';
import type { User } from '../api/types';

interface Session {
  user: User | null;
  ready: boolean;
  signIn: (token: string) => Promise<void>;
  signOut: () => void;
  setUser: (u: User) => void;
}

const Ctx = createContext<Session>(null as unknown as Session);
export const useSession = () => useContext(Ctx);

const USER = 'tally.user';
/** The signed-in user as last seen, so a refresh shows the app at once instead of waiting for /auth/me. */
export function savedUser(): User | null {
  if (!auth.token) return null;
  try { return JSON.parse(localStorage.getItem(USER) || 'null'); } catch { return null; }
}
function remember(u: User | null) {
  try { if (u) localStorage.setItem(USER, JSON.stringify(u)); else localStorage.removeItem(USER); } catch { /* private mode */ }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUserState] = useState<User | null>(savedUser);
  const [ready, setReady] = useState(() => !auth.token || savedUser() !== null);
  const setUser = useCallback((u: User | null) => { remember(u); setCacheOwner(u ? String(u.id) : null); setUserState(u); }, []);

  const signOut = useCallback(() => {
    auth.set(null);
    setUser(null);
  }, [setUser]);

  useEffect(() => {
    auth.onUnauthorized(() => setUser(null));
    if (!auth.token) { setReady(true); return; }
    // Shown from the saved copy already; this only checks the session is still good and picks up changes.
    api.me().then(setUser).catch((e) => { if (e?.status === 401) { auth.set(null); setUser(null); } }).finally(() => setReady(true));
  }, [setUser]);

  const signIn = useCallback(async (token: string) => {
    auth.set(token);
    setUser(await api.me());
  }, [setUser]);

  return <Ctx.Provider value={{ user, ready, signIn, signOut, setUser }}>{children}</Ctx.Provider>;
}
