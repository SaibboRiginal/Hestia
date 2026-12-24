/* Hestia WebUI service worker (SPEC docs/work/2026-10-17-client-plugins §4.5b).
 * Offline = last seen app shell, plugin catalog, client settings and every plugin bundle.
 * - navigations: network first, cached shell when offline
 * - app assets (hashed js/css), plugin bundles (versioned by content): stale-while-revalidate
 * - SDK runtime (/plugins/_sdk/, same URL for every build): network first, cached copy only offline, so a new
 *   plugin bundle never meets an old SDK («does not provide an export named …»)
 * - catalog + settings reads: network first, last copy when offline
 * Everything else (/api/* writes, chat, images) goes straight to the network: no silent queue.
 * Web Push (brainstorm C15): Hermes sends {id, title, body, level, link:{module,page,params?}, pending}; a tap opens
 * the link's plugin page (or «Notifications»), focusing an open tab when there is one. No secret ever travels here. */
const SHELL = 'hestia-shell-v2';   // v2: drops the SDK copies cached by v1
const DATA = 'hestia-data-v2';

self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(['/', '/api/webui/manifest.webmanifest', '/icon.svg'])).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (![SHELL, DATA].includes(k)) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener('message', e => {
  if (e.data === 'logout') e.waitUntil(caches.delete(DATA));
});

// The access token travels in a header; cache keys must not depend on it.
const key = req => new Request(req.url, { method: 'GET' });

async function networkFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  try {
    const res = await fetch(req);
    if (res.ok) await cache.put(key(req), res.clone());
    return res;
  } catch {
    const hit = await cache.match(key(req));
    if (hit) return hit;
    throw new Error('offline');
  }
}

async function staleWhileRevalidate(req, cacheName, e) {
  const cache = await caches.open(cacheName);
  const hit = await cache.match(key(req));
  const fresh = fetch(req).then(res => { if (res.ok) return cache.put(key(req), res.clone()).then(() => res); return res; });
  if (hit) { e.waitUntil(fresh.catch(() => {})); return hit; }
  return fresh;
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  const p = url.pathname;

  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).then(res => {
      if (res.ok) { const copy = res.clone(); caches.open(SHELL).then(c => c.put('/', copy)); }
      return res;
    }).catch(async () => (await caches.match('/')) || Response.error()));
    return;
  }
  // The SDK keeps one URL across WebUI builds: always the server's copy while online.
  if (p.startsWith('/plugins/_sdk/')) {
    e.respondWith(networkFirst(req, DATA));
    return;
  }
  // Plugin bundles are versioned by the module (?v=<ui_version>, a hash of manifest + bundle).
  if (/^\/api\/webui\/plugins\/[^/]+\/bundle\//.test(p)) {
    e.respondWith(staleWhileRevalidate(req, DATA, e));
    return;
  }
  if (p === '/api/webui/plugins/catalog' || p === '/api/webui/central-settings/items') {
    e.respondWith(networkFirst(req, DATA));
    return;
  }
  if (!p.startsWith('/api/') && /\.(js|css|woff2?|svg|png|ico|webmanifest)$/.test(p)) {
    e.respondWith(staleWhileRevalidate(req, SHELL, e));
  }
});

self.addEventListener('push', e => {
  let n = {};
  try { n = e.data ? e.data.json() : {}; } catch { n = { body: e.data ? e.data.text() : '' }; }
  const title = n.title || 'Hestia';
  e.waitUntil(self.registration.showNotification(title, {
    body: n.body || '', tag: n.id ? `hestia-${n.id}` : undefined, icon: '/icon.svg', badge: '/icon.svg',
    requireInteraction: !!n.pending, data: { url: linkOf(n) },
  }));
});

function linkOf(n) {
  const l = n && n.link;
  if (l && l.module && l.page) {
    const qs = l.params && Object.keys(l.params).length ? '?' + new URLSearchParams(l.params).toString() : '';
    return `/p/${encodeURIComponent(l.module)}/${String(l.page).replace(/^\//, '')}${qs}`;
  }
  return '/p/hermes/notifications';
}

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || '/';
  e.waitUntil((async () => {
    const tabs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const tab = tabs.find(c => new URL(c.url).origin === self.location.origin);
    if (tab) {
      // A page opened before this worker cannot be sent elsewhere (the browser refuses): a new one opens.
      try { await tab.focus(); return await tab.navigate(url); } catch { /* below */ }
    }
    return self.clients.openWindow(url);
  })());
});
