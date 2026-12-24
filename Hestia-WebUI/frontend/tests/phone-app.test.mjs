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

test('every text of the first connection is in Italian too, and none is left over', () => {
  const said = [...read('connect.js').matchAll(/\b(?:tr|title|text|button|start)\('((?:[^'\\]|\\.)+)'/g)].map(m => m[1]);
  const known = JSON.parse(read('locales/it.json'));
  assert.deepEqual(said.filter(s => !known[s]), []);
  assert.deepEqual(Object.keys(known).filter(s => !read('connect.js').includes(s)), []);
});

test('the shortcuts of both languages open the same pages', () => {
  const pages = name => JSON.parse(read(name)).shortcuts.map(s => s.url.replace(/^\.+\//, ''));
  assert.deepEqual(pages('app.webmanifest'), pages('locales/it.webmanifest'));
  assert.ok(pages('app.webmanifest').every(u => u.startsWith('p/')));
});
