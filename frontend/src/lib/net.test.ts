import { netState, track, startNet, onReconnect } from './net';

beforeAll(() => startNet(async () => true));
afterEach(() => vi.useRealTimers());

test('a request that takes a while says the connection is weak, and clears when it answers', () => {
  vi.useFakeTimers();
  const end = track();
  expect(netState()).toBe('ok');
  vi.advanceTimersByTime(3600);
  expect(netState()).toBe('slow');
  end(true);
  expect(netState()).toBe('ok');
});

test('an unreachable server shows reconnecting, retries on its own, then says it is back', async () => {
  vi.useFakeTimers();
  const back = vi.fn();
  const off = onReconnect(back);
  track()(false);
  expect(netState()).toBe('reconnecting');
  await vi.advanceTimersByTimeAsync(2100);   // the quiet retry reaches the server
  expect(netState()).toBe('back');
  expect(back).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(2000);
  expect(netState()).toBe('ok');
  off();
});
