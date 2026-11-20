import { useState, type FormEvent } from 'react';
import { KeyRound, Lock, Mail } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { useSession } from '../lib/session';
import { ErrorNote } from '../components/ui';

/** Forgot password: email a 6-digit code, then set a new password with it. */
export default function Reset() {
  const { signIn } = useSession();
  const nav = useNavigate();
  const [step, setStep] = useState<'email' | 'code'>('email');
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    setBusy(true);
    try {
      if (step === 'email') {
        await api.resetRequest(email.trim());
        setStep('code');
      } else {
        const { access_token } = await api.resetConfirm(email.trim(), code.trim(), password);
        await signIn(access_token);
        nav('/', { replace: true });
      }
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <form className="auth-box stack" onSubmit={submit} noValidate>
        <div style={{ textAlign: 'center', marginBottom: 14 }}>
          <img className="logo" src="/favicon.svg" alt="" />
          <h1 style={{ fontSize: 28 }}>Reset password</h1>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            {step === 'email' ? "We'll email you a 6-digit code." : `If ${email.trim()} has an account, a code is on its way. Check spam too.`}
          </p>
        </div>
        {step === 'email' ? (
          <label className="field">
            Email
            <div className="input-wrap">
              <Mail size={17} />
              <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
            </div>
          </label>
        ) : (
          <>
            <label className="field">
              Code
              <div className="input-wrap">
                <KeyRound size={17} />
                <input className="input" inputMode="numeric" maxLength={6} required value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} autoComplete="one-time-code" />
              </div>
            </label>
            <label className="field">
              New password
              <div className="input-wrap">
                <Lock size={17} />
                <input className="input" type="password" required minLength={8} value={password}
                  onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" placeholder="At least 8 characters" />
              </div>
            </label>
          </>
        )}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy}>
          {busy ? 'Please wait…' : step === 'email' ? 'Send code' : 'Set new password'}
        </button>
        {step === 'code' && <button type="button" className="btn ghost block" disabled={busy} onClick={() => { setStep('email'); setCode(''); }}>Send a new code</button>}
        <Link className="btn block" to="/login">Back to log in</Link>
      </form>
    </div>
  );
}
