import { api } from '../api/client';

/*
 * Tally's voice (REQ-AI-17). A natural voice comes from the server a sentence at a time; it has a small daily
 * allowance, so when it says no the phone's own voice takes over at once, mid-reply if need be.
 * iPhone only plays sound that began with a tap: call unlockVoice() inside the tap that starts a conversation,
 * and the same player is reused for every reply after it.
 */
const PIECE = 200;                       // the longest text the natural voice takes in one go
const REST_MS = 30 * 60_000;             // after it says no, don't ask again for a while
let restingUntil = 0;
let player: HTMLAudioElement | null = null;
let current: { stop: () => void } | null = null;

/** A tenth of a second of silence (8 kHz, 8-bit WAV), to play inside a tap. */
function silence(): string {
  const n = 800, b = new DataView(new ArrayBuffer(44 + n));
  const put = (at: number, s: string) => [...s].forEach((c, i) => b.setUint8(at + i, c.charCodeAt(0)));
  put(0, 'RIFF'); b.setUint32(4, 36 + n, true); put(8, 'WAVEfmt '); b.setUint32(16, 16, true);
  b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, 8000, true); b.setUint32(28, 8000, true);
  b.setUint16(32, 1, true); b.setUint16(34, 8, true); put(36, 'data'); b.setUint32(40, n, true);
  for (let i = 0; i < n; i++) b.setUint8(44 + i, 128);
  return URL.createObjectURL(new Blob([b.buffer], { type: 'audio/wav' }));
}

export function unlockVoice() {
  try {
    if (!player) {
      player = new Audio();
      player.src = silence();
      void player.play()?.catch(() => undefined);
    }
    const s = window.speechSynthesis;
    if (s && !s.speaking) { const u = new SpeechSynthesisUtterance(' '); u.volume = 0; s.speak(u); }
  } catch { /* no sound here */ }
}

/** Whole sentences, each short enough for the natural voice. */
export function pieces(text: string, max = PIECE): string[] {
  const out: string[] = [];
  for (const s of text.split(/(?<=[.!?:])\s+/)) {
    let rest = s.trim();
    while (rest.length > max) {
      const cut = Math.max(rest.lastIndexOf(', ', max), rest.lastIndexOf(' ', max));
      out.push(rest.slice(0, cut > 0 ? cut : max).trim());
      rest = rest.slice(cut > 0 ? cut : max).trim();
    }
    if (!rest) continue;
    const last = out[out.length - 1];
    if (last && last.length + rest.length + 1 <= max) out[out.length - 1] = `${last} ${rest}`;
    else out.push(rest);
  }
  return out;
}

function phoneVoice(lang: 'en' | 'ur'): SpeechSynthesisVoice | null {
  const all = window.speechSynthesis?.getVoices() ?? [];
  // Roman Urdu is written in English letters: an Indian English voice says it far better than a British one.
  const want = lang === 'ur' ? ['en-IN', 'hi-IN', 'en-GB', 'en-US'] : ['en-IN', 'en-GB', 'en-US'];
  for (const l of want) {
    const v = all.filter((x) => x.lang.replace('_', '-') === l);
    if (v.length) return v.find((x) => /natural|premium|enhanced|siri|google/i.test(x.name)) ?? v[0];
  }
  return all.find((x) => x.lang.startsWith('en')) ?? null;
}

function sayWithPhone(text: string, lang: 'en' | 'ur', stopped: () => boolean): Promise<void> {
  return new Promise((done) => {
    const s = window.speechSynthesis;
    if (!s || stopped()) return done();
    const u = new SpeechSynthesisUtterance(text);
    const v = phoneVoice(lang);
    if (v) { u.voice = v; u.lang = v.lang; } else u.lang = 'en-US';
    u.rate = 1.02;
    // Some phones never report the end: never leave the conversation hanging on it.
    const limit = window.setTimeout(finish, 2500 + text.length * 95);
    function finish() { window.clearTimeout(limit); done(); }
    u.onend = finish;
    u.onerror = finish;
    s.speak(u);
  });
}

function playBlob(b: Blob, onStop: (f: () => void) => void): Promise<void> {
  return new Promise((done, fail) => {
    const url = URL.createObjectURL(b);
    const a = player ?? (player = new Audio());
    const end = (err?: unknown) => { a.onended = a.onerror = null; URL.revokeObjectURL(url); if (err) fail(err); else done(); };
    a.onended = () => end();
    a.onerror = () => end(new Error('playback'));
    onStop(() => { a.pause(); end(); });
    a.src = url;
    a.play().catch(end);
  });
}

export const canSpeak = () => typeof window !== 'undefined' && ('speechSynthesis' in window || 'Audio' in window);

export function stopSpeaking() { current?.stop(); }

/** Say it. Resolves when finished, or straight away when stopSpeaking() is called ("false": it was cut off). */
export async function speak(text: string, lang: 'en' | 'ur' = 'en'): Promise<boolean> {
  stopSpeaking();
  const parts = pieces(text);
  if (!parts.length || !canSpeak()) return true;
  let off = false;
  let halt: () => void = () => undefined;
  const ctl = new AbortController();
  const me = { stop() { off = true; ctl.abort(); halt(); try { window.speechSynthesis?.cancel(); } catch { /* none */ } } };
  current = me;
  const natural = (i: number): Promise<Blob | null> =>
    i < parts.length && lang === 'en' && Date.now() > restingUntil
      ? api.speak(parts[i], ctl.signal).catch(() => { if (!off) restingUntil = Date.now() + REST_MS; return null; })
      : Promise.resolve(null);
  let next = natural(0);
  for (let i = 0; i < parts.length && !off; i++) {
    const clip = await next;
    if (off) break;
    next = clip ? natural(i + 1) : Promise.resolve(null);   // the following sentence loads while this one plays
    try {
      if (!clip) throw new Error('phone voice');
      await playBlob(clip, (f) => { halt = f; });
    } catch {
      halt = () => undefined;
      if (!off) await sayWithPhone(parts[i], lang, () => off);
    }
  }
  if (current === me) current = null;
  return !off;
}
