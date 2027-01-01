/** Menus and panels beside their button (docs/work/2027-01-01-usable-chat): never outside the window. No browser: `npm test`. */
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from 'esbuild';

const out = join(mkdtempSync(join(tmpdir(), 'beside-')), 'beside.mjs');
const { outputFiles } = await build({
  entryPoints: [fileURLToPath(new URL('../src/app/ui/beside.ts', import.meta.url))], bundle: true, format: 'esm', write: false,
});
writeFileSync(out, outputFiles[0].text);
const { beside } = await import(pathToFileURL(out).href);

test('the menu of the writing bar opens above its button and lined up with it', () => {
  const p = beside({ x: 465, y: 751, width: 84, height: 30 }, 300, 340, 'left', false, 1280, 800);
  assert.equal(p.x, 465);
  assert.equal(p.y + 340 + 6, 751);
});

test('with room under it, a menu opens under its button', () => {
  const p = beside({ x: 1230, y: 12, width: 32, height: 30 }, 190, 90, 'right', false, 1280, 800);
  assert.equal(p.y, 48);
  assert.equal(p.x + 190, 1262);
});

test('in every window and from every corner the whole box stays inside', () => {
  for (const [vw, vh] of [[1280, 800], [900, 600], [390, 664], [360, 560]]) {
    for (const x of [0, vw / 2, vw - 30]) for (const y of [0, vh / 2, vh - 30]) for (const align of ['left', 'right']) {
      const w = Math.min(340, vw - 16), h = 520;
      const p = beside({ x, y, width: 30, height: 30 }, w, h, align, false, vw, vh), tall = Math.min(h, p.maxHeight);
      assert.ok(p.x >= 0 && p.x + w <= vw && p.y >= 0 && p.y + tall <= vh, JSON.stringify({ vw, vh, x, y, align, p }));
    }
  }
});
