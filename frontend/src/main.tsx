import { StrictMode, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import '@fontsource/plus-jakarta-sans/400.css';
import '@fontsource/plus-jakarta-sans/600.css';
import '@fontsource/plus-jakarta-sans/700.css';
import '@fontsource/jetbrains-mono/400.css';
import './styles.css';
import Layout from './components/Layout';
import { ToastProvider } from './components/ui';
import { SessionProvider, useSession } from './lib/session';
import { startPwa } from './lib/pwa';
import Notifications from './pages/Notifications';
import Accounts, { CheckBalancePage } from './pages/Accounts';
import Afford from './pages/Afford';
import Auth from './pages/Auth';
import Reset from './pages/Reset';
import Forwarding from './pages/Forwarding';
import Home from './pages/Home';
import Plan from './pages/Plan';
import Loans from './pages/Loans';
import PairLink from './pages/PairLink';
import Pots from './pages/Pots';
import Review from './pages/Review';
import Rules from './pages/Rules';
import Settings, { More } from './pages/Settings';
import Summaries from './pages/Summaries';
import Transactions from './pages/Transactions';

function Private({ children }: { children: ReactNode }) {
  const { user, ready } = useSession();
  if (!ready) return null;
  const here = useLocation();
  // only a loan link brings you back after signing in (REQ-P2P-02)
  if (!user && here.pathname.startsWith('/pair/')) { try { sessionStorage.setItem('tally.after', here.pathname); } catch { /* private mode */ } }
  return user ? <>{children}</> : <Navigate to="/login" replace />;
}
function Public({ children }: { children: ReactNode }) {
  const { user, ready } = useSession();
  if (!ready) return null;
  let back = '/';
  if (user) { try { back = sessionStorage.getItem('tally.after') || '/'; } catch { /* private mode */ } }
  return user ? <Navigate to={back} replace /> : <>{children}</>;
}

export function App() {
  return (
    <SessionProvider>
      <ToastProvider>
        <Routes>
          <Route path="/login" element={<Public><Auth mode="login" /></Public>} />
          <Route path="/register" element={<Public><Auth mode="register" /></Public>} />
          <Route path="/reset" element={<Public><Reset /></Public>} />
          <Route element={<Private><Layout /></Private>}>
            <Route index element={<Home />} />
            <Route path="welcome" element={<Navigate to="/" replace />} />
            <Route path="review" element={<Review />} />
            <Route path="pots" element={<Pots />} />
            <Route path="accounts" element={<Accounts />} />
            <Route path="transactions" element={<Transactions />} />
            <Route path="summaries" element={<Summaries />} />
            <Route path="afford" element={<Afford />} />
            <Route path="check-balance" element={<CheckBalancePage />} />
            <Route path="settings" element={<Settings />} />
            <Route path="settings/forwarding" element={<Forwarding />} />
            <Route path="more" element={<More />} />
            <Route path="rules" element={<Rules />} />
            <Route path="plan" element={<Plan />} />
            <Route path="loans" element={<Loans />} />
            <Route path="pair/:token" element={<PairLink />} />
            <Route path="notifications" element={<Notifications />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </ToastProvider>
    </SessionProvider>
  );
}

startPwa();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
