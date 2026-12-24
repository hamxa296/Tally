import { describe, expect, it } from 'vitest';
import { hear, nothingHeard } from './mic';
import { pieces } from './voice';

describe('speaking a reply in pieces', () => {
  it('keeps whole sentences together, up to the limit', () => {
    expect(pieces('Sent it back. Mess has 1,250.50 rupees left. Anything else?')).toEqual(['Sent it back. Mess has 1,250.50 rupees left. Anything else?']);
    const long = Array.from({ length: 6 }, (_, i) => `This is sentence number ${i} and it has a few words in it.`).join(' ');
    const out = pieces(long);
    expect(out.length).toBeGreaterThan(1);
    expect(out.every((p) => p.length <= 200 && p.endsWith('.'))).toBe(true);
    expect(out.join(' ')).toBe(long);
  });
  it('cuts one very long sentence at a word', () => {
    const out = pieces(`${'word '.repeat(90)}end.`);
    expect(out.every((p) => p.length <= 200)).toBe(true);
    expect(out.join(' ')).toBe(`${'word '.repeat(90)}end.`);
  });
});

describe('knowing when someone has finished talking', () => {
  const run = (levels: [number, number][]) => {   // [how loud, for how many ms]
    const h = nothingHeard();
    let at = 0;
    for (const [level, ms] of levels) for (let t = 0; t < ms; t += 80) {
      at += 80;
      const now = hear(h, level, 80);
      if (now !== 'listening') return { now, at };
    }
    return { now: 'listening', at };
  };
  it('stops a moment after they stop, not in a pause for thought', () => {
    const r = run([[0.005, 500], [0.1, 1500], [0.005, 800], [0.1, 1000], [0.005, 3000]]);
    expect(r.now).toBe('finished');
    expect(r.at).toBeGreaterThan(3800 + 1300);
    expect(r.at).toBeLessThan(3800 + 1700);
  });
  it('gives up when nobody speaks, even in a noisy room', () => {
    expect(run([[0.004, 9000]]).now).toBe('nothing');
    expect(run([[0.013, 1500], [0.02, 9000]]).now).toBe('nothing');
  });
  it('does not take a knock on the table for talking', () => {
    expect(run([[0.005, 400], [0.4, 80], [0.005, 9000]]).now).toBe('nothing');
  });
  it('hears a quiet voice in a quiet room', () => {
    expect(run([[0.003, 800], [0.03, 1200], [0.003, 3000]]).now).toBe('finished');
  });
});
