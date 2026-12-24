/* Trial page of the phone app (docs/work/2026-12-24-app-on-phone-and-tablet, step A): does an app installed from one
 * fixed https address reach Hestia at home over plain http, open without network, keep its shortcuts and its links?
 * Nothing leaves the device: the result is copied by hand. No data and no access code of Hestia is asked. */
(async () => {
  const italian = (navigator.language || '').toLowerCase().startsWith('it');
  const texts = italian ? await fetch('locales/it.json').then(r => r.json()).catch(() => ({})) : {};
  const tr = s => texts[s] || s;
  document.documentElement.lang = italian ? 'it' : 'en';
  const manifest = document.createElement('link');
  manifest.rel = 'manifest';
  manifest.href = italian ? 'locales/it.webmanifest' : 'app.webmanifest';
  document.head.append(manifest);

  const KEY = 'hestia-trial';
  const DEFAULT_HOME = 'http://hestia.local:19015';
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch { /* first run */ }
  const save = (k, v) => { saved[k] = v; localStorage.setItem(KEY, JSON.stringify(saved)); draw(); };
  const installed = matchMedia('(display-mode: standalone)').matches;
  const query = new URLSearchParams(location.search);
  let prompt = null;

  const steps = [
    { id: 'install', title: '1. Install the app', help: 'Then close this page and open Hestia from its new icon.', button: 'Install' },
    { id: 'home', title: '2. Reach home over wifi', help: 'On the home wifi. If the phone asks for the local network, accept.', button: 'Try home', input: true },
    { id: 'offline', title: '3. Without network', help: 'Turn on airplane mode, close the app and open it again from its icon.' },
    { id: 'notify', title: '4. Notifications', help: 'Press, accept, then touch the notification that arrives.', button: 'Send me one' },
    { id: 'shortcut', title: '5. An icon for each page', help: 'Hold the icon of Hestia, drag «Wardrobe» onto the home screen, then open it.' },
    { id: 'link', title: '6. Link from Telegram', help: 'Send the link to your Saved Messages, then touch it there: this app should open.', button: 'Send the link' },
  ];
  const box = document.getElementById('steps');
  for (const s of steps) {
    const el = document.createElement('section');
    const h = document.createElement('h2'), p = document.createElement('p');
    h.textContent = tr(s.title); p.textContent = tr(s.help); el.append(h, p);
    if (s.input) {
      s.field = Object.assign(document.createElement('input'), { value: saved.address || DEFAULT_HOME, inputMode: 'url', autocapitalize: 'off', spellcheck: false });
      s.field.setAttribute('aria-label', tr('Home address')); el.append(s.field);
    }
    if (s.button) {
      const b = document.createElement('button');
      b.textContent = tr(s.button); b.addEventListener('click', () => run[s.id](b)); el.append(b);
    }
    s.state = document.createElement('div'); s.state.className = 'state'; s.state.setAttribute('role', 'status'); el.append(s.state);
    box.append(el);
  }

  function draw() {
    document.getElementById('title').textContent = tr('Hestia on this device');
    document.getElementById('where').textContent = tr(installed ? 'Opened as an app' : 'Opened in the browser') + ' · ' + tr(navigator.onLine ? 'with network' : 'without network');
    document.getElementById('copy').textContent = tr('Copy the result');
    for (const s of steps) {
      const v = saved[s.id];
      s.state.textContent = v ? (v.ok ? tr('It works') : tr('It does not work')) + (v.note ? ` · ${v.note}` : '') : '';
      s.state.className = 'state ' + (v ? (v.ok ? 'ok' : 'bad') : '');
    }
  }

  async function permission() {
    try { return (await navigator.permissions.query({ name: 'local-network' })).state; } catch { return 'unknown'; }
  }
  const limit = (p, ms) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error('timeout')), ms))]);
  const attempt = async f => { const t = performance.now(); try { await limit(f(), 20000); return Math.round(performance.now() - t); } catch (e) { return String(e.message || e); } };

  const run = {
    async install() {
      if (prompt) { prompt.prompt(); prompt = null; return; }
      alertLine('install', tr('Use «Install app» in the menu of the browser.'));
    },
    async home(button) {
      const field = steps[1].field;
      let url;
      try { url = new URL(field.value.trim()); } catch { save('home', { ok: false, note: tr('Address not valid') }); return; }
      saved.address = url.origin; button.disabled = true;
      // `no-cors`: the installed Hestia does not know this page yet; an answer of any kind proves the way is open.
      const reach = () => fetch(url.origin + '/icon.svg', { mode: 'no-cors', cache: 'no-store', targetAddressSpace: 'local' });
      const first = await attempt(reach);
      const ok = typeof first === 'number';
      const again = ok ? await attempt(reach) : '-';
      const picture = ok ? await attempt(() => new Promise((yes, no) => { const i = new Image(); i.onload = yes; i.onerror = () => no(new Error('picture')); i.src = url.origin + '/icon.svg?t=' + Date.now(); })) : '-';
      const worker = ok ? await attempt(() => askWorker(url.origin + '/icon.svg')) : '-';
      saved.detail = { first, again, picture, worker, permission: await permission() };
      button.disabled = false;
      save('home', { ok, note: ok ? `${again} ms` : first });
    },
    async notify() {
      if ((await Notification.requestPermission()) !== 'granted') { save('notify', { ok: false, note: tr('Permission denied') }); return; }
      const reg = await navigator.serviceWorker.ready;
      await reg.showNotification('Hestia', { body: tr('Touch me to open the app.'), icon: 'icon-192.png', data: { url: './?from=notification' } });
    },
    async link() {
      const url = new URL('./?from=link', location.href).href;
      if (navigator.share) await navigator.share({ url }).catch(() => {}); else await navigator.clipboard.writeText(url);
    },
  };
  function alertLine(id, text) { const s = steps.find(x => x.id === id); s.state.textContent = text; }
  async function askWorker(url) {
    const reg = await navigator.serviceWorker.ready;
    return new Promise((yes, no) => {
      const c = new MessageChannel();
      c.port1.onmessage = e => (e.data === 'ok' ? yes() : no(new Error(e.data)));
      reg.active.postMessage({ reach: url }, [c.port2]);
    });
  }

  document.getElementById('copy').addEventListener('click', async e => {
    const report = { ...saved, installed, permission: await permission(), agent: navigator.userAgent, stored: await navigator.storage?.persisted?.().catch(() => null) };
    await navigator.clipboard.writeText(JSON.stringify(report));
    e.target.textContent = tr('Copied: paste it in the chat');
  });
  addEventListener('beforeinstallprompt', e => { e.preventDefault(); prompt = e; });
  addEventListener('appinstalled', () => save('install', { ok: true }));
  addEventListener('online', draw); addEventListener('offline', draw);

  await navigator.serviceWorker?.register('sw.js').catch(() => {});
  navigator.storage?.persist?.().catch(() => {});
  if (installed) saved.install = { ok: true };
  if (!navigator.onLine) saved.offline = { ok: installed, note: installed ? '' : tr('Opened in the browser') };
  const from = { shortcut: 'shortcut', link: 'link', notification: 'notify' }[query.get('from')];
  if (from) saved[from] = { ok: installed, note: installed ? '' : tr('Opened in the browser') };
  localStorage.setItem(KEY, JSON.stringify(saved));
  draw();
})();
