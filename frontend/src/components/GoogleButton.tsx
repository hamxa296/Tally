import { useEffect, useRef, useState } from 'react';
import { api } from '../api/client';

type Gsi = {
  accounts: { id: {
    initialize: (o: { client_id: string; callback: (r: { credential: string }) => void; ux_mode?: string }) => void;
    renderButton: (el: HTMLElement, o: Record<string, unknown>) => void;
  } };
};
declare global { interface Window { google?: Gsi } }

let script: Promise<void> | null = null;
function loadGsi(): Promise<void> {
  script ??= new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = 'https://accounts.google.com/gsi/client';
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => { script = null; reject(new Error('Could not load Google sign-in')); };
    document.head.appendChild(s);
  });
  return script;
}

/** "Continue with Google" (REQ-AUTH-05). Renders nothing when the server has no Google client set up. */
export function GoogleButton({ onCredential, label }: { onCredential: (c: string) => void; label: 'signin_with' | 'signup_with' | 'continue_with' }) {
  const ref = useRef<HTMLDivElement>(null);
  const cb = useRef(onCredential);
  cb.current = onCredential;
  const [shown, setShown] = useState(false);

  useEffect(() => {
    let dead = false;
    api.googleConfig().then(async ({ client_id }) => {
      if (!client_id || dead) return;
      await loadGsi();
      if (dead || !ref.current || !window.google) return;
      window.google.accounts.id.initialize({ client_id, callback: (r) => cb.current(r.credential) });
      window.google.accounts.id.renderButton(ref.current, {
        type: 'standard', theme: 'outline', size: 'large', shape: 'pill', text: label,
        width: Math.min(ref.current.clientWidth || 320, 400),
      });
      setShown(true);
    }).catch(() => { /* no Google button: email sign-in still works */ });
    return () => { dead = true; };
  }, [label]);

  return (
    <div style={{ display: shown ? undefined : 'none' }}>
      <div ref={ref} style={{ display: 'flex', justifyContent: 'center', minHeight: 44 }} />
      <p className="muted tiny" style={{ textAlign: 'center', margin: '10px 0 0' }}>or use email</p>
    </div>
  );
}
