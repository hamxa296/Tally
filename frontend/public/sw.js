/* Tally service worker (SRS 4.18, REQ-PWA-02..04 and REQ-NOT-03).
 *
 * - App shell: opened from the copy saved last time, straight away, while a fresh copy is fetched in the
 *   background for next time (stale-while-revalidate). A weak connection never means a blank screen; a
 *   new release shows up on the next open. Hashed build files are cached for good.
 * - Nothing from the API is cached here. The app keeps its own copy of the last numbers it showed, tied to
 *   the signed-in account and wiped on sign-out (lib/data.ts).
 * - Push: shows the notification Tally sent, sets the number on the app icon at once, tells an open app
 *   to refresh, and opens the right screen when it's tapped.
 */
const VERSION = 'tally-v2';
// The phone test app sets this to true (tools/phone-test): there the newest build matters more than an instant open.
const NEWEST_FIRST = false;
const SHELL = ['/', '/manifest.webmanifest', '/favicon.svg', '/icons/icon-192.png', '/icons/badge-96.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) if (key !== VERSION) await caches.delete(key);
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== self.location.origin) return; // the API is never touched
  if (url.pathname.startsWith('/api/')) return;                            // nor when served from /api here
  if (req.mode === 'navigate' && !/\.\w+$/.test(url.pathname)) {   // the app's screens, not privacy.html
    const fresh = fetch(req).then(async (res) => {
      if (res.ok && (res.headers.get('content-type') || '').includes('text/html')) {
        const c = await caches.open(VERSION);
        await c.put('/', res.clone());
      }
      return res;
    });
    event.waitUntil(fresh.then(() => undefined, () => undefined));   // keep the worker alive to save it
    event.respondWith((async () => {
      const saved = await caches.match('/');
      if (saved && NEWEST_FIRST) return fresh.catch(() => saved);
      if (saved) return saved;                                       // instant, whatever the signal
      try { return await fresh; } catch { return Response.error(); }
    })());
    return;
  }
  if (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icons/') || SHELL.includes(url.pathname)) {
    event.respondWith((async () => {
      const hit = await caches.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(req, copy)); }
      return res;
    })());
  }
});

self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { data = { title: 'Tally', body: event.data?.text() }; }
  const title = data.title || 'Tally';
  const jobs = [self.registration.showNotification(title, {
    body: data.body || '',
    icon: '/icons/icon-192.png',
    badge: '/icons/badge-96.png',
    tag: data.id ? `tally-${data.id}` : data.tag,
    data: { url: data.url || '/notifications', id: data.id },
  })];
  // The icon's number, right as the message lands (iPhone home-screen apps on iOS 16.4+, Chrome, Edge).
  if (typeof data.badge === 'number' && self.navigator.setAppBadge) {
    jobs.push((data.badge > 0 ? self.navigator.setAppBadge(data.badge) : self.navigator.clearAppBadge()).catch(() => undefined));
  }
  // An open app reloads the new payment and the bell without waiting for its next check.
  jobs.push(self.clients.matchAll({ type: 'window' }).then((all) => all.forEach((c) => c.postMessage({ type: 'tally:push' }))));
  event.waitUntil(Promise.all(jobs));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || '/notifications', self.location.origin);
  if (event.notification.data?.id) url.searchParams.set('n', event.notification.data.id); // marked read on arrival
  const target = url.href;
  event.waitUntil((async () => {
    const open = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of open) {
      if (new URL(c.url).origin === self.location.origin) {
        await c.focus();
        return c.navigate ? c.navigate(target) : undefined;
      }
    }
    return self.clients.openWindow(target);
  })());
});
