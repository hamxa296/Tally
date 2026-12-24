import { useEffect, useRef, useState } from 'react';

const MAX_SECONDS = 30;

/* One microphone stream shared by every voice button. iPhone (WebKit) asks for the mic again whenever a
 * new stream is opened after the last one was stopped, so instead of closing it after each note we keep it
 * (tracks paused) for a few minutes and reuse it. It is released when idle or when the app goes to the
 * background, so the mic isn't held open for long. */
const MIC_IDLE_MS = 5 * 60_000;
let micStream: MediaStream | null = null;
let micIdle: number | undefined;

function releaseMic() {
  window.clearTimeout(micIdle);
  micStream?.getTracks().forEach((t) => t.stop());
  micStream = null;
}

async function takeMic(): Promise<MediaStream> {
  window.clearTimeout(micIdle);
  if (micStream && micStream.getAudioTracks().some((t) => t.readyState === 'live')) {
    micStream.getAudioTracks().forEach((t) => { t.enabled = true; });
    return micStream;
  }
  micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  return micStream;
}

function parkMic() {
  micStream?.getAudioTracks().forEach((t) => { t.enabled = false; });
  window.clearTimeout(micIdle);
  micIdle = window.setTimeout(releaseMic, MIC_IDLE_MS);
}

if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => { if (document.hidden) releaseMic(); });
}

/* ---------- knowing when someone has finished talking ---------- */

const SPEAK_MIN_MS = 250;     // shorter than this is a cough or a tap on the table
const QUIET_MS = 1400;        // this much quiet after talking means they're done
const NOTHING_MS = 7000;      // nobody said anything: stop listening

export interface Heard { floor: number; talkedMs: number; quietMs: number; waitedMs: number }
export const nothingHeard = (): Heard => ({ floor: 0.01, talkedMs: 0, quietMs: 0, waitedMs: 0 });

/** One step of listening: `level` is how loud the last `ms` were (0 to 1). The room's own noise is learned as it
 *  goes, so a fan or a cafeteria doesn't count as talking. */
export function hear(h: Heard, level: number, ms: number): 'listening' | 'finished' | 'nothing' {
  const loud = level > Math.max(0.014, h.floor * 2.4);
  if (loud) { h.talkedMs += ms; h.quietMs = 0; } else {
    h.floor = h.floor * 0.9 + level * 0.1;
    h.quietMs += ms;
    if (h.talkedMs < SPEAK_MIN_MS && h.quietMs > 600) h.talkedMs = 0;
  }
  h.waitedMs += ms;
  if (h.talkedMs >= SPEAK_MIN_MS) return h.quietMs >= QUIET_MS ? 'finished' : 'listening';
  return h.waitedMs >= NOTHING_MS ? 'nothing' : 'listening';
}

let ears: AudioContext | null = null;
/** Create (or wake) the audio engine inside a tap: iPhone only allows it there. */
export function wakeEars(): AudioContext | null {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return null;
    ears ??= new Ctx();
    if (ears.state !== 'running') void ears.resume().catch(() => undefined);
    return ears;
  } catch { return null; }
}

function watchLevel(stream: MediaStream, tick: (level: number, ms: number) => void): () => void {
  const ctx = wakeEars();
  if (!ctx) return () => undefined;
  const src = ctx.createMediaStreamSource(stream);
  const an = ctx.createAnalyser();
  an.fftSize = 1024;
  src.connect(an);
  const buf = new Float32Array(an.fftSize);
  let last = performance.now();
  const id = window.setInterval(() => {
    const now = performance.now();
    if (ctx.state !== 'running') { last = now; return; }   // no sound engine: they tap to finish instead
    an.getFloatTimeDomainData(buf);
    let sum = 0;
    for (const x of buf) sum += x * x;
    tick(Math.sqrt(sum / buf.length), now - last);
    last = now;
  }, 80);
  return () => { window.clearInterval(id); src.disconnect(); };
}

/** Record a short voice note with the browser's MediaRecorder (webm/opus on Android and desktop, mp4 on iPhone).
 *  With `auto`, it stops by itself when the person stops talking; `onNothing` means nobody said anything. */
export function useRecorder(onDone: (b: Blob) => void, opts: { auto?: boolean; onNothing?: () => void; onLevel?: (level: number) => void } = {}) {
  const rec = useRef<MediaRecorder | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const unwatch = useRef<() => void>(() => undefined);
  const drop = useRef(false);
  const live = useRef({ onDone, ...opts });
  live.current = { onDone, ...opts };
  const starting = useRef(false);
  const [secs, setSecs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const supported = typeof window !== 'undefined' && 'MediaRecorder' in window && !!navigator.mediaDevices?.getUserMedia;

  function stop() {
    window.clearInterval(timer.current);
    unwatch.current();
    if (rec.current?.state === 'recording') rec.current.stop();
  }
  /** Stop and throw the recording away. */
  function cancel() { drop.current = true; stop(); }

  async function start() {
    if (starting.current || rec.current?.state === 'recording') return;
    starting.current = true;
    setError(null);
    let stream: MediaStream;
    try {
      stream = await takeMic();
    } catch {
      setError('Tally needs your microphone for voice notes. Allow it in your browser settings.');
      return;
    } finally {
      starting.current = false;
    }
    const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'].find((m) => MediaRecorder.isTypeSupported?.(m));
    const r = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 24000 } : undefined);
    const chunks: BlobPart[] = [];
    drop.current = false;
    r.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    r.onstop = () => {
      parkMic();
      setSecs(null);
      if (drop.current) return;
      const blob = new Blob(chunks, { type: (r.mimeType || mime || 'audio/webm').split(';')[0] });
      if (blob.size > 0) live.current.onDone(blob);
    };
    rec.current = r;
    r.start();
    setSecs(0);
    const t0 = Date.now();
    if (live.current.auto) {
      const h = nothingHeard();
      unwatch.current = watchLevel(stream, (level, ms) => {
        live.current.onLevel?.(level);
        const now = hear(h, level, ms);
        if (now === 'finished') stop();
        if (now === 'nothing') { cancel(); live.current.onNothing?.(); }
      });
    }
    timer.current = window.setInterval(() => {
      const s = Math.floor((Date.now() - t0) / 1000);
      setSecs(s);
      if (s >= MAX_SECONDS) stop();
    }, 250);
  }

  useEffect(() => () => {
    window.clearInterval(timer.current);
    unwatch.current();
    drop.current = true;
    if (rec.current?.state === 'recording') rec.current.stop();
  }, []);
  return { supported, recording: secs !== null, secs, start, stop, cancel, error };
}
