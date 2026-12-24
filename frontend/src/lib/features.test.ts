import { describe, expect, it } from 'vitest';
import type { Part } from '../api/types';
import { ALL_PARTS, partOfScreen, partsOf, shows, tabsFor, toggled } from './features';

const set = (...p: Part[]) => new Set<Part>(p);
const bar = (...p: Part[]) => tabsFor(set(...p)).map((t) => t.label);

describe('the parts of Tally each person uses', () => {
  it('keeps everything for a user the server has said nothing about', () => {
    expect([...partsOf(null)]).toEqual(ALL_PARTS);
    expect([...partsOf({})]).toEqual(ALL_PARTS);
    expect([...partsOf({ features: ['loans'] })]).toEqual(['loans']);
  });
  it('takes pots, bills and the bank away with the accounts they work on', () => {
    expect(toggled(set('loans', 'money', 'pots', 'bank'), 'money', false)).toEqual(['loans']);
    expect(toggled(set('loans'), 'pots', true)).toEqual(['loans', 'money', 'pots']);
  });
  it('never leaves an empty app', () => {
    expect(toggled(set('loans'), 'loans', false)).toBeNull();
    expect(toggled(set('money', 'pots'), 'money', false)).toBeNull();
  });
  it('builds the tab bar from them', () => {
    expect(bar('loans')).toEqual(['Loans', 'You']);
    expect(bar('money')).toEqual(['Home', 'Payments', 'You']);
    expect(bar('loans', 'money', 'bank')).toEqual(['Home', 'Review', 'Payments', 'Loans', 'You']);
    expect(bar(...ALL_PARTS)).toEqual(['Home', 'Review', 'Pots', 'Loans', 'You']);
  });
  it('shows a screen only when its part is on, and the shared ones always', () => {
    expect(partOfScreen('/settings/forwarding')).toBe('bank');
    expect(partOfScreen('/settings')).toBeNull();
    expect(shows(set('loans'), '/')).toBe(false);
    expect(shows(set('loans'), '/settings/yours')).toBe(true);
    expect(shows(set('money'), '/review')).toBe(false);   // nothing to sort: no bank, no pots
    expect(shows(set('money', 'pots'), '/review')).toBe(true);
    expect(shows(set(...ALL_PARTS), '/plan')).toBe(true);
  });
});
