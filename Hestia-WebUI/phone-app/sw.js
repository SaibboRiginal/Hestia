/* The worker of the app (docs/work/2026-12-24-app-on-phone-and-tablet, step E).
 * The published app is only a door: the pages are those of the owner's own Hestia, kept on the device by `hestia.js`
 * in the cache `hestia-site-<version>` and served from here, so they open without network and always fit the
 * installed version. A worker cannot reach the home network: what the pages ask of Hestia goes back to the page that
 * asked (`hestia.js`), which signs it and sends it to home or to the way from outside. */
importScripts('store.js');
const BASE = new URL('./', self.registration.scope).pathname;
const OWN = 'hestia-door-v1', DATA = 'hestia-data-v1', PICTURES = 'hestia-pictures-v1', STATE = 'hestia-state';
const FILES = ['index.html', 'google.html', 'google.js', 'connect.js', 'connect.css', 'hestia.js', 'store.js', 'app.webmanifest', 'locales/it.json', 'locales/it.webmanifest', 'icon-192.png', 'icon-512.png', 'permission.svg'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(OWN).then(c => c.addAll(FILES.map(f => new Request(f, { cache: 'reload' })))));
  self.skipWaiting();
});
self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    // Other pages may live at this same address: only this app's own old copies go.
    for (const k of await caches.keys()) if ((k.startsWith('hestia-door-') && k !== OWN) || (k.startsWith('hestia-data-') && k !== DATA) || k.startsWith('hestia-phone-')) await caches.delete(k);
    await self.clients.claim();
  })());
});

const site = async () => { const r = await (await caches.open(STATE)).match('site'); return r ? (await r.json()).version : ''; };
const own = async name => (await caches.open(OWN)).match(new URL(name, self.registration.scope).href);

// ── A question of a page, answered through that page ───────────────────────
async function ask(e, limit = 0) {
  // The page that is just being opened is not there yet for a moment.
  let page = e.clientId && await self.clients.get(e.clientId);
  for (let i = 0; !page && i < 20; i++) { await new Promise(r => setTimeout(r, 25)); page = e.clientId && await self.clients.get(e.clientId); }
  if (!page) throw new Error('no page');
  const url = new URL(e.request.url);
  const body = ['GET', 'HEAD'].includes(e.request.method) ? null : await e.request.clone().arrayBuffer();
  const line = new MessageChannel();
  const answer = new Promise((yes, no) => {
    line.port1.onmessage = m => (m.data ? yes(m.data) : no(new Error('not connected')));
    if (limit) setTimeout(() => no(new Error('late')), limit);
  });
  page.postMessage({ ask: { method: e.request.method, path: url.pathname + url.search, headers: [...e.request.headers], body } }, [line.port2, ...(body ? [body] : [])]);
  const a = await answer;
  return new Response([204, 205, 304].includes(a.status) ? null : a.body, { status: a.status, headers: a.headers });
}

/* What a page needs to appear: the live answer has a moment, then the last one kept opens the page and the live one
 * is there for the next time. */
async function soon(e, ms) {
  const cache = await caches.open(DATA), url = new URL(e.request.url);
  url.searchParams.delete('token');
  const live = ask(e).then(async r => {
    // Texts without the assistant's name = settings that did not answer: English for a moment, never the copy to keep.
    if (r.ok && url.pathname.includes('/i18n') && !(await r.clone().text()).includes('"assistant"')) return (await cache.match(url.href)) || r;
    if (r.ok) {
      if (url.searchParams.has('v')) for (const k of await cache.keys()) if (k.url.split('?')[0] === url.href.split('?')[0]) await cache.delete(k);   // the version before
      await cache.put(url.href, r.clone());
    }
    return r;
  });
  const kept = await cache.match(url.href);
  if (!kept) return live;
  e.waitUntil(live.catch(() => {}));
  return Promise.race([live.catch(() => kept), new Promise(yes => setTimeout(() => yes(kept), ms))]);
}
const FIRST = ['/api/webui/i18n.js', '/api/webui/i18n', '/api/webui/auth/access', '/api/webui/setup/state', '/api/webui/plugins/catalog', '/api/webui/central-settings/items'];

