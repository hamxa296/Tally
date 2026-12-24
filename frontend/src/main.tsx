import { lazy, StrictMode, Suspense, useEffect, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import '@fontsource/jetbrains-mono/400.css';
import '@fontsource-variable/urbanist/index.css';
import './styles.css';
import './liquid-glass.css';
import Layout from './components/Layout';
import { ToastProvider } from './components/ui';
import { SessionProvider, useSession } from './lib/session';
import { ThemeProvider, useTheme } from './lib/theme';
import { startPwa } from './lib/pwa';
import { startGlide } from './lib/glide';
import { startLiquidGlass } from './components/LiquidGlass';
import Auth from './pages/Auth';
import Home from './pages/Home';
import { prefetch, setCacheOwner } from './lib/data';
import { loadHome } from './lib/home';
import { partOfScreen, shows, useFeatures } from './lib/features';
import { savedUser } from './lib/session';
import { auth, ping } from './api/client';
import { Loader } from './components/Loading';
import { startNet } from './lib/net';

// Screens other than Home and sign-in load when first opened, so the app starts with less code (NFR-PRF-04).
const Accounts = lazy(() => import('./pages/Accounts'));
const CheckBalancePage = lazy(() => import('./pages/Accounts').then((m) => ({ default: m.CheckBalancePage })));
const Afford = lazy(() => import('./pages/Afford'));
const Reset = lazy(() => import('./pages/Reset'));
const Forwarding = lazy(() => import('./pages/Forwarding'));
const Plan = lazy(() => import('./pages/Plan'));
const Loans = lazy(() => import('./pages/Loans'));
const PairLink = lazy(() => import('./pages/PairLink'));
const Pots = lazy(() => import('./pages/Pots'));
const Review = lazy(() => import('./pages/Review'));
const Rules = lazy(() => import('./pages/Rules'));
const Settings = lazy(() => import('./pages/Settings'));
const More = lazy(() => import('./pages/Settings').then((m) => ({ default: m.More })));
const Summaries = lazy(() => import('./pages/Summaries'));
const Transactions = lazy(() => import('./pages/Transactions'));
const Notifications = lazy(() => import('./pages/Notifications'));
const Welcome = lazy(() => import('./pages/Welcome'));
const YourTally = lazy(() => import('./pages/YourTally'));
const NotInYours = lazy(() => import('./pages/YourTally').then((m) => ({ default: m.NotInYours })));

function Private({ children }: { children: ReactNode }) {
  const { user, ready } = useSession();
  const here = useLocation(); // before any early return: hooks must run in the same order every render
  if (!ready) return <Loader full />;
  // only a loan link brings you back after signing in (REQ-P2P-02)
  if (!user && here.pathname.startsWith('/pair/')) { try { sessionStorage.setItem('tally.after', here.pathname); } catch { /* private mode */ } }
  return user ? <>{children}</> : <Navigate to="/login" replace />;
}
function Public({ children }: { children: ReactNode }) {
  const { user, ready } = useSession();
  if (!ready) return <Loader full />;
  let back = '/';
  if (user) { try { back = sessionStorage.getItem('tally.after') || '/'; } catch { /* private mode */ } }
  return user ? <Navigate to={back} replace /> : <>{children}</>;
}

/** Someone new answers a few questions before the app opens, so it opens as their own (pages/Welcome.tsx). */
function SetUp({ children }: { children: ReactNode }) {
  const { user } = useSession();
  const here = useLocation();
  if (user?.setup_done !== false) return <>{children}</>;
  if (here.pathname.startsWith('/pair/')) { try { sessionStorage.setItem('tally.after', here.pathname); } catch { /* private mode */ } }
  return <Navigate to="/welcome" replace />;
}

/** A screen that belongs to a part of Tally: opened when that part is on, a way to turn it on when it isn't. */
function Mine({ children }: { children: ReactNode }) {
  const { has } = useFeatures();
  const part = partOfScreen(useLocation().pathname);
  return part && !has(part) ? <NotInYours part={part} /> : <>{children}</>;
}

/** Home, or Loans for someone whose Tally has no accounts. */
function Front() {
  const { parts } = useFeatures();
  const { search } = useLocation();
  return shows(parts, '/') ? <Home /> : <Navigate to={`/loans${search}`} replace />;
}

/**
 * Bridges the signed-in user's ID into the theme context so each account
 * remembers its own light/dark preference.
 * Must be rendered inside both SessionProvider and ThemeProvider.
 */
function ThemeSync() {
  const { user } = useSession();
  const { adoptUser, releaseUser } = useTheme();
  useEffect(() => {
    if (user) adoptUser(String(user.id));
    else releaseUser();
  }, [user, adoptUser, releaseUser]);
  return null;
}

export function App() {
  return (
    <ThemeProvider>
      <SessionProvider>
        <ToastProvider>
          <ThemeSync />
          <Suspense fallback={<Loader full />}>
          <Routes>
            <Route path="/login" element={<Public><Auth mode="login" /></Public>} />
            <Route path="/register" element={<Public><Auth mode="register" /></Public>} />
            <Route path="/reset" element={<Public><Reset /></Public>} />
            <Route path="/welcome" element={<Private><Welcome /></Private>} />
            <Route element={<Private><SetUp><Layout /></SetUp></Private>}>
              <Route index element={<Front />} />
              <Route path="review" element={<Mine><Review /></Mine>} />
              <Route path="pots" element={<Mine><Pots /></Mine>} />
              <Route path="accounts" element={<Mine><Accounts /></Mine>} />
              <Route path="transactions" element={<Mine><Transactions /></Mine>} />
              <Route path="summaries" element={<Mine><Summaries /></Mine>} />
              <Route path="afford" element={<Mine><Afford /></Mine>} />
              <Route path="check-balance" element={<Mine><CheckBalancePage /></Mine>} />
              <Route path="settings" element={<Settings />} />
              <Route path="settings/yours" element={<YourTally />} />
              <Route path="settings/forwarding" element={<Mine><Forwarding /></Mine>} />
              <Route path="more" element={<More />} />
              <Route path="rules" element={<Mine><Rules /></Mine>} />
              <Route path="plan" element={<Mine><Plan /></Mine>} />
              <Route path="loans" element={<Mine><Loans /></Mine>} />
              <Route path="pair/:token" element={<PairLink />} />
              <Route path="notifications" element={<Notifications />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </Suspense>
        </ToastProvider>
      </SessionProvider>
    </ThemeProvider>
  );
}

startPwa();
startNet(ping);
startGlide();
// After a new release, a screen you hadn't opened yet may point at a file that's gone: reload once to get
// the new version (the service worker fetched it in the background), instead of a screen that never loads.
window.addEventListener('vite:preloadError', (e) => {
  try {
    if (sessionStorage.getItem('tally.reloaded')) return;
    sessionStorage.setItem('tally.reloaded', '1');
  } catch { /* private mode: still reload once */ }
  e.preventDefault();
  window.location.reload();
});
startLiquidGlass();
// Start loading Home before React has even drawn anything: on a phone that overlaps the two (NFR-PRF-04).
{
  const u = savedUser();
  setCacheOwner(u ? String(u.id) : null);
  if (auth.token && window.location.pathname === '/') prefetch('home', loadHome);
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);

// Then fetch the code for the tab bar's screens while the phone is idle, so the first tap on a tab
// opens it straight away instead of waiting on the network with the old screen still showing.
{
  const idle = (window as Window & { requestIdleCallback?: (f: () => void, o?: { timeout: number }) => number }).requestIdleCallback
    ?? ((f: () => void) => window.setTimeout(f, 1200));
  idle(() => {
    void Promise.all([import('./pages/Review'), import('./pages/Pots'), import('./pages/Loans'), import('./pages/Settings'),
      import('./pages/Transactions'), import('./pages/Accounts')]).catch(() => { /* offline: they load when opened */ });
  }, { timeout: 2500 });
}
