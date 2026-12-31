/** What a device keeps (docs/work/2026-12-24-app-on-phone-and-tablet): money never reaches the disk. */
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from 'esbuild';

const out = join(mkdtempSync(join(tmpdir(), 'copy-')), 'copy.mjs');
const { outputFiles } = await build({ stdin: { contents: "export * from './local-copy'; export * from './outbox'; export * from '../features/plugins/page-facts';", resolveDir: fileURLToPath(new URL('../src/app/core/', import.meta.url)), loader: 'ts' }, bundle: true, format: 'esm', write: false, nodePaths: [fileURLToPath(new URL('../node_modules', import.meta.url))] });
writeFileSync(out, outputFiles[0].text);
const { cleaned, mayKeep, toDrop, readyNow, mayWait, Outbox, rowsOf, filled, PageFacts } = await import(pathToFileURL(out).href);
const secret = m => m === 'plutus';

test('a module that declares nothing keeps nothing', () => {
  assert.equal(mayKeep(undefined, '/api/plutus/month'), false);
  assert.equal(mayKeep({ hide: [], paths: [] }, '/api/food/today'), true);
  const today = { hide: [], paths: ['/api/athena/today'] };
  assert.equal(mayKeep(today, '/api/athena/today?day=1'), true);
  assert.equal(mayKeep(today, '/api/athena/todayish'), false);
  assert.equal(mayKeep(today, '/api/athena/recaps'), false);
});

test('prices are written empty, at any depth', () => {
  const kept = cleaned({ items: [{ name: 'Coat', price: 90, more: { price: [3] } }] }, { hide: ['price'], paths: [] }, secret);
  assert.deepEqual(kept, { items: [{ name: 'Coat', price: null, more: { price: [] } }] });
});

test('sums of money in texts and tiles go, counts and houses stay', () => {
  const rule = { hide: [], paths: [] };
  assert.equal(cleaned('Car tax, 1.250,50 € by 12/3, 2 people', rule, secret), 'Car tax, … by 12/3, 2 people');
  assert.equal(cleaned('EUR 30 at the bar', rule, secret), '… at the bar');
  assert.deepEqual(cleaned({ label: 'Value', value: 300, unit: '€' }, rule, secret), { label: 'Value', value: null, unit: '€' });
  assert.deepEqual(cleaned({ label: 'Shoes', value: 3 }, rule, secret), { label: 'Shoes', value: 3 });
  assert.equal(cleaned('House 200.000 €', { ...rule, prices: true }, secret), 'House 200.000 €');
});

test('rows of the expenses do not stay inside the answers of others', () => {
  const kept = cleaned({ loose: [{ module: 'plutus', text: '30 EUR' }, { module: 'chronos', text: 'x' }], one: { _source: 'Plutus', t: 1 } }, { hide: [], paths: [] }, secret);
  assert.deepEqual(kept, { loose: [{ module: 'chronos', text: 'x' }], one: null });
});

test('over the limit the pages opened longest ago leave first', () => {
  assert.deepEqual(toDrop([{ url: 'a', used: 3, size: 5 }, { url: 'b', used: 1, size: 5 }, { url: 'c', used: 2, size: 5 }], 10), ['b']);
});

test('only what the module declares may wait', () => {
  const rules = ['POST /api/food/meals', 'POST /api/food/supplements/*/take'];
  assert.ok(mayWait(rules, 'POST', '/api/food/meals'));
  assert.ok(mayWait(rules, 'POST', 'api/food/supplements/7/take?date=x'));
  assert.ok(!mayWait(rules, 'DELETE', '/api/food/meals'));
  assert.ok(!mayWait(rules, 'POST', '/api/food/meals/7'));
  assert.ok(!mayWait(undefined, 'POST', '/api/home/light/on'));
});

