import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { api, auth } from '../api/client';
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

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  const signOut = useCallback(() => {
    auth.set(null);
    setUser(null);
  }, []);

  useEffect(() => {
    auth.onUnauthorized(() => setUser(null));
    if (!auth.token) { setReady(true); return; }
    api.me().then(setUser).catch(() => auth.set(null)).finally(() => setReady(true));
  }, []);

  const signIn = useCallback(async (token: string) => {
    auth.set(token);
    setUser(await api.me());
  }, []);

  return <Ctx.Provider value={{ user, ready, signIn, signOut, setUser }}>{children}</Ctx.Provider>;
}
