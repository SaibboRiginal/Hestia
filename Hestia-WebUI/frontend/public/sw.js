/* Hestia WebUI service worker (SPEC docs/work/2026-10-17-client-plugins §4.5b).
 * Offline = last seen app shell, plugin catalog, client settings and every plugin bundle.
 * - navigations: network first, cached shell when offline
 * - app assets (hashed js/css), plugin bundles (versioned by content): stale-while-revalidate
 * - SDK runtime (/plugins/_sdk/, same URL for every build): network first, cached copy only offline, so a new
 *   plugin bundle never meets an old SDK («does not provide an export named …»)
 * - catalog, settings, texts, access and setup state: network first, last copy when offline or when nobody answers
 * - every file of the site, asked for by the page while there is a network ('take'): a page never opened opens too
 * - pictures of the modules that let a device keep something: the copy at once, read again after a day
 * Everything else (/api/* writes, chat, images) goes straight to the network: no silent queue.
 * Web Push (brainstorm C15): Hermes sends {id, title, body, level, link:{module,page,params?}, pending}; a tap opens
 * the link's plugin page (or «Notifications»), focusing an open tab when there is one. No secret ever travels here. */
const SHELL = 'hestia-shell-v2';   // v2: drops the SDK copies cached by v1
const DATA = 'hestia-data-v2';
const PICTURES = 'hestia-pictures-v1';
const DAY = 86_400_000, ROOM = 300 * 1024 * 1024;

self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(['/', '/api/webui/manifest.webmanifest', '/icon.svg'])).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (![SHELL, DATA, PICTURES].includes(k)) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener('message', e => {
  if (e.data === 'logout') e.waitUntil(Promise.all([caches.delete(DATA), caches.delete(PICTURES)]));
  if (e.data === 'take') e.waitUntil(takeFiles().catch(() => {}));
});

/* Every file of this version, so a page never opened is here too; those of the versions before leave. */
let taking = null;
function takeFiles() {
  return taking ??= (async () => {
    const said = JSON.parse((await (await fetch('/api/webui/app/files')).json()).signed);
    const cache = await caches.open(SHELL), files = said.files.map(f => f[0]).filter(f => f !== '/index.html' && !/\.map$/.test(f));
    const known = new Set(files.map(f => new URL(f, self.location.origin).href));
    for (const f of files) {
      if (/-[A-Z0-9]{8}\.(js|css)$/.test(f) && await cache.match(f)) continue;       // the others keep their name when they change (the SDK)
      const r = await fetch(f);
      if (r.ok) await cache.put(new URL(f, self.location.origin).href, r);
    }
    for (const k of await cache.keys()) if (/-[A-Z0-9]{8}\.(js|css)$/.test(new URL(k.url).pathname) && !known.has(k.url)) await cache.delete(k);
  })().finally(() => { taking = null; });
}

// ── Pictures (clothes, products): kept only for the modules that let a device keep something ──
async function mayKeep(module) {
  const kept = await (await caches.open(DATA)).match(self.location.origin + '/api/webui/plugins/catalog');
  return !!kept && ((await kept.json()).contributions?.webui?.bundle || []).some(b => b.module === module && b.offline);
}
async function picture(e, module) {
  const cache = await caches.open(PICTURES), url = new URL(e.request.url);
  url.searchParams.delete('token');
  const kept = await cache.match(url.href);
  const live = async () => {
    const r = await fetch(e.request);
    if (!r.ok || !await mayKeep(module)) { if (r.status === 404) await cache.delete(url.href); return r; }
    const body = await r.arrayBuffer(), type = r.headers.get('Content-Type') || '';
    await cache.delete(url.href);                            // put again it goes to the end: the oldest leave first
    await cache.put(url.href, new Response(body, { headers: { 'Content-Type': type, 'X-Kept-At': String(Date.now()), 'X-Size': String(body.byteLength) } }));
    e.waitUntil(makeRoom());
    return new Response(body, { headers: { 'Content-Type': type } });
  };
  if (!kept) return live();
  if (Date.now() - Number(kept.headers.get('X-Kept-At')) > DAY) e.waitUntil(live().catch(() => {}));
  return kept;
}
let tidying = 0;
async function makeRoom() {
  if (Date.now() - tidying < 60_000) return;
  tidying = Date.now();
  const cache = await caches.open(PICTURES);
  let room = ROOM;
  for (const k of (await cache.keys()).reverse()) {
    room -= Number((await cache.match(k))?.headers.get('X-Size')) || 0;
    if (room < 0) await cache.delete(k);
  }
}

// The access token travels in a header; cache keys must not depend on it.
const key = req => new Request(req.url, { method: 'GET' });

async function networkFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  try {
    const res = await fetch(req);
    // Through a tunnel, «nobody is there» arrives as an error page of the one in the middle: the copy is better.
    if (res.status >= 502) return (await cache.match(key(req))) || res;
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

const FIRST = ['/api/webui/plugins/catalog', '/api/webui/central-settings/items', '/api/webui/i18n.js', '/api/webui/i18n', '/api/webui/auth/access', '/api/webui/setup/state'];

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  const p = url.pathname;

  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).then(async res => {
      if (res.status >= 502) return (await caches.match('/')) || res;
      if (res.ok) { const copy = res.clone(); caches.open(SHELL).then(c => c.put('/', copy)); }
      return res;
    }).catch(async () => (await caches.match('/')) || Response.error()));
    return;
  }
  // The SDK keeps one URL across WebUI builds: always the server's copy while online.
  if (p.startsWith('/plugins/_sdk/')) {
    e.respondWith(networkFirst(req, SHELL));
    return;
  }
  // Plugin bundles are versioned by the module (?v=<ui_version>, a hash of manifest + bundle).
  if (/^\/api\/webui\/plugins\/[^/]+\/bundle\//.test(p)) {
    e.respondWith(staleWhileRevalidate(req, DATA, e));
    return;
  }
  const image = /^\/api\/webui\/plugins\/([^/]+)\/image$/.exec(p);
  if (image) { e.respondWith(picture(e, decodeURIComponent(image[1]))); return; }
  if (FIRST.includes(p)) {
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
