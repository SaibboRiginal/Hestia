/* The first connection of this device to the owner's Hestia, then never seen again: from there on the app opens with
 * her pages (sw.js). Opened again with `?connect` to change address or to start over. */
(async () => {
  const app = self.hestiaApp, main = document.getElementById('main');
  await navigator.serviceWorker?.register('sw.js').catch(() => {});
  navigator.storage?.persist?.().catch(() => {});
  await app.ready;
  const q = new URLSearchParams(location.search);
  const language = q.get('lang') || localStorage.getItem('hestia-language') || (navigator.languages || []).map(l => l.slice(0, 2)).find(l => l === 'it' || l === 'en') || 'en';
  localStorage.setItem('hestia-language', language);
  const texts = language === 'it' ? await fetch('locales/it.json').then(r => r.json()).catch(() => ({})) : {};
  const tr = (s, v) => (texts[s] || s).replace('{0}', v ?? '');
  document.documentElement.lang = language;
  document.head.append(Object.assign(document.createElement('link'), { rel: 'manifest', href: language === 'it' ? 'locales/it.webmanifest' : 'app.webmanifest' }));
  if (q.get('home')) await app.setHomeQuiet(q.get('home')).catch(() => {});

  const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const show = (...kids) => main.replaceChildren(...kids);
  const title = t => el('h2', { textContent: tr(t) });
  const text = (t, cls = '') => el('p', { textContent: tr(t), className: cls });
  const button = (t, run, cls = '') => el('button', { textContent: tr(t), className: cls, onclick: run });
  const go = () => location.replace('./');

  const field = el('input', { value: app.home, inputMode: 'url', autocapitalize: 'off', spellcheck: false });
  field.setAttribute('aria-label', tr('Home address'));
  const address = () => el('details', {}, el('summary', { textContent: tr('The address of Hestia is another one') }), field);

  let prompt = null;
  const standalone = matchMedia('(display-mode: standalone)').matches;
  addEventListener('beforeinstallprompt', e => { e.preventDefault(); prompt = e; if (at === 'start') start(); });
  let at = '';

  function start(problem = '') {
    at = 'start';
    const outside = app.way && !app.known;
    show(...[
      title('Connect this device'),
      problem && text(problem, 'bad'),
      outside ? el('p', { textContent: tr('Hestia is at {0}', new URL(app.way).host) }) : text('Do it once, on the wifi of your home. The phone asks a permission like this one: tap «Allow».'),
      outside && q.get('home') && text('If you are on the wifi of your home, the phone may ask a permission like this one: tap «Allow».'),
      (!outside || q.get('home')) && el('img', { className: 'picture', src: 'permission.svg', alt: '' }),
      button('Connect', connect, 'main'),
      prompt && !standalone && button('Put the icon on the home screen', async () => { const p = prompt; prompt = null; await p.prompt(); start(); }),
      !outside && address(),
    ].filter(Boolean));
  }

  async function connect() {
    at = 'busy';
    const typed = field.value.trim();
    show(title('I look for Hestia…'), el('progress'));
    let ok = false;
    try { ok = typed && typed !== app.home ? await app.setHome(typed.includes('://') ? typed : 'http://' + typed) : await app.look(); }
    catch { return start('This address is not right.'); }
    if (!ok) {
      if (app.why === 'old') return start('Hestia answers, but this version does not know the app yet: update it first.');
      if (app.why === 'signature') return other();
      return start(app.way && !app.known ? 'This address of Hestia does not answer: it changes every time she starts again. Ask her for the new link in the chat or on Telegram, and open it from here.'
        : 'I did not find Hestia. At home: check the wifi and that you tapped «Allow». Outside home: write «connect me» to her on Telegram and open the link from this phone.');
    }
    const bar = el('progress', { max: 1, value: 0 });
    show(title('I bring your pages on this device…'), bar, text('It happens only now: from here on they open at once, without network too.'));
    try { await app.install(n => { bar.value = n; }); go(); }
    catch { start('The connection was interrupted. Try again.'); }
  }

  function other() {
    show(title('This is another Hestia'), text('Her key is not the one this device knows. If you installed Hestia again it is normal: start over. If you did not, do not go on.'),
      button('Start over', async () => { await app.restart(); start(); }, 'main'), button('Back', () => start()));
  }

  if (q.has('connect') && app.installed) {
    show(title('This device is connected'), el('p', { textContent: tr('Hestia at home: {0}', app.home) }), button('Open Hestia', go, 'main'),
      address(), button('Use this address', connect), button('Start over', async () => { await app.restart(); start(); }));
  } else if (app.installed) go(); else start();
})();
