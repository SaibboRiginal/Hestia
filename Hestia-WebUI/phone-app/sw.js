/* The app opens from the device first, the network refreshes it after: a tap never waits. */
const CACHE = 'hestia-phone-v1';
const FILES = ['./', 'app.css', 'app.js', 'app.webmanifest', 'locales/it.json', 'locales/it.webmanifest', 'icon-192.png', 'icon-512.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)));
  self.skipWaiting();
});
self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    // Other pages may live on this same address: only this app's own old copies go.
    for (const k of await caches.keys()) if (k.startsWith('hestia-phone-') && k !== CACHE) await caches.delete(k);
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== self.location.origin) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const key = e.request.mode === 'navigate' ? new URL('./', self.registration.scope).href : e.request;
    const hit = await cache.match(key);
    const fresh = fetch(e.request).then(r => { if (r.ok) cache.put(key, r.clone()); return r; });
    if (!hit) return fresh;
    e.waitUntil(fresh.catch(() => {}));
    return hit;
  })());
});
self.addEventListener('message', e => {
  if (!e.data?.reach || !e.ports[0]) return;
  fetch(e.data.reach, { mode: 'no-cors', cache: 'no-store' }).then(() => e.ports[0].postMessage('ok'), x => e.ports[0].postMessage(String(x.message || x)));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || './', self.registration.scope).href;
  e.waitUntil(self.clients.openWindow(url));
});
