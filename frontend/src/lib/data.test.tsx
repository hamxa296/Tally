import { act, render, waitFor } from '@testing-library/react';
import { refresh, setCacheOwner, useLoad, type LoadOptions } from './data';

function Probe({ fn, k, opts }: { fn: () => Promise<number>; k?: string; opts?: LoadOptions }) {
  const r = useLoad(fn, [], k, opts);
  return <span>{r.data ?? '-'}</span>;
}

beforeEach(() => setCacheOwner(`t${Math.random()}`));

test('components sharing a key share one request', async () => {
  const fn = vi.fn(async () => 1);
  render(<>{Array.from({ length: 20 }, (_, i) => <Probe key={i} fn={fn} k="labels" />)}</>);
  await waitFor(() => expect(fn).toHaveBeenCalled());
  expect(fn).toHaveBeenCalledTimes(1);
});

test('a refresh starts a new request rather than reusing one from before the write', async () => {
  let n = 0;
  const fn = vi.fn(async () => ++n);
  const { findAllByText } = render(<><Probe fn={fn} k="x" /><Probe fn={fn} k="x" /></>);
  await findAllByText('1');
  act(() => refresh('data'));
  await findAllByText('2');
  expect(fn).toHaveBeenCalledTimes(2);
});

test('refresh reloads only lists on the named topic', async () => {
  const money = vi.fn(async () => 1);
  const labels = vi.fn(async () => 1);
  render(<><Probe fn={money} /><Probe fn={labels} k="labels" opts={{ on: ['labels'] }} /></>);
  await waitFor(() => expect(labels).toHaveBeenCalledTimes(1));
  act(() => refresh('data'));
  await waitFor(() => expect(money).toHaveBeenCalledTimes(2));
  expect(labels).toHaveBeenCalledTimes(1);
  act(() => refresh());
  await waitFor(() => expect(labels).toHaveBeenCalledTimes(2));
});

test('skip makes no request, and fresh data is reused on mount', async () => {
  const fn = vi.fn(async () => 1);
  render(<Probe fn={fn} k="l" opts={{ skip: true }} />);
  expect(fn).not.toHaveBeenCalled();
  const a = render(<Probe fn={fn} k="l" opts={{ fresh: 60_000 }} />);
  await a.findByText('1');
  a.unmount();
  render(<Probe fn={fn} k="l" opts={{ fresh: 60_000 }} />);
  expect(fn).toHaveBeenCalledTimes(1);
  act(() => refresh('data'));
  render(<Probe fn={fn} k="l" opts={{ fresh: 60_000 }} />);
  await waitFor(() => expect(fn).toHaveBeenCalledTimes(2));
});

test('every keyed list opens from the copy saved on this device, then reloads', async () => {
  setCacheOwner('me');
  const first = render(<Probe fn={async () => 7} k="pots" />);
  await first.findByText('7');
  await new Promise((r) => setTimeout(r, 1700));   // saved when the phone is idle
  first.unmount();
  setCacheOwner(null);                              // signing out wipes it...
  setCacheOwner('me');
  let resolve!: (n: number) => void;
  const slow = () => new Promise<number>((r) => { resolve = r; });
  const again = render(<Probe fn={slow} k="pots" />);
  expect(again.getByText('-')).toBeTruthy();       // ...so nothing is shown from before
  act(() => resolve(8));
  await again.findByText('8');
  await new Promise((r) => setTimeout(r, 1700));
  again.unmount();
  setCacheOwner('someone-else');
  setCacheOwner('me');                              // same person on a fresh start: shown at once
  const third = render(<Probe fn={() => new Promise<number>(() => {})} k="pots" />);
  expect(third.getByText('8')).toBeTruthy();
});
