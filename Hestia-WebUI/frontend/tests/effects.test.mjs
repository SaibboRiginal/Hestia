/** What falls on special days (docs/work/2027-01-01-blocks-effects-speed): shapes and engine. No browser: `npm test`. */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const load = async file => {
  const { outputFiles } = await build({ entryPoints: [fileURLToPath(new URL(`../src/app/layout/effects/${file}`, import.meta.url))], bundle: true, format: 'esm', write: false });
  return import('data:text/javascript;base64,' + Buffer.from(outputFiles[0].text).toString('base64'));
};
const { ART, KINDS, falls } = await load('shapes.ts');
const { Falling, HOW, howOf } = await load('engine.ts');

const ledge = (left = 20, right = 210, top = 300) => ({ left, right, top, round: 24, seed: 1, on: true, up: new Float32Array(0), bits: [], changed: false });
const run = (f, seconds) => { for (let t = 0; t < seconds; t += 1 / 30) f.step(1 / 30); };
const sum = l => l.up.reduce((a, b) => a + b, 0);

test('every effect of the look that falls has its shapes and its way of falling', () => {
  // EFFECTS in Hestia-Aphrodite/app/core/service.py, without «none», «sun» and «fireworks».
  for (const k of ['snow', 'leaves', 'petals', 'confetti', 'hearts', 'stars', 'pumpkins']) assert.ok(falls(k) && KINDS.includes(k) && HOW[k], k);
  for (const k of ['none', 'sun', 'fireworks', '']) assert.equal(falls(k), false, k);
});

test('every shape stays in its box and has clean numbers', () => {
  for (const [kind, { shapes }] of Object.entries(ART)) for (const parts of shapes) for (const { d } of parts) {
    assert.doesNotMatch(d, /NaN|undefined|e-/, kind);
    for (const [, x, y] of d.matchAll(/(-?[\d.]+) (-?[\d.]+)/g)) assert.ok(Math.abs(x) <= 56 && Math.abs(y) <= 56, `${kind} ${x} ${y}`);
  }
});

test('the same effect is a little different every year and the same the whole year', () => {
  for (const k of KINDS) {
    assert.deepEqual(howOf(k, 2027), howOf(k, 2027));
    assert.notDeepEqual(howOf(k, 2027), howOf(k, 2028));
    for (let y = 2026; y < 2046; y++) { const o = howOf(k, y); assert.ok(o.many >= HOW[k].many * .8 && o.many <= HOW[k].many * 1.2 && o.size[0] > 0, `${k} ${y}`); }
  }
});

test('it goes on for ever with the same number of pieces', () => {
  for (const k of KINDS) { const f = new Falling(k, 412, 800, 2027), n = f.pieces.length; run(f, 60); assert.equal(f.pieces.length, n, k); assert.ok(f.pieces.every(p => Number.isFinite(p.x + p.y)), k); }
});

test('snow grows on an edge, up to a height, and a finger clears it', () => {
  const f = new Falling('snow', 412, 800, 2027), l = ledge();
  f.add(l);
  const before = sum(l);
  assert.ok(before > 0);                                                   // something is there at once
  run(f, 90);
  assert.ok(sum(l) > before * 1.2, `${before} → ${sum(l)}`);
  run(f, 300);
  assert.ok(Math.max(...l.up) < HOW.snow.top * 1.6);
  const full = sum(l);
  for (let x = 20; x <= 210; x += 8) f.hand(x, 300, 400, 0);
  assert.ok(sum(l) < full * .25);
  assert.ok(f.puffs.length > 0);
});

test('leaves stay on an edge, few, and fly off when somebody passes', () => {
  const f = new Falling('leaves', 412, 800, 2027), l = ledge();
  f.add(l); run(f, 200);
  assert.ok(l.bits.length > 0 && l.bits.length <= HOW.leaves.keep + 1, String(l.bits.length));
  for (let x = 20; x <= 210; x += 8) f.wipe(x, 300, 24);
  assert.equal(l.bits.length, 0);
});

test('nothing lands on a block that is not on screen; a wider block keeps its heap', () => {
  const f = new Falling('snow', 412, 800, 2027), l = ledge();
  f.add(l); l.on = false;
  const was = sum(l); run(f, 30); assert.equal(sum(l), was);
  l.on = true; l.right = 390; f.fit(l);
  assert.ok(sum(l) > was * 1.5);
});
