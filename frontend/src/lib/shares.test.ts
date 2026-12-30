import { describe, expect, it } from 'vitest';
import { fill, setShare, toggleShare, type Share } from './shares';

const holds = (p: number) => ({ 1: 5904000, 2: 1792612, 3: 1000000 })[p] ?? 0;
const picked = (...pots: number[]) => pots.reduce<Share[]>((s, p) => toggleShare(s, p), []);

describe('several pots paying together', () => {
  it('fills in the order picked, never past what a pot holds', () => {
    expect(fill(picked(1), 7000000, holds)).toEqual([5904000]);
    expect(fill(picked(1, 2), 7000000, holds)).toEqual([5904000, 1096000]);
    expect(fill(picked(2, 3), 7000000, holds)).toEqual([1792612, 1000000]);
  });
  it('moving one pot moves another to match', () => {
    const a = setShare(picked(1, 2), 1, 5500000);
    expect(fill(a, 7000000, holds)).toEqual([5500000, 1500000]);
    expect(fill(setShare(a, 2, 1700000), 7000000, holds)).toEqual([5300000, 1700000]);
  });
  it('keeps hand-set amounts while another pot is free', () => {
    const s = setShare(setShare(picked(1, 2, 3), 1, 5000000), 2, 1500000);
    expect(fill(s, 7000000, holds)).toEqual([5000000, 1500000, 500000]);
  });
  it('leaves a gap when the free pot cannot cover it', () => {
    expect(fill(setShare(picked(1, 2), 1, 100), 7000000, holds)).toEqual([100, 1792612]);
  });
  it('letting go of a pot frees the rest', () => {
    const s = setShare(picked(1, 2, 3), 1, 5000000);
    expect(fill(toggleShare(s, 3), 7000000, holds)).toEqual([5904000, 1096000]);
  });
});
