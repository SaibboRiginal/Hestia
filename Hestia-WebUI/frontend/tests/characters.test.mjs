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
  stdin: { contents: ['path', 'body', 'pet-brain', 'assistant-brain', 'sprite', 'together'].map(f => `export * from './${f}';`).join('\n'), resolveDir: dir, loader: 'ts' },
  bundle: true, format: 'esm', write: false,
});
writeFileSync(out, outputFiles[0].text);
const { AssistantBrain, Body, freeSpot, PetBrain, REACH, Together, bodyBox, firstStep, pick, waitingSpot } = await import(pathToFileURL(out).href);

const P = (id, x1, x2, y) => ({ id, x1, x2, y, el: {} });
const bounds = { x1: 20, x2: 1180, floor: 798 };
const floor = P(1, 0, 1200, 798);
/** A page: menu on the left, two rows of cards. */
const page = [floor, P(10, 10, 80, 600), P(11, 320, 600, 520), P(12, 640, 920, 520), P(13, 320, 600, 300), P(14, 640, 920, 300)];

const standing = (platforms, id, x) => { const b = new Body(); const p = platforms.find(q => q.id === id); b.place(x, p.y - 1); b.vy = 1; while (!b.on) b.tick(1 / 90, platforms, bounds); return b; };
const walk = (b, platforms, secs) => { for (let t = 0; t < secs && (b.goal || !b.on); t += 1 / 90) b.tick(1 / 90, platforms, bounds); };
const senses = (over = {}) => ({ now: 0, platforms: page, cursor: null, assistant: { x: 1100, y: 700 }, calm: false, night: false, ...over });
const live = (brain, s, secs, each) => { const end = s.now + secs; while (s.now < end) { s.now += 1 / 90; each?.(s); brain.tick(1 / 90, s); } };

test('the window gets lower, or the ground is cut by the message box: never out of sight', () => {
  const low = [P(1, 0, 300, 480), P(10, 700, 900, 400)], small = { x1: 20, x2: 880, floor: 480 };
  const b = new Body(); b.place(500, 790); b.vy = 10;                     // it stood on a ground that is now higher
  b.tick(1 / 90, low, small);
  assert.ok(b.on && b.y <= 480 && b.x <= 300, 'on the closest block at once');
  const hole = new Body(); hole.place(500, 300);
  for (let t = 0; t < 3; t += 1 / 90) { hole.tick(1 / 90, low, small); assert.ok(hole.y <= 480 + 60); }
  assert.ok(hole.on);
});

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

/** Lives alone for `secs`: blocks visited, things done, share of the time spent going around. */
const alone = (pace, secs, over = {}) => {
  const b = standing(page, 1, 700), brain = new PetBrain(b);
  Object.assign(brain, { bounds, pace });
  const been = new Set(), acts = new Set();
  let moving = 0, steps = 0;
  live(brain, senses(over), secs, () => { steps++; if (b.moving) moving++; if (b.on) been.add(b.on.id); if (brain.task) { acts.add(brain.task.act); assert.ok(brain.task.why); } });
  return { been, acts, moving: moving / steps };
};

test('left alone it explores the page and rests, with a reason for everything', () => {
  const { been, acts } = alone('wild', 90);
  assert.ok(been.size >= 4, `blocks: ${[...been]}`);
  for (const a of ['go', 'sit', 'play']) assert.ok(acts.has(a), `${a} in ${[...acts]}`);
});

test('calm it mostly rests, but it does not sit there for ever; while the owner writes it stays put', () => {
  const calm = alone('calm', 600), lively = alone('lively', 600), wild = alone('wild', 600);
  assert.ok(calm.moving < .08 && calm.been.size >= 3, `calm ${calm.moving} ${[...calm.been]}`);
  assert.ok(calm.moving < lively.moving && lively.moving < wild.moving, `${calm.moving} ${lively.moving} ${wild.moving}`);
  assert.equal(alone('wild', 60, { calm: true }).moving, 0);
});

