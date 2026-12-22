/** The snow of the site (docs/work/2026-12-22-real-snowflakes): crystals, snowfall, way of a flake. No browser: `npm test`. */
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from 'esbuild';

const out = join(mkdtempSync(join(tmpdir(), 'snow-')), 'snow.mjs');
const { outputFiles } = await build({
  entryPoints: [fileURLToPath(new URL('../src/app/layout/snow.ts', import.meta.url))], bundle: true, format: 'esm', write: false,
});
writeFileSync(out, outputFiles[0].text);
const { CRYSTALS, path, snowfall } = await import(pathToFileURL(out).href);

const points = d => [...d.matchAll(/(-?[\d.]+) (-?[\d.]+)/g)].map(m => [Number(m[1]), Number(m[2])]);

test('every crystal has six equal arms and stays in its box', () => {
  for (const { lines } of CRYSTALS) {
    const all = points(lines);
    assert.ok(all.every(([x, y]) => Math.hypot(x, y) <= 50));
    const turned = all.map(([x, y]) => [x / 2 - y * Math.sqrt(3) / 2, x * Math.sqrt(3) / 2 + y / 2]);
    assert.ok(turned.every(([x, y]) => all.some(([a, b]) => Math.hypot(a - x, b - y) < 0.3)), 'same crystal after 60°');
  }
});

test('the snowfall is always the same, few flakes, near ones are the fewest', () => {
  const flakes = snowfall();
  assert.deepEqual(flakes, snowfall());
  assert.ok(flakes.length <= 30);
  assert.ok(flakes.filter(f => f.size >= 32).length < flakes.filter(f => f.size <= 12).length);
  assert.ok(flakes.every(f => CRYSTALS[f.crystal] && f.left >= 0 && f.left <= 100 && -f.delay <= f.fall));
});

test('a flake enters above the screen and leaves below it, where it started', () => {
  for (const f of snowfall()) {
    const way = path(f);
    assert.match(way[0].transform, /^translate\(0px, calc\(0vh \+ 0px\)\) rotate\(0deg\)$/);
    assert.match(way.at(-1).transform, /^translate\(0px, calc\(100vh \+ 112px\)\) rotate\(0deg\)$/);
  }
});