// ── Pictures (clothes, products): kept only for the modules that let a device keep something ──
const DAY = 86_400_000, ROOM = 300 * 1024 * 1024;
async function mayKeep(module) {
  const kept = await (await caches.open(DATA)).match(self.location.origin + '/api/webui/plugins/catalog');
  const list = kept ? (await kept.json()).contributions?.webui?.bundle || [] : [];
  return list.some(b => b.module === module && b.offline);
}
async function picture(e, module) {
  const cache = await caches.open(PICTURES), url = new URL(e.request.url);
  url.searchParams.delete('token');
  const kept = await cache.match(url.href);
  const live = async () => {
    const r = await ask(e);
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

const RULES = "default-src 'self'; script-src 'self' 'unsafe-inline' blob:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
  + "connect-src 'self' http: https: ws: wss:; img-src 'self' data: blob: https:; media-src 'self' blob: data:; frame-src 'none'; object-src 'none'; base-uri 'self'";

async function open(url) {
  const version = await site();
  if (version && !url.searchParams.has('connect')) {
    const page = await (await caches.open('hestia-site-' + version)).match('/index.html');
    if (page) return new Response(page.body, { headers: { 'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': RULES } });
  }
  return own('index.html');
}

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin) return;
  if (e.request.mode === 'navigate' && url.pathname === BASE + 'google.html') { e.respondWith(own('google.html').then(r => r || fetch(e.request))); return; }
  if (e.request.mode === 'navigate') { e.respondWith(open(url)); return; }
  const inside = url.pathname.startsWith(BASE) ? url.pathname.slice(BASE.length) : '';
  if (FILES.includes(inside)) { e.respondWith(own(inside).then(r => r || fetch(e.request))); return; }
  const path = inside ? '/' + inside : url.pathname;
  const image = /^\/api\/webui\/plugins\/([^/]+)\/image$/.exec(path);
  if (image && e.request.method === 'GET') { e.respondWith(picture(e, decodeURIComponent(image[1])).catch(() => Response.error())); return; }
  if (path.startsWith('/api/') || path === '/health') {
    const bundle = /^\/api\/webui\/plugins\/[^/]+\/bundle\//.test(path);
    e.respondWith((e.request.method === 'GET' && (bundle || FIRST.includes(path)) ? soon(e, bundle ? 0 : 400) : ask(e)).catch(() => Response.error()));
    return;
  }
  e.respondWith((async () => {
    const version = await site();
    // The version before stays until the next one: a page still open may ask for its pieces.
    return (version && await (await caches.open('hestia-site-' + version)).match(path)) || (await caches.match(path)) || Response.error();
  })());
});

self.addEventListener('message', e => {
  if (e.data === 'logout') e.waitUntil(Promise.all([caches.delete(DATA), caches.delete(PICTURES)]));
});

// ── Notifications (same contract as the site's worker: {id, title, body, link, pending}) ──
self.addEventListener('push', e => {
  let n = {};
  try { n = e.data ? e.data.json() : {}; } catch { n = { body: e.data ? e.data.text() : '' }; }
  e.waitUntil((async () => {
    const way = n.link?.module === 'webui' && n.link.page === 'way' ? n.link.params?.way : '';
    if (way) {
      await hestiaStore.set('way-in', way);              // checked by the page: it knows Hestia's signature
      for (const c of await self.clients.matchAll({ type: 'window', includeUncontrolled: true })) c.postMessage({ way });
    }
    await self.registration.showNotification(n.title || 'Hestia', {
      body: n.body || '', tag: way ? 'hestia-way' : n.id ? `hestia-${n.id}` : undefined, icon: 'icon-192.png', badge: 'icon-192.png',
      requireInteraction: !!n.pending, data: { url: way ? './' : linkOf(n) },
    });
  })());
});
function linkOf(n) {
  const l = n.link;
  if (!l?.module || !l.page) return './p/hermes/notifications';
  const more = l.params && Object.keys(l.params).length ? '?' + new URLSearchParams(l.params) : '';
  return `./p/${encodeURIComponent(l.module)}/${String(l.page).replace(/^\//, '')}${more}`;
}
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || './', self.registration.scope).href;
  e.waitUntil((async () => {
    const open = (await self.clients.matchAll({ type: 'window', includeUncontrolled: true })).find(c => c.url.startsWith(self.registration.scope));
    if (open) {
      try { await open.focus(); if (!url.endsWith(BASE)) await open.navigate(url); return; } catch { /* a new one */ }
    }
    await self.clients.openWindow(url);
  })());
});