test('on its walks it does not stop in front of something to press', () => {
  const button = { left: 330, right: 470, top: 250, bottom: 290 }, b = standing(page, 1, 700), brain = new PetBrain(b);   // right above block 13
  Object.assign(brain, { bounds, pace: 'wild' });
  let there = 0;
  live(brain, senses({ controls: [button], assistant: null }), 200, () => { if (b.on?.id === 13 && !b.goal) { there++; assert.ok(b.x > 480, `x ${b.x}`); } });
  assert.ok(there);
});

/** The pointer moves around (cx, cy), `wide` px left and right, `hz` times a second; what the pet does meanwhile. */
const pointer = (cx, cy, wide, hz, secs, over = {}) => {
  const b = standing(page, 1, 700), brain = new PetBrain(b), seen = new Set();
  brain.bounds = bounds;
  live(brain, senses(over), secs, s => {
    if (hz) s.cursor = { x: cx + wide * Math.sin(s.now * hz * 2 * Math.PI), y: cy, at: s.now }; else s.cursor ??= { x: cx, y: cy, at: s.now };
    seen.add(brain.task?.act); seen.add(brain.anim(s.now));
  });
  return { seen, b, brain };
};

test('it runs after the pointer only when teased, never while the owner writes', () => {
  assert.ok(pointer(600, 770, 40, 2, 4).seen.has('chase'));
  assert.ok(!pointer(600, 770, 40, 2, 4, { calm: true }).seen.has('chase'));
  assert.ok(!pointer(640, 600, 500, .15, 12).seen.has('chase'));          // somebody at work, passing by
});

test('it looks at a pointer that passes, gives a paw to one that stops, purrs when stroked', () => {
  const passing = pointer(560, 740, 30, .2, 3);
  assert.ok(passing.seen.has('look') && passing.b.facing === -1);
  assert.ok(pointer(645, 770, 0, 0, 2).seen.has('play'));
  const stroked = pointer(700, 770, 16, 2, 3);
  assert.ok(stroked.seen.has('happy') && !stroked.seen.has('chase') && stroked.brain.affection > .3);
});

