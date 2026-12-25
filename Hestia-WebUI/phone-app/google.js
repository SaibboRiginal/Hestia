/* The page Google opens after the owner said yes (docs/work/2026-12-24-real-test-fixes). Google accepts only a fixed
 * public https address, while Hestia lives in a home network: this page reads in `state` where the owner has the site
 * open and brings them back there with Google's answer. It keeps and sends nothing: without the secret and the proof
 * that stay in Hestia, the answer is worth nothing. */
(async () => {
  const main = document.getElementById('main'), q = new URLSearchParams(location.search);
  const said = (() => {
    try { return JSON.parse(atob((q.get('state') || '').split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))) || {}; } catch { return {}; }
  })();
  const language = said.l || (navigator.languages || []).map(l => l.slice(0, 2)).find(l => l === 'it' || l === 'en') || 'en';
  const texts = language === 'it' ? await fetch('locales/it.json').then(r => r.json()).catch(() => ({})) : {};
  const tr = s => texts[s] || s;
  document.documentElement.lang = language;

  const el = (tag, props) => Object.assign(document.createElement(tag), props);
  const title = t => el('h2', { textContent: tr(t) }), text = t => el('p', { textContent: tr(t) });
  const button = (t, run) => el('button', { textContent: tr(t), className: 'main', onclick: run });

  /** Where the site is open, only an address of a site: never a script, a file or one with a name and password. */
  const site = (() => {
    try {
      const u = new URL(String(said.o || ''));
      if (!/^https?:$/.test(u.protocol) || u.username || u.password) return null;
      u.search = u.hash = '';
      if (!u.pathname.endsWith('/')) u.pathname += '/';
      return u;
    } catch { return null; }
  })();
  /** At home, or this same app: gone to at once. Any other place is shown first, and the owner decides. */
  const own = u => {
    const h = u.hostname, folder = new URL('./', location.href);
    if (u.origin === location.origin) return u.pathname === folder.pathname;
    if (h === 'localhost' || h === '[::1]' || !h.includes('.') && !h.startsWith('[') || /\.(local|localhost|lan|home|internal|home\.arpa)$/.test(h) || /^\[f[cd]/.test(h)) return true;
    const n = /^\d+\.\d+\.\d+\.\d+$/.test(h) ? h.split('.').map(Number) : null;
    return !!n && (n[0] === 10 || n[0] === 127 || n[0] === 192 && n[1] === 168 || n[0] === 172 && n[1] >= 16 && n[1] <= 31);
  };

  if (!q.get('code') && !q.get('error')) {
    main.replaceChildren(title('Nothing to do here'), text('This page only brings Google back to Hestia. You can close it.'));
    return;
  }
  if (!site) {
    const copy = button('Copy the address', async () => {
      try { await navigator.clipboard.writeText(location.href); } catch {
        const area = el('textarea', { value: location.href });
        document.body.append(area); area.select(); document.execCommand('copy'); area.remove();
      }
      copy.textContent = tr('Copied');
    });
    main.replaceChildren(title('One step left'), text('Copy the address of this page and paste it in the chat with Hestia, where you started.'), copy);
    return;
  }
  const to = new URL('connections', site);
  to.search = new URLSearchParams({ open: 'hecate.google', back: location.search.slice(1) });
  const go = () => location.replace(to.href);
  if (own(site)) {
    main.replaceChildren(title('Back to Hestia…'), text('If it does not open, check that you are on the wifi of your home and try again.'), button('Open Hestia', go));
    go();
  } else {
    main.replaceChildren(title('Back to Hestia'), text('Go on only if this is the address where you opened Hestia:'), el('p', { textContent: site.host, className: 'site' }), button('Open Hestia', go));
  }
})();
