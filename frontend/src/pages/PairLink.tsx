import { Select } from '../components/Select';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Link2 } from 'lucide-react';
import { api } from '../api/client';
import { refresh, useLoad } from '../lib/data';
import { toggled, useFeatures, useSaveParts } from '../lib/features';
import { ErrorNote, PageHead, Skeleton, useToast } from '../components/ui';

/** REQ-P2P-01: open a link once to pair with a friend; after that your loans with them stay in step. */
export default function PairLink() {
  const { token = '' } = useParams();
  const { parts, has } = useFeatures();
  const saveParts = useSaveParts();
  const toast = useToast();
  const nav = useNavigate();
  const view = useLoad(() => api.openPair(token), [token]);
  const [who, setWho] = useState<number | ''>('');
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const v = view.data;
  useEffect(() => { try { sessionStorage.removeItem('tally.after'); } catch { /* private mode */ } }, []);
  useEffect(() => { if (v?.suggested_person_id) setWho(v.suggested_person_id); }, [v?.suggested_person_id]);

  return (
    <div className="page">
      <PageHead title="Link your loans" />
      <ErrorNote error={view.error} />
      {!v ? (!view.error && <Skeleton h={120} n={1} />) : (
        <section className="card pad stack" style={{ maxWidth: 520 }}>
          <div className="row" style={{ gap: 10 }}><Link2 size={22} /><b data-testid="pair-title">{v.owner_name} wants to keep your loans in step</b></div>
          {v.own ? <div className="alert info">This is your own link. Send it to the other person.</div> : (
            <>
              <span className="small muted">Only your loans with each other are shared.</span>
              <label className="field">Who is {v.owner_name} in your Tally?
                <Select className="input" value={who} onChange={(e) => setWho(e.target.value ? Number(e.target.value) : '')}>
                  <option value="">Someone new: “{v.owner_name}”</option>
                  {v.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
              </label>
              <button className="btn primary block" disabled={busy} onClick={async () => {
                setBusy(true); setError(undefined);
                try { await api.acceptPair(token, who === '' ? null : who); if (!has('loans')) await saveParts(toggled(parts, 'loans', true)!); refresh('data'); toast(`Linked with ${v.owner_name}`); nav('/loans'); }
                catch (e) { setError(e); setBusy(false); }
              }}>Link</button>
            </>
          )}
          <ErrorNote error={error} />
          {has('loans') ? <Link className="btn" to="/loans">Back to Loans</Link> : <Link className="btn" to="/">Not now</Link>}
        </section>
      )}
    </div>
  );
}
