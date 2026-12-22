/** What falls on special days (docs/work/2026-12-22-real-snowflakes): shapes, pieces, way of a piece. No browser: `npm test`. */
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from 'esbuild';

const out = join(mkdtempSync(join(tmpdir(), 'falling-')), 'falling.mjs');
const { outputFiles } = await build({
  entryPoints: [fileURLToPath(new URL('../src/app/layout/falling.ts', import.meta.url))], bundle: true, format: 'esm', write: false,
});
writeFileSync(out, outputFiles[0].text);
const { KINDS, falls, path, pieces } = await import(pathToFileURL(out).href);

const points = d => [...d.matchAll(/(-?[\d.]+) (-?[\d.]+)/g)].map(m => [Number(m[1]), Number(m[2])]);

test('every effect of the look that falls has its shapes', () => {
  // EFFECTS in Hestia-Aphrodite/app/core/service.py, without «none» and «sun».
  for (const kind of ['snow', 'leaves', 'petals', 'hearts', 'confetti', 'pumpkins', 'stars']) assert.ok(falls(kind), kind);
  assert.ok(!falls('none') && !falls('sun'));
});

test('every shape stays in its box and has clean numbers', () => {
  for (const kind of KINDS) for (const { parts } of pieces(kind)) for (const { d } of parts) {
    assert.doesNotMatch(d, /NaN|undefined/, kind);
    assert.ok(points(d).every(([x, y]) => Math.abs(x) <= 50 && Math.abs(y) <= 50), `${kind}: ${d}`);
  }
});

test('every snow crystal is the same after a sixth of a turn', () => {
  for (const { parts } of pieces('snow')) {
    const all = points(parts.at(-1).d);
    const turned = all.map(([x, y]) => [x / 2 - y * Math.sqrt(3) / 2, x * Math.sqrt(3) / 2 + y / 2]);
    assert.ok(turned.every(([x, y]) => all.some(([a, b]) => Math.hypot(a - x, b - y) < 0.3)));
  }
});

test('always the same fall, few pieces, near ones are the fewest', () => {
  for (const kind of KINDS) {
    const all = pieces(kind);
    assert.deepEqual(all, pieces(kind));
    assert.ok(all.length <= 30, kind);
    assert.ok(all.at(-1).size > all[0].size, kind);
    assert.ok(all.every(f => f.left >= 0 && f.left <= 100 && -f.delay <= f.fall && f.size <= 64), kind);
  }
});

test('a piece enters above the screen and leaves below it, where it started', () => {
  for (const kind of KINDS) for (const f of pieces(kind)) {
    const way = path(f);
    assert.match(way[0].transform, /^translate\(0px, calc\(0vh \+ 0px\)\) rotate\(0deg\)/);
    assert.match(way.at(-1).transform, /^translate\(0px, calc\(100vh \+ 128px\)\) rotate\(0deg\)/);
  }
});
