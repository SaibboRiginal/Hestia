// The published app of phone and tablet (Hestia-WebUI/phone-app): what it keeps exists, its texts are translated.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const dir = fileURLToPath(new URL('../../phone-app/', import.meta.url));
const read = name => readFileSync(dir + name, 'utf8');

test('every file the worker keeps is published', () => {
  const list = /const FILES = \[(.*?)\]/s.exec(read('sw.js'))[1].match(/'([^']+)'/g).map(s => s.slice(1, -1));
  assert.ok(list.includes('hestia.js'));
  assert.deepEqual(list.filter(f => !existsSync(dir + f)), []);
});

test('the page of Google\'s return goes alone only to a home address, else asks or copies', async () => {
  const run = async (o, extra = 'code=c1') => {
    const state = 'x.' + Buffer.from(JSON.stringify({ o, l: 'en' })).toString('base64url');
    const shown = [], went = [];
    const location = { search: `?state=${state}&${extra}`, href: `https://saibboriginal.github.io/Hestia/google.html?state=${state}&${extra}`, origin: 'https://saibboriginal.github.io', replace: u => went.push(u) };
    const document = { documentElement: {}, createElement: () => ({}), getElementById: () => ({ replaceChildren: (...k) => shown.push(...k.map(e => e.textContent)) }) };
    new Function('document', 'location', 'navigator', 'fetch', read('google.js'))(document, location, { languages: ['en'] }, null);
    await new Promise(r => setTimeout(r));
    return { shown, went: went[0] && new URL(went[0]) };
  };
  for (const home of ['http://hestia.local:19015/', 'http://192.168.1.20:19015/', 'http://localhost:19015/', 'https://saibboriginal.github.io/Hestia/']) {
    const { went } = await run(home);
    assert.equal(went.origin + went.pathname, home + 'connections');
    assert.equal(new URLSearchParams(went.searchParams.get('back')).get('code'), 'c1');
  }
  for (const away of ['https://a.trycloudflare.com/', 'http://192.168.1.20.evil.example/', 'https://saibboriginal.github.io/Other/']) {
    const { went, shown } = await run(away);
    assert.equal(went, undefined);
    assert.ok(shown.includes(new URL(away).host) && shown.includes('Open Hestia'));
  }
  for (const none of ['', 'javascript:alert(1)', 'http://hestia.local@evil.example/']) {
    const { went, shown } = await run(none);
    assert.equal(went, undefined);
    assert.ok(shown.includes('Copy the address'));
  }
  assert.ok((await run('http://hestia.local/', 'error=access_denied')).went.searchParams.get('back').includes('error=access_denied'));
});

test('every text of the first connection is in Italian too, and none is left over', () => {
  const pages = read('connect.js') + read('google.js');
  const said = [...pages.matchAll(/\b(?:tr|title|text|button|start)\('((?:[^'\\]|\\.)+)'/g)].map(m => m[1]);
  const known = JSON.parse(read('locales/it.json'));
  assert.deepEqual(said.filter(s => !known[s]), []);
  assert.deepEqual(Object.keys(known).filter(s => !pages.includes(s)), []);
});

test('the shortcuts of both languages open the same pages', () => {
  const pages = name => JSON.parse(read(name)).shortcuts.map(s => s.url.replace(/^\.+\//, ''));
  assert.deepEqual(pages('app.webmanifest'), pages('locales/it.webmanifest'));
  assert.ok(pages('app.webmanifest').every(u => u.startsWith('p/')));
});

test('an address typed or given is home by name, home by number, or the way from outside', () => {
  const code = read('hestia.js'), line = name => new RegExp(`const ${name} = .*`).exec(code)[0];
  const [numbered, outer] = new Function(`${line('numbered')}\n${line('outer')}\nreturn [numbered, outer];`)();
  assert.equal(numbered('http://192.168.1.20:19015/x'), 'http://192.168.1.20:19015');
  for (const no of ['', 'http://hestia.local:19015', 'https://a.trycloudflare.com', undefined]) assert.equal(numbered(no), '');
  for (const away of ['https://a-b.trycloudflare.com', 'http://a-b.trycloudflare.com']) assert.ok(outer(new URL(away)), away);
  for (const home of ['http://hestia.local:19015', 'http://192.168.1.20:19015', 'http://hestia:19015', 'http://hestia.lan']) assert.ok(!outer(new URL(home)), home);
});
