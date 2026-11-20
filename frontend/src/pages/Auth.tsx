import { useState, type FormEvent } from 'react';
import { Eye, EyeOff, Lock, Mail, User as UserIcon } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { useSession } from '../lib/session';
import { ErrorNote, useToast } from '../components/ui';
import { GoogleButton } from '../components/GoogleButton';

export default function Auth({ mode }: { mode: 'login' | 'register' }) {
  const { signIn } = useSession();
  const toast = useToast();
  const nav = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [show, setShow] = useState(false);
  const [agree, setAgree] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const register = mode === 'register';

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    if (register && !agree) { setError(new Error('Please accept the privacy notice to continue.')); return; }
    setBusy(true);
    try {
      const { access_token } = register ? await api.register(email.trim(), password, name.trim()) : await api.login(email.trim(), password);
      await signIn(access_token);
      nav(register ? '/welcome' : '/', { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function google(credential: string) {
    setError(undefined);
    setBusy(true);
    try {
      const { access_token, created, password_reset } = await api.google(credential);
      await signIn(access_token);
      if (password_reset) toast('Signed in with Google. Your old password no longer works; use Google, or reset it.');
      nav(created ? '/welcome' : '/', { replace: true });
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
          <h1 style={{ fontSize: 32 }}>Tally</h1>
          <p className="muted" style={{ margin: '4px 0 0' }}>{register ? 'Give every rupee a job.' : 'Know where every rupee goes.'}</p>
        </div>

        <GoogleButton onCredential={google} label={register ? 'signup_with' : 'signin_with'} />
        {register && <p className="muted tiny" style={{ textAlign: 'center', margin: 0 }}>Signing up with Google means you accept the privacy notice below.</p>}

        {register && (
          <label className="field">
            Your name, as your bank shows it
            <div className="input-wrap">
              <UserIcon size={17} />
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" placeholder="Optional: helps spot transfers to yourself" />
            </div>
          </label>
        )}
        <label className="field">
          Email
          <div className="input-wrap">
            <Mail size={17} />
            <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" placeholder="you@giki.edu.pk" />
          </div>
        </label>
        <label className="field">
          Password
          <div className="input-wrap">
            <Lock size={17} />
            <input className="input" type={show ? 'text' : 'password'} required minLength={8} value={password}
              onChange={(e) => setPassword(e.target.value)} autoComplete={register ? 'new-password' : 'current-password'}
              placeholder={register ? 'At least 8 characters' : ''} />
            <button type="button" onClick={() => setShow(!show)} aria-label={show ? 'Hide password' : 'Show password'}>
              {show ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>
        </label>

        {register && (
          <label className="check small">
            <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
            <span>
              Tally stores amounts, dates, merchants and the last digits of your accounts on a cloud database so you can use it on any device.
              It never stores OTPs, passwords or full account numbers. You can delete everything at any time in Settings.
            </span>
          </label>
        )}

        {!register && <Link className="small" to="/reset" style={{ alignSelf: 'flex-end' }}>Forgot password?</Link>}
        <ErrorNote error={error} />
        <button className="btn primary block" disabled={busy}>{busy ? 'Please wait…' : register ? 'Create account' : 'Log in'}</button>

        <p className="muted small" style={{ textAlign: 'center', margin: '8px 0 0' }}>{register ? 'Already have an account?' : 'New to Tally?'}</p>
        <Link className="btn block" to={register ? '/login' : '/register'}>{register ? 'Log in' : 'Create an account'}</Link>
        <p className="muted tiny row" style={{ justifyContent: 'center', marginTop: 24 }}><Lock size={13} /> We never ask for your bank password.</p>
      </form>
    </div>
  );
}
