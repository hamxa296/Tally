/**
 * Theme manager: light / dark mode.
 *
 * Priority (highest wins):
 *   1. User's saved preference in localStorage (keyed by user ID so each
 *      account remembers its own choice).
 *   2. Generic saved preference (before sign-in or for unregistered visitors).
 *   3. OS / browser media preference (prefers-color-scheme).
 *
 * The <html data-theme="…"> attribute is set synchronously from a tiny inline
 * script in index.html, so there is never a flash of the wrong theme on load.
 * This module just keeps React state in sync and handles explicit toggles.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react';

export type Theme = 'light' | 'dark';

const GENERIC_KEY = 'tally.theme';
const userKey = (id: string) => `tally.theme.${id}`;

/** Read the stored preference for a given user (or generic). */
function storedTheme(userId?: string | null): Theme | null {
  try {
    const v = userId
      ? (localStorage.getItem(userKey(userId)) ?? localStorage.getItem(GENERIC_KEY))
      : localStorage.getItem(GENERIC_KEY);
    return v === 'dark' || v === 'light' ? v : null;
  } catch {
    return null;
  }
}

/** Persist the preference both generically and under the user's key. */
function saveTheme(theme: Theme, userId?: string | null) {
  try {
    localStorage.setItem(GENERIC_KEY, theme);
    if (userId) localStorage.setItem(userKey(userId), theme);
  } catch { /* private / full storage */ }
}

/** OS preference fallback. */
function systemTheme(): Theme {
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

/** Apply the theme to the document root. */
function applyTheme(theme: Theme) {
  document.documentElement.setAttribute('data-theme', theme);
  // Status bar / browser chrome: black in dark mode, brand green in light.
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#000000' : '#F3EDE1');
  // OLED: in dark mode the page runs under the status bar, so those pixels stay fully off too.
  document.querySelector('meta[name="apple-mobile-web-app-status-bar-style"]')?.setAttribute('content', theme === 'dark' ? 'black-translucent' : 'default');
}

/* ---------- context ---------- */

interface ThemeContext {
  theme: Theme;
  toggleTheme: () => void;
  /** Call this after sign-in so the user's saved preference is loaded. */
  adoptUser: (userId: string) => void;
  /** Call this on sign-out to fall back to the generic/system preference. */
  releaseUser: () => void;
}

const Ctx = createContext<ThemeContext>(null as unknown as ThemeContext);
export const useTheme = () => useContext(Ctx);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [userId, setUserId] = useState<string | null>(null);
  const [theme, setThemeState] = useState<Theme>(() => {
    const t = storedTheme(null) ?? systemTheme();
    applyTheme(t);
    return t;
  });

  const setTheme = useCallback((next: Theme, uid: string | null) => {
    applyTheme(next);
    saveTheme(next, uid);
    setThemeState(next);
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((cur) => {
      const next: Theme = cur === 'dark' ? 'light' : 'dark';
      applyTheme(next);
      saveTheme(next, userId);
      return next;
    });
  }, [userId]);

  /** Load this user's saved preference (or keep the current theme if none stored). */
  const adoptUser = useCallback((uid: string) => {
    setUserId(uid);
    const saved = storedTheme(uid);
    if (saved) {
      setTheme(saved, uid);
    } else {
      // No personal preference yet — write the current theme under their key
      saveTheme(theme, uid);
    }
  }, [theme, setTheme]);

  const releaseUser = useCallback(() => {
    setUserId(null);
    // Fall back to generic stored preference or system
    const t = storedTheme(null) ?? systemTheme();
    setTheme(t, null);
  }, [setTheme]);

  // Listen to OS preference changes (fires when the user changes their system theme)
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const handler = (e: MediaQueryListEvent) => {
      // Only follow the OS if the user hasn't made an explicit choice
      if (!storedTheme(userId)) {
        const next: Theme = e.matches ? 'dark' : 'light';
        applyTheme(next);
        setThemeState(next);
      }
    };
    mq.addEventListener('change', handler);
    return () => mq.removeEventListener('change', handler);
  }, [userId]);

  return (
    <Ctx.Provider value={{ theme, toggleTheme, adoptUser, releaseUser }}>
      {children}
    </Ctx.Provider>
  );
}
