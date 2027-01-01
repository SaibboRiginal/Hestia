/** The one grid of blocks (docs/work/2027-01-01-blocks-effects-speed): cells only. No browser: `npm test`. */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const { outputFiles } = await build({ entryPoints: [fileURLToPath(new URL('../src/app/ui/board-layout.ts', import.meta.url))], bundle: true, format: 'esm', write: false });
const { arranged, colsOf, keep, moved, place, sizeName, wish } = await import('data:text/javascript;base64,' + Buffer.from(outputFiles[0].text).toString('base64'));
const blocks = [wish('a', '8 3 4 2', 'all'), wish('b', '4 3 2 2', 'all'), wish('c', '4 3 2 2', 'all'), wish('d')];

test('nobody ever lies on another, whatever the sizes', () => {
  let seed = 7; const rnd = n => (seed = seed * 16807 % 2147483647) % n;
  for (let round = 0; round < 200; round++) {
    const cols = [4, 8, 12][rnd(3)], cells = Array.from({ length: 12 }, (_, i) => ({ id: String(i), w: 1 + rnd(cols), h: 1 + rnd(6), own: true })), seen = new Set();
    for (const s of place(cells, cols)) for (let x = s.x; x < s.x + s.w; x++) for (let y = s.y; y < s.y + s.h; y++) { assert.ok(x < cols); assert.ok(!seen.has(`${x}:${y}`)); seen.add(`${x}:${y}`); }
  }
});
test('each screen has its own columns and sizes', () => {
  assert.deepEqual([390, 760, 1200].map(colsOf), [4, 8, 12]);
  assert.deepEqual(arranged(blocks, null, 4).map(c => [c.w, c.h]), [[4, 2], [2, 2], [2, 2], [4, 1]]);
  assert.deepEqual(arranged(blocks, null, 12).map(c => [c.w, c.h]), [[8, 3], [4, 3], [4, 3], [4, 1]]);
});
test('what is saved comes back; a block gone is forgotten, a new one goes after its neighbour', () => {
  const mine = moved(arranged(blocks, null, 12), 'c', 0).map(c => c.id === 'c' ? { ...c, w: 6, h: 5 } : c), kept = JSON.parse(JSON.stringify(keep(mine)));
  assert.deepEqual(arranged(blocks, kept, 12), mine);
  assert.deepEqual(arranged(blocks.filter(b => b.id !== 'a'), kept, 12).map(c => c.id), ['c', 'b', 'd']);
  assert.deepEqual(arranged([...blocks.slice(0, 2), wish('new'), ...blocks.slice(2)], kept, 12).map(c => c.id), ['c', 'a', 'b', 'new', 'd']);
});
test('a saved value that makes no sense never breaks the page', () => {
  for (const bad of [{}, 'x', [1, null, ['a', 'x', -4], ['a', 2, 2], ['zzz', 1, 1]]]) { const c = arranged(blocks, bad, 12); assert.equal(c.length, 4); assert.ok(c.every(q => q.w >= 1 && q.h >= 1)); place(c, 12); }
});
test('a widget is told how big it is', () => assert.deepEqual([sizeName(3, 3, 12), sizeName(6, 3, 12), sizeName(6, 6, 12), sizeName(12, 6, 12)], ['s', 'm', 'l', 'xl']));