test('it stands with the whole body on the block', () => {
  const old = REACH.margin;
  REACH.margin = 24;
  const b = standing(page, 11, 322), brain = new PetBrain(b);
  brain.bounds = bounds;
  live(brain, senses({ calm: true }), 3);
  assert.ok(b.on?.id === 11 && b.x >= 344 - 2, `x ${b.x}`);
  REACH.margin = old;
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

/** A pet that stands on the ground, its head, and the time that goes by. */
const petAt = (x = 700, over = {}) => { const b = standing(page, 1, x), brain = new PetBrain(b), s = senses(over); brain.bounds = bounds; live(brain, s, 1); return { b, brain, s }; };

test('a click is a caress, more of them a game, too many and it sulks and goes away until it is stroked', () => {
  const { b, brain, s } = petAt();
  brain.poke(s.now);
  assert.equal(brain.anim(s.now), 'happy');
  assert.deepEqual(brain.marks.splice(0), ['heart']);
  live(brain, s, .4);
  brain.poke(s.now);
  assert.ok(!b.on && b.vy < 0, 'a hop');
  live(brain, s, 1);
  assert.equal(brain.anim(s.now), 'play');
  for (let i = 0; i < 4; i++) { brain.poke(s.now); live(brain, s, .3); }
  live(brain, s, .6);
  assert.equal(brain.anim(s.now), 'sulk');
  assert.ok(brain.news.includes('teased') && brain.marks.includes('puff'));
  const x = b.x;
  live(brain, s, 6);
  assert.ok(b.on?.id !== 1 || Math.abs(b.x - x) > 60, 'it goes elsewhere');
});

test('woken by a click it is startled; after a click it runs along with the pointer for a few seconds', () => {
  const night = petAt(700, { night: true });
  live(night.brain, night.s, 2);
  assert.equal(night.brain.anim(night.s.now), 'sleep');
  night.brain.poke(night.s.now);
  assert.equal(night.brain.anim(night.s.now), 'surprised');
  const { b, brain, s } = petAt();
  brain.poke(s.now);
  live(brain, s, 6, () => { s.cursor = { x: Math.min(1100, 700 + (s.now - 1) * 200), y: 780, at: Math.min(s.now, 4) }; });
  assert.ok(b.x > 900, `x ${b.x}`);
  live(brain, s, 10);
  assert.notEqual(brain.task?.act, 'chase');
});

test('it hops to a pointer that stops over its head, once in a while', () => {
  const { b, brain, s } = petAt();
  let hops = 0, high = b.y, up = false;
  live(brain, s, 8, () => { s.cursor = { x: 705, y: 660, at: s.now % 4 < 3 ? Math.floor(s.now / 4) * 4 : s.now }; if (!b.on && !up) hops++; up = !b.on; high = Math.min(high, b.y); });
  assert.equal(hops, 1);
  assert.ok(high < 798 - 40 && high > 640, `high ${high}`);
});

test('a click on an empty place calls it, not too often and never while the owner writes', () => {
  const { b, brain, s } = petAt();
  assert.ok(brain.call({ x: 1000, y: 700 }, s));
  live(brain, s, 5);
  assert.ok(Math.abs(b.x - 1000) < 40);
  assert.ok(!brain.call({ x: 300, y: 700 }, s));
  assert.ok(!petAt().brain.call({ x: 1000, y: 700 }, senses({ calm: true })));
});

test('shaken in the hand it is dizzy when it lands', () => {
  const { b, brain, s } = petAt();
  b.grab(); b.y = 700; b.release(0, 0); brain.thrown(0, true);
  live(brain, s, 1.2);
  assert.equal(brain.anim(s.now), 'dizzy');
});

test('left in her arms it stays there a while and comes down again; next to her they play', () => {
  const { b, brain, s } = petAt(), her = new AssistantBrain(), two = new Together(brain, her);
  her.settle(900, 740);
  two.hold(s.now);
  live(brain, s, 1, () => two.tick(s.now));
  assert.equal(brain.anim(s.now), 'happy');
  assert.equal(her.anim('idle'), 'comfort');
  assert.ok(Math.abs(b.x - 900) < 20 && b.held);
  live(brain, s, 4, () => two.tick(s.now));
  assert.ok(b.on && !b.held);
  const seen = new Set();
  for (let i = 0; i < 3; i++) { two.news('beside', s.now, false); live(brain, s, 4, () => { two.tick(s.now); her.tick(1 / 90, s.now, null, null); seen.add(her.anim('idle')); }); }
  for (const a of ['comfort', 'point', 'happy', 'surprised', 'eyeroll']) assert.ok(seen.has(a), a);
});

test('the assistant waves to who comes near after a while, likes to be stroked, not for ever', () => {
  const her = new AssistantBrain(), seen = [];
  her.settle(1000, 700);
  her.hand.size = { w: 58, h: 103 };
  let t = 0;
  const go = (secs, at) => { for (const end = t + secs; t < end; t += 1 / 60) { her.tick(1 / 60, t, null, at(t)); const a = her.anim('idle'); if (seen.at(-1) !== a) seen.push(a); } };
  go(.5, now => ({ x: 900, y: 700, at: now }));
  assert.ok(seen.includes('wave'));
  go(14, now => ({ x: 1000 + 16 * Math.sin(now * 12), y: 680, at: now }));
  assert.ok(seen.indexOf('comfort') > 0 && seen.indexOf('judge') > seen.indexOf('comfort'), `${seen}`);
  assert.ok([0, .3, .6].every(s => her.tapped(t + s)) && !her.tapped(t + .9));
});

test('the size of a character is that of its body, not of its frame', () => {
  const w = 20, h = 30, px = new Uint8Array(w * h * 4);
  for (let y = 10; y < 28; y++) for (let x = 7; x < 15; x++) px[(y * w + x) * 4 + 3] = 255;
  assert.deepEqual(bodyBox(px, w, h), { tall: 18, reach: 5 });
  assert.equal(bodyBox(new Uint8Array(w * h * 4), w, h), null);
});

test('she does not fly at every change of the page: her place is kept while it is free, home is taken back later', () => {
  const area = { left: 0, right: 1200, top: 0, bottom: 800 }, home = { x: 1138, y: 740 };
  const send = { left: 1100, right: 1180, top: 720, bottom: 760 }, other = { left: 1100, right: 1180, top: 760, bottom: 790 };
  const first = waitingSpot(home, null, 60, 100, [send], area, 0, 10);
  assert.ok(first.aside && first.freeAt === 0);
  assert.equal(waitingSpot(home, first.aside, 60, 100, [send, other], area, 0, 12).aside, first.aside);      // another button at home: she stays
  const free = waitingSpot(home, first.aside, 60, 100, [], area, 0, 14);
  assert.equal(free.aside, first.aside);
  assert.equal(waitingSpot(home, first.aside, 60, 100, [], area, free.freeAt, 21).aside, null);
});

test('the page scrolls under her seat: she goes along without flying', () => {
  const her = new AssistantBrain();
  her.settle(1100, 700); her.aside = { x: 400, y: 100 }; her.x = 400; her.y = 100;
  her.carry(0, -60);
  her.tick(1 / 60, 1, null, null);
  assert.ok(Math.abs(her.y - 40) < 1 && !her.flying);
});

test('a page made only of cards to press: the pet still finds where to go', () => {
  const cards = [100, 180, 260, 340].map((y, i) => P(20 + i, 20, 390, y));
  const body = standing(cards, 20, 60), brain = new PetBrain(body);
  brain.pace = 'wild';
  brain.hand.size = { w: 50, h: 50 };
  const controls = cards.map(c => ({ left: c.x1, right: c.x2, top: c.y, bottom: c.y + 72 }));
  let away = false;
  for (let t = 1; t < 60 && !away; t += 1 / 60) { brain.tick(1 / 60, senses({ now: t, platforms: cards, controls, assistant: null })); away = !!body.on && body.on.id !== 20; }
  assert.ok(away);
});

test('a block against the side of the window: the pet never walks on the spot', () => {
  REACH.x1 = 23; REACH.x2 = 389;
  try {
    const phone = [P(1, 0, 412, 797), P(24, 20, 61, 106), P(10, 20, 392, 130), P(11, 20, 392, 238)], limits = { x1: 23, x2: 389, floor: 797 };
    const b = standing(phone, 24, 40);
    b.go({ platform: 1, x: 328 }, true);
    for (let t = 0; t < 12 && (b.goal || !b.on); t += 1 / 90) b.tick(1 / 90, phone, limits);
    assert.equal(b.on?.id, 1);
    b.go({ platform: 1, x: 5 }, true);                                                    // a place it cannot reach
    for (let t = 0; t < 6 && b.goal; t += 1 / 90) b.tick(1 / 90, phone, limits);
    assert.equal(b.goal, null);
  } finally { REACH.x1 = -Infinity; REACH.x2 = Infinity; }
});

test('the page changes and a word is now behind the pet: it moves a few steps and stays where it covers nothing, also while the owner writes', () => {
  const word = { left: 330, right: 470, top: 265, bottom: 290 }, b = standing(page, 13, 400), brain = new PetBrain(b);
  Object.assign(brain, { bounds });
  brain.hand.size = { w: 50, h: 50 };
  live(brain, senses({ assistant: null }), 3);
  live(brain, senses({ now: 10, texts: [word], assistant: null, calm: true }), 10);
  assert.ok(!b.goal && (b.on.id !== 13 || b.x > 480), `block ${b.on.id}, x ${b.x}`);
});

test('words everywhere on a phone: she looks in from the side of the window instead of standing on them', () => {
  const area = { left: 4, right: 386, top: 4, bottom: 800 }, lines = Array.from({ length: 40 }, (_, i) => ({ left: 14, right: 376, top: i * 20, bottom: i * 20 + 16, text: true }));
  assert.equal(waitingSpot({ x: 342, y: 690 }, null, 44, 77, lines, area, 0, 1).aside.x, 386);
  const half = lines.map(l => ({ ...l, right: 200 }));
  assert.ok(waitingSpot({ x: 150, y: 400 }, null, 44, 77, half, area, 0, 1).aside.x > 220);
});