test('what waits survives a restart, leaves in order and once, and stops when nobody answers', async () => {
  let disk;
  const keep = { load: async () => disk && structuredClone(disk), save: async r => { disk = structuredClone(r); } };
  const row = (op, at = '2026-12-24T10:00:00Z') => ({ op, module: 'food', method: 'POST', url: '/x', body: { op }, at });
  const box = new Outbox(keep, () => {});
  await box.add(row('a'));
  await box.add({ ...row('a2', '2026-12-24T10:01:00Z'), body: { op: 'a' } });        // tapped again: once
  await box.add(row('b')); await box.add(row('c'));
  const again = new Outbox(keep, () => {}), seen = [];
  await again.ready;
  assert.equal(again.count, 3);
  assert.equal(await again.flush(async r => { seen.push(r.op); return r.op === 'b' ? 'later' : 'done'; }), 1);
  assert.deepEqual([seen, disk.map(r => r.op)], [['a', 'b'], ['b', 'c']]);
  assert.equal(await again.flush(async r => (r.op === 'b' ? 'refused' : 'done')), 1);
  assert.deepEqual(disk, []);
});

test('a page reads the marks of its module, and ticked, taken back, ticked again are three', async () => {
  const box = new Outbox({ load: async () => undefined, save: async () => {} }, () => {});
  const tick = (done, s, module = 'care') => box.add({ op: s, module, method: 'POST', url: `/api/webui/plugins/${module}/call/api/care/1/tick?day=x`, body: { done }, at: `2026-12-24T10:00:0${s}Z` });
  await tick(true, '1'); await tick(true, '2'); await tick(false, '3'); await tick(true, '4'); await tick(true, '5', 'food');
  assert.deepEqual(box.of('care').map(m => m.body.done), [true, false, true]);
  assert.deepEqual([box.of('care')[0].path, box.of('care')[0].query], ['/api/care/1/tick', { day: 'x' }]);
});

test('what is always here: today and tomorrow, also at the end of the month', () => {
  assert.deepEqual(readyNow(['/api/care/today?date={day}', '/api/care/meta'], new Date(2026, 11, 31, 23, 50)),
    ['/api/care/today?date=2026-12-31', '/api/care/today?date=2027-01-01', '/api/care/meta']);
  assert.deepEqual(readyNow(['/s?date={day-30}', '/c?start={month_first}&end={month_last}'], new Date(2026, 11, 25)),
    ['/s?date=2026-11-25', '/s?date=2026-11-26', '/c?start=2026-11-30&end=2027-01-03']);
  assert.deepEqual(readyNow(undefined), []);
});

test('a full disk is not told as saved', async () => {
  const box = new Outbox({ load: async () => undefined, save: async () => { throw new Error('full'); } }, () => {});
  assert.equal(await box.add({ op: 'a', module: 'x', method: 'POST', url: '/', at: '2026-12-24T10:00:00Z' }), false);
  assert.equal(box.count, 0);
});

test('what opens from a list: one address for every row, and for every value of a list', () => {
  const day = { days: [{ items: [{ id: 'a b', photos: ['1', '2'] }] }, { items: [{ id: 'c' }] }], area: { value: 'x' } };
  assert.deepEqual(rowsOf(day, 'days.items').map(r => r.id), ['a b', 'c']);
  assert.deepEqual(rowsOf([{ id: 1 }], ''), [{ id: 1 }]);
  const [first, second] = rowsOf(day, 'days.items');
  assert.deepEqual(filled('/api/x/{id}', first), ['/api/x/a%20b']);
  assert.deepEqual(filled('/f/{photos}?size=thumb', first), ['/f/1?size=thumb', '/f/2?size=thumb']);
  assert.deepEqual(filled('/f/{photos}', second), []);                     // no picture, no address
});

test('missing data is never told as empty', () => {
  const f = new PageFacts(), off = { status: 0, ok: false };
  f.ask(); f.ask();
  f.note('/meta', { status: 200, ok: true, at: 5, old: true });
  assert.equal(f.nothing(), false);                                        // something is still on its way
  f.note('/pieces?limit=5', off);
  assert.deepEqual([f.nothing(), f.part()], [true, 'offline']);            // the labels alone are not a page
  f.ask(); f.note('/pieces?limit=1000', { status: 200, ok: true, at: 9, old: true });
  assert.deepEqual([f.nothing(), f.part(), f.old(), f.at()], [false, '', true, 5]);     // the same list, read in another way
  f.ask(); f.note('/outfits', { status: 503, ok: false });
  assert.deepEqual([f.nothing(), f.part()], [false, 'down']);              // it explains itself on its page
  f.ask(); f.note('/outfits', { status: 404, ok: false });
  assert.equal(f.part(), '');                                              // answered: there is none
  f.ask(); f.note('/extra', off, true);
  assert.equal(f.part(), '');                                              // not needed by the page
});
