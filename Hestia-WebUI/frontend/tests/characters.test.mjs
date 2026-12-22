/**
 * The game engine of the characters (docs/work/2026-12-22-mascot-game): way from block to block, body, pet's head,
 * assistant. No browser: `npm test` in Hestia-WebUI/frontend.
 */
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from 'esbuild';

const dir = fileURLToPath(new URL('../src/app/layout/characters/', import.meta.url));
const out = join(mkdtempSync(join(tmpdir(), 'characters-')), 'engine.mjs');
const { outputFiles } = await build({
  stdin: { contents: ['path', 'body', 'pet-brain', 'assistant-brain', 'sprite'].map(f => `export * from './${f}';`).join('\n'), resolveDir: dir, loader: 'ts' },
  bundle: true, format: 'esm', write: false,
});
writeFileSync(out, outputFiles[0].text);
const { AssistantBrain, Body, freeSpot, PetBrain, REACH, firstStep, pick } = await import(pathToFileURL(out).href);

const P = (id, x1, x2, y) => ({ id, x1, x2, y, el: {} });
const bounds = { x1: 20, x2: 1180, floor: 798 };
const floor = P(1, 0, 1200, 798);
/** A page: menu on the left, two rows of cards. */
const page = [floor, P(10, 10, 80, 600), P(11, 320, 600, 520), P(12, 640, 920, 520), P(13, 320, 600, 300), P(14, 640, 920, 300)];

const standing = (platforms, id, x) => { const b = new Body(); const p = platforms.find(q => q.id === id); b.place(x, p.y - 1); b.vy = 1; while (!b.on) b.tick(1 / 90, platforms, bounds); return b; };
const walk = (b, platforms, secs) => { for (let t = 0; t < secs && (b.goal || !b.on); t += 1 / 90) b.tick(1 / 90, platforms, bounds); };
const senses = (over = {}) => ({ now: 0, platforms: page, cursor: null, assistant: { x: 1100, y: 700 }, calm: false, night: false, ...over });
const live = (brain, s, secs, each) => { const end = s.now + secs; while (s.now < end) { s.now += 1 / 90; each?.(s); brain.tick(1 / 90, s); } };

test('it reaches every block of the page, jumping from one to the next', () => {
  for (const goal of page) {
    const b = standing(page, 1, 900);
    b.go({ platform: goal.id, x: (goal.x1 + goal.x2) / 2 }, true);
    walk(b, page, 12);
    assert.equal(b.on?.id, goal.id, `block ${goal.id}`);
    assert.ok(Math.abs(b.x - (goal.x1 + goal.x2) / 2) < 3);
  }
});

test('it comes down from the highest block to the floor', () => {
  const b = standing(page, 13, 400);
  b.go({ platform: 1, x: 1000 }, true);
  walk(b, page, 10);
  assert.equal(b.on?.id, 1);
  assert.ok(Math.abs(b.x - 1000) < 3);
});

test('a block out of reach has no way, and it gives up instead of waiting', () => {
  const far = [floor, P(20, 100, 300, 798 - REACH.up - 40)];
  assert.equal(firstStep(far, { platform: 1, x: 200 }, { platform: 20, x: 200 }), null);
  const b = standing(far, 1, 200);
  b.go({ platform: 20, x: 200 });
  b.tick(1 / 90, far, bounds);
  assert.equal(b.goal, null);
});

test('when its block goes away it falls on the one below', () => {
  const b = standing(page, 13, 400);
  const without = page.filter(p => p.id !== 13);
  b.on = null;
  walk(b, without, 3);
  assert.equal(b.on?.id, 11);
  assert.ok(b.fell > 200);
});

test('thrown against the side it stays in the window', () => {
  const b = standing(page, 1, 1100);
  b.grab();
  b.release(5000, -5000);
  for (let i = 0; i < 400; i++) { b.tick(1 / 90, page, bounds); assert.ok(b.x >= bounds.x1 && b.x <= bounds.x2); }
  assert.ok(b.on);
});

test('left alone it explores the page and rests, with a reason for everything', () => {
  const b = standing(page, 1, 700), brain = new PetBrain(b);
  brain.bounds = bounds;
  const been = new Set(), acts = new Set();
  live(brain, senses(), 90, () => { if (b.on) been.add(b.on.id); if (brain.task) { acts.add(brain.task.act); assert.ok(brain.task.why); } });
  assert.ok(been.size >= 4, `blocks: ${[...been]}`);
  for (const a of ['go', 'sit', 'play']) assert.ok(acts.has(a), `${a} in ${[...acts]}`);
});

test('it chases a pointer that moves nearby, not while the owner writes', () => {
  const chased = calm => {
    const b = standing(page, 1, 700), brain = new PetBrain(b);
    brain.bounds = bounds;
    let seen = false;
    live(brain, senses({ calm }), 15, s => { s.cursor = { x: 600 + 200 * Math.sin(s.now), y: 700, at: s.now }; seen ||= brain.task?.act === 'chase'; });
    return seen;
  };
  assert.equal(chased(false), true);
  assert.equal(chased(true), false);
});

test('an order wins over what it was doing, and it goes there', () => {
  const b = standing(page, 1, 700), brain = new PetBrain(b), s = senses();
  brain.bounds = bounds;
  live(brain, s, 2);
  const box = { left: 640, right: 920, top: 300, bottom: 480 };
  brain.order('sit', s.now, brain.near(box, page));
  live(brain, s, 6);
  assert.equal(b.on?.id, 14);
  assert.equal(brain.anim(s.now), 'sit');
  assert.ok(brain.news.includes('arrived'));
});

test('the assistant goes on an errand, does its gesture there and comes back', () => {
  const her = new AssistantBrain();
  her.settle(1100, 700);
  her.order('point', 0, { x: 300, y: 200, face: 100 });
  let pointed = false, t = 0;
  for (; t < 12; t += 1 / 60) { her.tick(1 / 60, t, null, null); if (her.anim('idle') === 'point') { pointed = true; assert.ok(Math.hypot(her.x - 300, her.y - 200) < 20); assert.equal(her.facing, -1); } }
  assert.ok(pointed);
  assert.ok(Math.hypot(her.x - 1100, her.y - 700) < 5);
});

test('it shows what the assistant is really doing before any gesture, and does not comment all the time', () => {
  const her = new AssistantBrain();
  her.comment('fell', 20, false);
  assert.equal(her.anim('idle'), 'facepalm');
  assert.equal(her.anim('think'), 'think');
  her.tick(1 / 60, 23, null, null);
  her.comment('chase', 24, false);
  assert.equal(her.anim('idle'), 'idle');
});

test('the assistant steps aside from a button and stays put when the place is free', () => {
  const area = { left: 0, right: 1200, top: 0, bottom: 800 }, at = { x: 1100, y: 740 }, button = { left: 1060, right: 1140, top: 670, bottom: 700 };
  assert.equal(freeSpot(at, 60, 100, [], area), at);
  const spot = freeSpot(at, 60, 100, [button], area);
  assert.ok(Math.hypot(spot.x - at.x, spot.y - at.y) < 100);
  assert.ok(spot.x + 30 <= button.left || spot.x - 30 >= button.right || spot.y - 50 >= button.bottom || spot.y + 50 <= button.top);
});

test('a character with few poses still works', () => {
  const few = { animations: { idle: {}, walk: {} } };
  assert.equal(pick(few, 'run'), 'walk');
  assert.equal(pick(few, 'groom'), 'idle');
  assert.equal(pick(few, 'whatever'), 'idle');
});
