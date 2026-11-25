/* Tally service worker (SRS 4.18, REQ-PWA-02..04 and REQ-NOT-03).
 *
 * - App shell: pages are fetched from the network first and fall back to the last copy, so the app
 *   opens (and shows "offline") without a connection. Hashed build files are cached for good.
 * - Nothing from the API is cached: balances must never be stale or left on a shared phone.
 * - Push: shows the notification Tally sent and opens the right screen when it's tapped.
 */
const VERSION = 'tally-v1';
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
  if (req.mode === 'navigate') {
    event.respondWith((async () => {
      try {
        const res = await fetch(req);
        const copy = res.clone();
        caches.open(VERSION).then((c) => c.put('/', copy));
        return res;
      } catch {
        return (await caches.match('/')) || Response.error();
      }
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
  event.waitUntil(self.registration.showNotification(title, {
    body: data.body || '',
    icon: '/icons/icon-192.png',
    badge: '/icons/badge-96.png',
    tag: data.id ? `tally-${data.id}` : data.tag,
    data: { url: data.url || '/notifications', id: data.id },
  }));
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
