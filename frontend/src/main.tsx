import { StrictMode, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import '@fontsource/plus-jakarta-sans/400.css';
import '@fontsource/plus-jakarta-sans/600.css';
import '@fontsource/plus-jakarta-sans/700.css';
import '@fontsource/jetbrains-mono/400.css';
import './styles.css';
import Layout from './components/Layout';
import { ToastProvider } from './components/ui';
import { SessionProvider, useSession } from './lib/session';
import Accounts, { CheckBalancePage } from './pages/Accounts';
import Afford from './pages/Afford';
import Auth from './pages/Auth';
import Forwarding from './pages/Forwarding';
import Home from './pages/Home';
import Plan from './pages/Plan';
import Loans from './pages/Loans';
import Pots from './pages/Pots';
import Review from './pages/Review';
import Rules from './pages/Rules';
import Settings, { More } from './pages/Settings';
import Summaries from './pages/Summaries';
import Transactions from './pages/Transactions';

function Private({ children }: { children: ReactNode }) {
  const { user, ready } = useSession();
  if (!ready) return null;
  return user ? <>{children}</> : <Navigate to="/login" replace />;
}
function Public({ children }: { children: ReactNode }) {
  const { user, ready } = useSession();
  if (!ready) return null;
  return user ? <Navigate to="/" replace /> : <>{children}</>;
}

export function App() {
  return (
    <SessionProvider>
      <ToastProvider>
        <Routes>
          <Route path="/login" element={<Public><Auth mode="login" /></Public>} />
          <Route path="/register" element={<Public><Auth mode="register" /></Public>} />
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
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </ToastProvider>
    </SessionProvider>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
