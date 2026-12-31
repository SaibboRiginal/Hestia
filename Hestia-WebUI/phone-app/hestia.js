/* The line between the app and Hestia (docs/work/2026-12-24-app-on-phone-and-tablet). Runs before the pages:
 * - finds Hestia: home first (plain http in the home network, by name and by number: many phones do not find
 *   «hestia.local»), else the way from outside (its address changes, it
 *   arrives signed). Each time Hestia proves who she is with her key: another computer with her name is not followed;
 * - signs every request with the key of this device, that nobody can read out of it, and answers the worker;
 * - keeps on the device the pages of the installed version, each file checked against the signed list. */
(() => {
  const store = self.hestiaStore;
  const BASE = new URL('./', document.currentScript.src).pathname;
  const HOME = 'http://hestia.local:19015';
  const enc = new TextEncoder();
  const b64 = b => btoa(String.fromCharCode(...new Uint8Array(b)));
  const bytes = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
  const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
  const once = () => hex(crypto.getRandomValues(new Uint8Array(16)));
  const EC = { name: 'ECDSA', namedCurve: 'P-256' }, SIGN = { name: 'ECDSA', hash: 'SHA-256' };

  const mem = { home: HOME, lan: '', way: null, hestia: '', device: '', bot: '', version: '', language: '' };
  let now = null;                 // { url, place, late }: where Hestia answers
  let looking = null, installing = null;
  let told = '', open = false;       // open = the way from outside answers now

  const loaded = (async () => {
    for (const k of Object.keys(mem)) mem[k] = (await store.get(k).catch(() => undefined)) ?? mem[k];
    const hash = new URLSearchParams(location.hash.slice(1));
    const given = hash.get('way') || await store.get('way-in').catch(() => '');
    if (hash.get('way')) history.replaceState(history.state, '', location.pathname + location.search);
    if (given) await take(given);
  })();
  /** An address of the home network as a number: it may change with the router, so it is one more try, never the only one. */
  const numbered = url => { try { const u = new URL(url); return u.protocol === 'http:' && /^\d+(\.\d+){3}$/.test(u.hostname) ? u.origin : ''; } catch { return ''; } };
  /** Of the internet and not of home: it is the way from outside, whoever types it. */
  const outer = u => u.protocol === 'https:' || (u.hostname.includes('.') && !u.port && !numbered(u.href) && !/\.(local|lan|home|internal)$/.test(u.hostname));
  const save = async (k, v) => { mem[k] = v; await store.set(k, v); };

  // ── Hestia's signature ───────────────────────────────────────────────────
  async function read(sealed, kind) {
    const key = mem.hestia || sealed.key;                       // the first time her key is learned, then never changed
    if (!key) throw new Error('unknown');
    const pub = await crypto.subtle.importKey('spki', bytes(key), EC, false, ['verify']);
    if (!await crypto.subtle.verify(SIGN, pub, bytes(sealed.sign), enc.encode(sealed.signed))) throw new Error('signature');
    const said = JSON.parse(sealed.signed);
    if (said.kind !== kind) throw new Error('signature');
    return { said, key };
  }
  /** A new address outside home: from a push, a link of Telegram, or Hestia herself. */
  async function take(word) {
    try {
      const sealed = typeof word === 'string' ? JSON.parse(new TextDecoder().decode(bytes(word))) : word;
      if (mem.hestia) await keep(sealed);
      else if (/^https:\/\/[^/@]+$/.test(JSON.parse(sealed.signed).url)) await save('way', JSON.parse(sealed.signed).url);     // first time ever: the page shows it before following it
      await store.set('way-in', undefined);
    } catch { await store.set('way-in', undefined).catch(() => {}); }
  }
  async function keep(sealed) {
    const { said } = await read(sealed, 'way');
    if (said.until > Date.now() && /^https:\/\/[^/@]+$/.test(said.url)) await save('way', said.url);
  }

  // ── Where she answers ────────────────────────────────────────────────────
  const reach = (url, path, init = {}, ms = 0) => fetch(url + path, {
    cache: 'no-store', credentials: 'omit', ...init, ...(/^http:\/\/(?!localhost|127\.)/.test(url) ? { targetAddressSpace: 'local' } : {}),
    ...(ms ? { signal: AbortSignal.timeout(ms) } : {}),
  });
  async function knock(url, place, ms) {
    const word = once();
    const r = await reach(url, `/api/webui/app/about?ask=${word}`, {}, ms);
    if (r.status === 404 || r.status === 401) throw new Error('old');
    const { said, key } = await read(await r.json(), 'here');
    if (said.ask !== word || said.host !== new URL(url).host) throw new Error('signature');
    return { url, place, key, version: said.version, late: said.time - Date.now() };
  }
  /** One look at a time. `why` tells what went wrong at home, for the first connection. */
  function look() {
    return looking ??= (async () => {
      await loaded;
      let why = '';
      const home = Promise.any([...new Set([mem.home, mem.lan].filter(Boolean))].map(u => knock(u, 'home', 4000).catch(e => {
        const said = String(e.message || e);
        if (!why || said === 'old' || said === 'signature') why = said;      // «somebody answered» says more than «nobody»
        throw e;
      }))).catch(e => { api.why = why; throw e; });
      const ways = [home];
      if (mem.way) ways.push(knock(mem.way, 'outside', 9000).then(async w => { await new Promise(r => setTimeout(r, 350)); return w; }));
      let found = null;
      try { found = await Promise.any(ways); } catch { /* nobody */ }
      if (found && !mem.hestia) await save('hestia', found.key);
      const was = now;
      now = found;
      looking = null;
      if (found?.place === 'outside') void home.then(h => { now = h; tell(); }, () => {});
      tell();
      if (found && was?.url !== found.url) void after(found);
      return !!found;
    })();
  }
  /** Connected: the newest address outside home, and the pages when Hestia was updated. */
  async function after(found) {
    if (mem.device) try {
      const r = await send('GET', '/api/webui/app/way');
      if (r.ok) { const d = await r.json(); open = !!d.way; if (numbered(d.home)) await save('lan', numbered(d.home)); if (d.way) await keep(d.way); if (d.bot) await save('bot', d.bot); }
    } catch { /* next time */ }
    if (mem.version && found.version && found.version !== mem.version) await install().catch(() => {});
  }
  function tell() {
    const place = api.place;
    if (place === told) return;
    told = place;
    dispatchEvent(new CustomEvent('hestia-place', { detail: place }));
  }
  const again = () => { if (!document.hidden) void look(); };
  addEventListener('online', again);
  addEventListener('offline', () => { now = null; tell(); });
  navigator.connection?.addEventListener?.('change', again);
  document.addEventListener('visibilitychange', async () => {
    if (document.hidden) return;
    const given = await store.get('way-in').catch(() => '');
    if (given) await take(given);
    if (!now || given) void look();
  });

  // ── A request ────────────────────────────────────────────────────────────
  async function send(method, path, headers = [], body = null, ms = 0) {
    if (!now) throw new Error('not connected');
    const h = new Headers(headers);
    if (mem.device) {
      const { privateKey } = await store.get('key'), at = String(Date.now() + (now?.late || 0)), word = once();
      const hash = hex(await crypto.subtle.digest('SHA-256', body || new Uint8Array()));
      const text = ['hestia-1', mem.device, method, path, hash, at, word].join('\n');
      h.set('X-Device', mem.device); h.set('X-Device-Time', at); h.set('X-Device-Once', word);
      h.set('X-Device-Sign', b64(await crypto.subtle.sign(SIGN, privateKey, enc.encode(text))));
    }
    return reach(now.url, path, { method, headers: h, body }, ms);
  }
  async function call({ method, path, headers, body }) {
    if (!now) await (looking || (navigator.onLine ? look() : null));
    if (!now) throw new Error('not connected');
    try { return await send(method, path, headers, body); }
    catch (e) {
      now = null;                                              // moved from home to outside, or gone
      if (!await look() || method !== 'GET') throw e;            // a write is never sent twice from here
      return send(method, path, headers, body);
    }
  }
  if (navigator.serviceWorker) {
    navigator.serviceWorker.addEventListener('message', async e => {
      if (e.data?.way) { await take(e.data.way); void look(); }
      if (!e.data?.ask) return;
      const port = e.ports[0];
      try {
        const r = await call(e.data.ask), body = await r.arrayBuffer();
        port.postMessage({ status: r.status, headers: [...r.headers].filter(([k]) => k !== 'content-encoding' && k !== 'content-length'), body }, [body]);
      } catch { port.postMessage(null); }
    });
    navigator.serviceWorker.startMessages();
  }
  // The chat's socket is opened by the page itself: same address, but where Hestia answers now.
  const Socket = self.WebSocket;
  self.WebSocket = class extends Socket {
    constructor(url, protocols) {
      const u = new URL(url, location.href);
      if (u.host === location.host && now) { const h = new URL(now.url); u.protocol = h.protocol === 'https:' ? 'wss:' : 'ws:'; u.host = h.host; if (!h.port) u.port = ''; }
      super(u.href, protocols || []);
    }
  };
  // A plain link of a page («/p/…») stays inside the app.
  for (const kind of ['click', 'auxclick']) addEventListener(kind, e => {
    const a = e.composedPath().find(x => x instanceof HTMLAnchorElement), to = a?.getAttribute('href') || '';
    if (to.startsWith('/') && !to.startsWith('//') && !to.startsWith(BASE)) a.setAttribute('href', BASE + to.slice(1));
  }, true);

  // ── The pages on the device ──────────────────────────────────────────────
  function install(progress = () => {}) {
    return installing ??= (async () => {
      const r = await reach(now.url, '/api/webui/app/files', {}, 20000);
      const { said } = await read(await r.json(), 'files');
      await reach(now.url, '/api/webui/i18n', {}, 8000).then(x => x.json()).then(d => save('language', d.language || 'en')).catch(() => {});
      const state = await caches.open('hestia-state');
      const old = await state.match('site').then(x => x?.json());
      const name = 'hestia-site-' + said.version, cache = await caches.open(name);
      const total = said.files.reduce((n, f) => n + f[2], 0);
      let got = 0;
      const queue = [...said.files];
      const one = async () => {
        for (let f; (f = queue.shift());) {
          const [path, sha, size] = f;
          if (!await cache.match(path)) {
            const same = old?.files?.[path] === sha && await (await caches.open('hestia-site-' + old.version)).match(path);
            const type = same ? same.headers.get('Content-Type') : '';
            let data, kind = type;
            if (same) data = await same.arrayBuffer();
            else {
              const a = await reach(now.url, path, {}, 60000);
              if (!a.ok) throw new Error('file');
              data = await a.arrayBuffer(); kind = a.headers.get('Content-Type') || 'application/octet-stream';
              if (hex(await crypto.subtle.digest('SHA-256', data)) !== sha) throw new Error('signature');
              if (path === '/index.html') data = enc.encode(door(new TextDecoder().decode(data)));
            }
            await cache.put(path, new Response(data, { headers: { 'Content-Type': kind } }));
          }
          got += size; progress(total ? got / total : 1);
        }
      };
      await Promise.all(Array.from({ length: 5 }, one));
      await state.put('site', new Response(JSON.stringify({ version: said.version, files: Object.fromEntries(said.files.map(f => [f[0], f[1]])) })));
      await save('version', said.version);
      for (const k of await caches.keys()) if (k.startsWith('hestia-site-') && k !== name && k !== 'hestia-site-' + old?.version) await caches.delete(k);
      dispatchEvent(new CustomEvent('hestia-updated'));
      return said.version;
    })().finally(() => { installing = null; });
  }
  /** The site's own first page, living inside the app: its address, its manifest, this line before everything. */
  const door = html => html
    .replace('<base href="/">', `<base href="${BASE}"><script src="${BASE}store.js"></script><script src="${BASE}hestia.js"></script>`)
    .replace('/api/webui/manifest.webmanifest', BASE + manifest());
  const manifest = () => (/^it\b/.test(mem.language || navigator.language || '') ? 'locales/it.webmanifest' : 'app.webmanifest');

  // ── For the pages ────────────────────────────────────────────────────────
  const api = self.hestiaApp = {
    base: BASE, why: '',
    ready: loaded,
    get place() { return now ? now.place : 'off'; },
    get home() { return now?.place === 'home' ? now.url : mem.home; },
    get way() { return mem.way; },
    get open() { return open; },
    get device() { return mem.device; },
    get known() { return !!mem.hestia; },
    get installed() { return !!mem.version; },
    get bot() { return mem.bot; },
    look: () => (looking || look()),
    async setHome(url) {
      await loaded;
      const u = new URL(url);
      if (outer(u)) await save('way', 'https://' + u.host); else await save('home', u.origin);
      now = null;
      return look();
    },
    async setHomeQuiet(url) {
      const u = new URL(url);
      if (!/^https?:$/.test(u.protocol) || mem.hestia) return;
      if (numbered(url)) await save('lan', numbered(url)); else await save(outer(u) ? 'way' : 'home', u.origin);
    },
    /** Another Hestia: everything of the one before goes. */
    async restart() {
      for (const k of ['hestia', 'device', 'key', 'lan', 'way', 'way-in', 'bot', 'version']) await save(k, undefined);
      for (const k of await caches.keys()) if (/^hestia-(site-|state|data-|pictures-)/.test(k)) await caches.delete(k);
      now = null; mem.way = null; mem.lan = mem.hestia = mem.device = mem.bot = mem.version = '';
    },
    install,
    /** The public half of this device's key, made the first time; the other half cannot leave it. */
    async key() {
      let pair = await store.get('key');
      if (!pair) { pair = await crypto.subtle.generateKey(EC, false, ['sign', 'verify']); await store.set('key', pair); }
      return b64(await crypto.subtle.exportKey('spki', pair.publicKey));
    },
    async recognised(id) { await save('device', id); if (now) void after(now); },
    async forget() { await save('device', ''); await store.set('key', undefined); },
    async ticket() {
      if (!now) await look();
      const r = await send('POST', '/api/webui/devices/ticket', [], null, 10000);
      return r.ok ? (await r.json()).ticket : '';
    },
    /** From home, before going out: opens the way and keeps its address. */
    async prepare() {
      const r = await send('POST', '/api/webui/app/way', [], null, 90000), d = r.ok ? await r.json() : {};
      if (d.bot) await save('bot', d.bot);
      if (d.way) await keep(d.way);
      return (open = !!d.way);
    },
    /** The bot opens the way when nobody answers: one tap on «Start» there. */
    get ask() { return mem.bot ? `https://t.me/${mem.bot}?start=connect` : ''; },
  };
  // The first time the owner starts it: the phone asks for a permission, better with the explanation in front.
  void loaded.then(() => { if (mem.hestia) void look(); });
})();
