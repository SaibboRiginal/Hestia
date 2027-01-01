/** The fireworks of New Year (docs/work/2027-01-01-new-year-fireworks): programme and way of the sparks. No browser: `npm test`. */
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from 'esbuild';

const out = join(mkdtempSync(join(tmpdir(), 'fireworks-')), 'fireworks.mjs');
const { outputFiles } = await build({
  entryPoints: [fileURLToPath(new URL('../src/app/layout/fireworks.ts', import.meta.url))], bundle: true, format: 'esm', write: false,
});
writeFileSync(out, outputFiles[0].text);
const { SHOW, climb, drop, lasts, light, programme, spread } = await import(pathToFileURL(out).href);

test('always the same show, over before the effect leaves the page', () => {
  assert.deepEqual(programme(), programme());
  for (const s of programme()) assert.ok(s.at + lasts(s) <= SHOW + 0.5, `${s.at}: ${s.at + lasts(s)}`);
});

test('every spark has a clean place and the groups keep them all', () => {
  for (const s of programme()) {
    assert.ok(s.groups.every(g => g.sparks.length > 0 && g.sparks.every(p => p.every(Number.isFinite))));
    assert.ok(s.x > 0 && s.x < 1 && s.y > 0 && s.y < 0.5);
  }
});

test('few strokes at the busiest moment', () => {
  const shells = programme();
  for (let t = 0; t < SHOW; t += 0.1) {
    const sparks = shells.filter(s => t - s.at > s.rise).flatMap(s => s.groups.filter(g => light(g, t - s.at - s.rise) > 0)).reduce((n, g) => n + g.sparks.length, 0);
    assert.ok(sparks <= 700, `${t.toFixed(1)} s: ${sparks}`);
  }
});

test('sparks fly out, slow down, fall and go out', () => {
  const [s] = programme(), [g] = s.groups;
  assert.equal(spread(s, 0), 0);
  assert.ok(spread(s, 0.5) > 0.5 && spread(s, 5) <= 1);
  assert.equal(drop(s, 0), 0);
  assert.ok(drop(s, 2) > drop(s, 1));
  assert.equal(light(g, 0), 1);
  assert.equal(light(g, g.life), 0);
  assert.ok(climb(0) === 0 && climb(1) === 1 && climb(0.5) > 0.5);
});
