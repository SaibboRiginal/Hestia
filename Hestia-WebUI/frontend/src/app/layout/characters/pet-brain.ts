import { Body } from './body';
import { Platform, Spot, firstStep, inner } from './path';
import { Hand } from './hand';

/** What the pet can be told to do (by the brain, or by an order of the assistant). */
export type PetAct = 'go' | 'sit' | 'sleep' | 'play' | 'chase' | 'groom' | 'look' | 'cheer';
export type PetNews = 'fell' | 'thrown' | 'dizzy' | 'chase' | 'poked' | 'teased' | 'woken' | 'asleep' | 'playing' | 'beside' | 'arrived';
/** The little sign over a head: what it feels at this moment. */
export type Mark = 'heart' | 'surprise' | 'question' | 'note' | 'puff' | 'dizzy';

/** How often it gets up (the owner's choice): seconds of rest, how fast it gets bored, seconds before the same game again. */
export type Pace = 'calm' | 'lively' | 'wild';
const PACES: Record<Pace, { rest: number; bored: number; again: number }> = {
  calm: { rest: 14, bored: .012, again: 45 }, lively: { rest: 7, bored: .035, again: 25 }, wild: { rest: 2.5, bored: .15, again: 10 },
};

/** What the pet knows of the page at this moment. */
export interface Senses {
  now: number;                                    // seconds
  platforms: Platform[];
  cursor: { x: number; y: number; at: number } | null;   // `at` = last time it moved
  assistant: { x: number; y: number } | null;
  /** The owner is writing: it stays where it is. */
  calm: boolean;
  /** Buttons, links and fields: on its walks it does not stop in front of them. */
  controls?: { left: number; right: number; top: number; bottom: number }[];
  /** What can be read: it may pass in front of it, it never stays there. */
  texts?: { left: number; right: number; top: number; bottom: number }[];
  /** The assistant sleeps (its presence): the pet too. */
  night: boolean;
}

interface Task { act: PetAct; until: number; goal?: Spot; anim: string; run?: boolean; order?: boolean; started?: boolean; why: string }

/**
 * The pet's head: four needs (energy, boredom, curiosity, affection) give a score to each thing it could do, the best
 * one wins — the «utility AI» of videogames, no model and no dice: every choice has its `why`. It mostly rests; between
 * one trip and the next the time is the owner's choice (`pace`). The pointer is its toy (`hand`): it follows it with its
 * eyes, gives it a paw when it stops close and hops to it when it stops overhead, runs after it only when teased or
 * invited by a click, purrs when stroked. A click is a caress, more of them a game, too many and it sulks.
 */
export class PetBrain {
  energy = .9;
  boredom = .2;
  affection = .3;
  task: Task | null = null;
  pace: Pace = 'calm';
  readonly hand = new Hand();
  readonly news: PetNews[] = [];
  readonly marks: Mark[] = [];
  /** In the arms of the assistant: where, and until when. */
  hug: { x: number; y: number; until: number } | null = null;
  private interests = new Map<Element, { until: number; strength: number }>();
  private visited = new WeakMap<Element, number>();
  /** Blocks with no way to them now: not tried again for a while. */
  private noWay = new Map<number, number>();
  private last: Partial<Record<PetAct, number>> = {};
  private landedAt = -9;
  /** What it shows now before anything else. */
  private pose = { anim: 'happy', until: 0 };
  /** What it shows as soon as it lands. */
  private after: { anim: string; secs: number; mark?: Mark } | null = null;
  private clicks: number[] = [];
  private invitedUntil = 0;
  private sulkUntil = 0;
  private leaving = false;
  private calledAt = -99;
  private hopAt = -99;
  private tossed = false;
  private aimAt = 0;
  private pawUntil = 0;
  private pawAt = -99;
  private strokedAt = -99;
  private movedAt = -99;

  constructor(readonly body: Body) {}

  /** Something worth a look: a new notice, the block the owner just used. */
  notice(el: Element | null | undefined, strength: number, now: number): void {
    if (el) this.interests.set(el, { until: now + 25, strength });
  }

  /** Shows something for a while, standing where it is. */
  show(anim: string, secs: number, now: number, mark?: Mark): void {
    this.pose = { anim, until: now + secs };
    if (mark) this.marks.push(mark);
  }

  /** A hop on the spot, and what it shows when it lands. */
  hop(up: number, anim: string, secs: number, mark?: Mark): void {
    if (!this.body.on) return;
    this.after = { anim, secs, mark };
    this.body.leap(up);
  }

  /** The owner clicked on it. */
  poke(now: number): void {
    const asleep = this.task?.act === 'sleep' && !this.body.moving;
    this.clicks = [...this.clicks.filter(t => now - t < 5), now];
    const n = this.clicks.length;
    this.body.stop();
    this.task = null;
    this.after = null;
    this.pose.until = 0;
    if (Math.abs(this.hand.dx) > 4) this.body.facing = this.hand.dx > 0 ? 1 : -1;
    if (n >= 6 || now < this.sulkUntil) {                               // enough: it turns its back and then goes elsewhere
      if (now >= this.sulkUntil) this.news.push('teased');
      this.body.facing = this.body.facing === 1 ? -1 : 1;
      this.sulkUntil = now + 10;
      this.invitedUntil = 0;
      this.leaving = true;
      this.show('sulk', 3.5, now, 'puff');
      return;
    }
    this.affection = Math.min(1, this.affection + .35);
    this.energy = Math.min(1, this.energy + .15);
    this.invitedUntil = now + 8;
    if (asleep) { this.show('surprised', 1.1, now, 'surprise'); this.news.push('woken'); return; }
    if (n % 3 === 2) this.hop(70, 'play', 1.6, 'note'); else this.show('happy', 2.2, now, 'heart');
    this.news.push('poked');
  }

  /** The owner clicked on an empty place of the page: sometimes it goes and sees. */
  call(at: { x: number; y: number }, s: Senses): boolean {
    const t = this.task;
    if (!this.body.on || this.body.goal || s.calm || s.night || t?.order || t?.act === 'sleep' || t?.act === 'chase' || s.now < this.sulkUntil || s.now < this.pose.until
      || s.now - this.calledAt < PACES[this.pace].again / 2) return false;
    const spot = this.near({ left: at.x, right: at.x, top: at.y + 20, bottom: at.y + 40 }, s.platforms);
    if (!spot || (spot.platform === this.body.on.id && Math.abs(spot.x - this.body.x) < 60)) return false;
    this.calledAt = s.now;
    this.marks.push('question');
    this.task = { act: 'look', goal: spot, until: s.now + 12, anim: 'look', run: true, why: 'the owner clicked there' };
    return true;
  }

  /** Let go by the owner; `shaken` = to and fro before that. */
  thrown(speed: number, shaken = false): void {
    this.task = null;
    this.tossed = speed > 500;
    if (shaken) this.after = { anim: 'dizzy', secs: 2.8, mark: 'dizzy' };
    if (shaken) this.news.push('dizzy'); else if (this.tossed) this.news.push('thrown');
  }

  /** In the assistant's arms for a while, then down again. */
  snuggle(secs: number, now: number): void {
    this.body.grab();
    this.task = null;
    this.sulkUntil = 0;
    this.affection = 1;
    this.hug = { x: this.body.x, y: this.body.y, until: now + secs };
    this.marks.push('heart');
  }

  order(act: PetAct, now: number, goal?: Spot): void {
    this.pose.until = 0;
    this.after = null;
    this.task = { act, goal, order: true, until: now + (act === 'sleep' ? 40 : act === 'cheer' ? 3 : goal ? 16 : 8), anim: ANIM[act], run: act !== 'sleep' && act !== 'sit', why: 'asked by the assistant' };
    if (act === 'chase') this.task.until = now + 7;
    this.body.stop();
  }

  tick(dt: number, s: Senses): void {
    const b = this.body;
    if (this.hug) {
      if (s.now < this.hug.until) { b.x = this.hug.x; b.y = this.hug.y; return; }
      this.hug = null;
      this.after = { anim: 'happy', secs: 1.6, mark: 'heart' };
      b.release(b.facing * 90, -260);
    }
    if (b.held) return;
    if (b.tick(dt, s.platforms, this.bounds)) {
      this.landedAt = s.now;
      if (b.fell > 230 || this.tossed) this.news.push('fell');
      this.tossed = false;
      if (this.after) { this.show(this.after.anim, this.after.secs, s.now + .22, this.after.mark); this.after = null; }
    }
    this.needs(dt, s);
    this.hand.see(s.cursor, b, s.now);
    if (!b.on || s.now < this.landedAt + .22) return;
    if (this.stroked(s) || s.now < this.pose.until) return;
    // Landed half out of the block: a step in.
    if (!b.goal && !this.task?.goal) {
      const [x1, x2] = inner(b.on);
      if (b.x < x1 - 2 || b.x > x2 + 2) { b.go({ platform: b.on.id, x: Math.max(x1, Math.min(x2, b.x)) }); return; }
    }
    if (!this.task || this.over(this.task, s)) this.task = this.choose(s);
    this.act(this.task, s);
    if (this.task) this.watch(this.task, s);      // the block it was going to may just have gone
  }

  bounds = { x1: 20, x2: 1000, floor: 700 };

  private needs(dt: number, s: Senses): void {
    const t = this.task?.act, moving = this.body.moving;
    // Awake it gets tired slowly, a nap lasts a minute or two.
    const e = t === 'sleep' && !moving ? .006 : moving ? (this.body.running ? -.016 : -.006) : -.0015;
    this.energy = Math.max(0, Math.min(1, this.energy + e * dt));
    this.boredom = Math.max(0, Math.min(1, this.boredom + (moving || t === 'play' || t === 'chase' ? -.16 : t === 'sleep' ? 0 : PACES[this.pace].bored) * dt));
    this.affection = Math.max(.1, this.affection - .004 * dt);
    for (const [el, i] of this.interests) if (i.until < s.now || !el.isConnected) this.interests.delete(el);
  }

  private over(t: Task, s: Senses): boolean {
    if (s.now >= t.until) return true;
    if (t.order) return false;
    if (RESTS.has(t.act) && !this.body.goal && s.now - this.movedAt > 4 && this.covering(s)) return true;      // the page changed under it
    if (t.act === 'sleep') return !s.night && this.energy > .95;
    if (t.act === 'chase' && t.why === INVITED) {                       // a short run together, and a caress when the pointer waits for it
      if (!s.calm && this.hand.idle(s.now) < 1.2) return false;
      if (!s.calm && this.hand.far < 170) { this.body.stop(); this.show('happy', 1.6, s.now, 'heart'); }
      return true;
    }
    if (t.act === 'chase') return s.calm || !this.hand.teased(s.now, 2.5);
    if (this.wantsToy(s) || this.invited(s) || (this.leaving && !s.calm)) return true;
    return !s.calm && this.bestInterest() > .85 && t.why !== 'something new';
  }

  private bestInterest(): number { return Math.max(0, ...[...this.interests.values()].map(i => i.strength)); }

  /** The pointer is shaken in front of it. */
  private wantsToy(s: Senses): boolean { return !s.calm && !s.night && this.energy > .25 && this.hand.teased(s.now) && this.since('chase', s.now) > 14; }

  /** After a click on it the pointer goes away: it runs along for a few seconds. */
  private invited(s: Senses): boolean { return s.now < this.invitedUntil && !s.calm && !s.night && this.hand.idle(s.now) < .5 && this.hand.far > 110 && this.hand.far < 900; }

  /** Stroked with the pointer: it stops and purrs, and what made it sulk is forgotten. */
  private stroked(s: Senses): boolean {
    if (!this.hand.strokes(s.now) || this.body.goal || s.now - this.strokedAt < 3) return false;
    this.strokedAt = s.now;
    this.affection = Math.min(1, this.affection + .15);
    this.sulkUntil = 0;
    this.leaving = false;
    this.clicks = [];
    this.show('happy', 2, s.now, 'heart');
    return true;
  }

  /** While it rests: it turns to a pointer that passes by, and gives it a paw when it stops right there. */
  private watch(t: Task, s: Senses): void {
    if (this.body.goal || t.act === 'sleep' || t.act === 'chase' || s.calm) return;
    const h = this.hand;
    if (h.near(s.now) && Math.abs(h.dx) > 12) this.body.facing = h.dx > 0 ? 1 : -1;
    if (h.overhead(s.now)) {
      // A hop to the pointer: often for who is fond of the owner, otherwise as often as it plays.
      if (s.now - this.hopAt > (this.affection > .55 ? 9 : PACES[this.pace].again)) { this.hopAt = s.now; this.hop(Math.max(24, -h.dy - h.size.h * .4), 'happy', 1, 'note'); }
      return;
    }
    if (h.stopped(s.now) && s.now - this.pawAt > 9) { this.pawAt = s.now; this.pawUntil = s.now + 1.5; }
  }

  private since(act: PetAct, now: number): number { return now - (this.last[act] ?? -999); }

  /** Scores of everything it could do now; the highest wins. */
  private choose(s: Senses): Task {
    const { energy: e, boredom: w } = this;
    const { rest, again } = PACES[this.pace];
    const near = this.hand.near(s.now, 900), free = s.calm ? 0 : 1;
    const curious = this.bestInterest() > .85 || (w > .4 && this.since('look', s.now) > again * 2);
    const options: [number, () => Task | null][] = [
      [s.night ? 2 : (1 - e) ** 2 * 1.3, () => ({ act: 'sleep', until: s.now + 120, anim: 'sleep', why: s.night ? 'the assistant sleeps' : 'tired' })],
      [s.now - this.movedAt > 4 && this.covering(s) ? 5 : 0, () => this.stepAside(s)],
      [this.leaving ? 4 * free : 0, () => { this.leaving = false; return this.explore(s); }],
      [this.invited(s) ? 3.5 : 0, () => { this.invitedUntil = 0; return { act: 'chase', until: s.now + 6, anim: 'run', run: true, why: INVITED }; }],
      [this.wantsToy(s) ? 3 : 0, () => ({ act: 'chase', until: s.now + 7, anim: 'run', run: true, why: 'the pointer teases it' })],
      [curious ? this.bestInterest() * (.5 + e) * free : 0, () => this.inspect(s)],
      [s.assistant && this.since('play', s.now) > again * 3 ? w * e * .95 * free : 0, () => this.playWith(s)],
      [w * (.3 + e * .45) * free, () => this.explore(s)],
      [this.affection > .6 && near && this.since('look', s.now) > again * 2 ? this.affection * .8 * free : 0, () => this.comeClose(s)],
      [this.since('groom', s.now) > 40 ? .34 : 0, () => ({ act: 'groom', until: s.now + 4, anim: 'groom', why: 'time to wash' })],
      [.3 + (1 - w) * .25, () => ({ act: 'sit', until: s.now + rest * (2 - w) / (this.bestInterest() > 0 ? 2 : 1), anim: 'sit', why: 'resting' })],
    ];
    options.sort((a, b) => b[0] - a[0]);
    for (const [score, make] of options) {
      const t = score > 0 ? make() : null;
      if (t) {
        this.last[t.act] = s.now;
        if (t.act === 'chase') this.news.push('chase');
        if (t.act === 'sleep') this.news.push('asleep');
        return t;
      }
    }
    return { act: 'sit', until: s.now + 4, anim: 'sit', why: 'resting' };
  }

  private spotOn(p: Platform, x: number): Spot { const [a, b] = inner(p); return { platform: p.id, x: Math.max(a, Math.min(b, x)) }; }

  private inspect(s: Senses): Task | null {
    const [el, i] = [...this.interests].sort((a, b) => b[1].strength - a[1].strength)[0] ?? [];
    if (!el || !i) return null;
    this.interests.delete(el);
    const spot = this.near(el.getBoundingClientRect(), s.platforms);
    return spot && { act: 'look', goal: spot, until: s.now + 12, anim: 'look', run: true, why: 'something new' };
  }

  /** The best place to stand to look at a box: on it, or on the closest block it can get to. */
  near(r: { left: number; right: number; top: number; bottom: number }, platforms: Platform[]): Spot | null {
    const x = (r.left + r.right) / 2, here = this.body.on;
    const spots = platforms.map(p => {
      const spot = this.spotOn(p, x);
      return { spot, far: Math.hypot(spot.x - x, (p.y - r.top) * (p.y < r.top ? 1 : 1.3)) };
    }).sort((a, b) => a.far - b.far);
    if (!here) return spots[0]?.spot ?? null;
    return spots.slice(0, 12).find(({ spot }) => firstStep(platforms, { platform: here.id, x: this.body.x }, spot))?.spot ?? null;
  }

  private playWith(s: Senses): Task | null {
    const a = s.assistant!;
    const spot = this.near({ left: a.x - 30, right: a.x + 30, top: a.y + 40, bottom: a.y + 60 }, s.platforms);
    if (!spot) return null;
    this.news.push('playing');
    spot.x += (this.body.x < a.x ? -1 : 1) * 40;
    return { act: 'play', goal: spot, until: s.now + 11, anim: 'play', run: true, why: 'bored, the assistant is there' };
  }

  /** Would it stand in front of something to press? */
  private inTheWay(x: number, y: number, s: Senses, cards = true): boolean {
    const { w, h } = this.hand.size;
    const over = (c: { left: number; right: number; top: number; bottom: number }) => x + w * .35 > c.left && x - w * .35 < c.right && y - 3 > c.top && y - h * .9 < c.bottom;
    return !!s.controls?.some(c => (cards || c.right - c.left < 130 || c.bottom - c.top < 48) && over(c)) || !!s.texts?.some(over);
  }

  /** It is resting in front of a word or of a small button. */
  private covering(s: Senses): boolean { return !!this.body.on && this.inTheWay(this.body.x, this.body.y, s, false); }

  /** A few steps to the closest place where it covers nothing; the owner writing does not stop it: it is in the way. */
  private stepAside(s: Senses): Task | null {
    const here = this.body.on!, { w } = this.hand.size;
    this.movedAt = s.now;
    for (const cards of [true, false]) {
      const free: { spot: Spot; far: number }[] = [];
      for (const p of s.platforms) {
        const [a, b] = inner(p);
        for (let x = a; ; x = Math.min(b, x + w / 2)) {
          if (!this.inTheWay(x, p.y, s, cards)) free.push({ spot: { platform: p.id, x }, far: Math.hypot(x - this.body.x, (p.y - this.body.y) * 1.5) });
          if (x >= b) break;
        }
      }
      const spot = free.sort((a, b) => a.far - b.far).slice(0, 12).find(f => firstStep(s.platforms, { platform: here.id, x: this.body.x }, f.spot))?.spot;
      if (spot) return { act: 'sit', goal: spot, until: s.now + 12, anim: 'sit', why: 'it was covering something' };
    }
    return null;
  }

  /** The block it has not seen for longest, the closer the better, where it is not in the way. */
  private explore(s: Senses): Task | null {
    // A page made only of cards to press: over a card (a click on the pet presses it), or it would be stuck where it is.
    const best = this.unseen(s, true) ?? this.unseen(s, false);
    return best && { act: 'go', goal: best, until: s.now + 14, anim: 'sit', run: this.energy > .55 && !s.calm, why: 'never been there' };
  }

  private unseen(s: Senses, cards: boolean): Spot | null {
    let best: Spot | null = null, top = 0;
    for (const p of s.platforms) {
      if (p.id === this.body.on?.id || p.x2 - p.x1 < 30 || (this.noWay.get(p.id) ?? 0) > s.now) continue;
      const age = Math.min(1, (s.now - (p.el ? this.visited.get(p.el) ?? -200 : -20)) / 200);
      const far = Math.hypot((p.x1 + p.x2) / 2 - this.body.x, p.y - this.body.y);
      const score = age / (1 + Math.abs(far - 260) / 400);
      if (score <= top) continue;
      // Not always the middle: first the side it comes from, a third into the block.
      const w = p.x2 - p.x1, thirds = [p.x1 + w / 3, p.x2 - w / 3, p.x1, p.x2];
      if (this.body.x > (p.x1 + p.x2) / 2) thirds.reverse().push(...thirds.splice(0, 2));
      const spot = thirds.map(x => this.spotOn(p, x)).find(q => !this.inTheWay(q.x, p.y, s, cards));
      if (spot) { top = score; best = spot; }
    }
    return best;
  }

  private comeClose(s: Senses): Task | null {
    const c = s.cursor!;
    const spot = this.near({ left: c.x - 60, right: c.x - 60, top: c.y + 30, bottom: c.y + 60 }, s.platforms);
    return spot && { act: 'look', goal: spot, until: s.now + 9, anim: 'happy', why: 'likes the owner' };
  }

  private act(t: Task, s: Senses): void {
    const b = this.body;
    if (t.act === 'chase') {
      const c = s.cursor;
      if (!c) { t.until = 0; return; }
      if (s.now < this.aimAt) return;                  // a new way a few times a second is enough
      this.aimAt = s.now + .2;
      const spot = this.near({ left: c.x, right: c.x, top: c.y + 20, bottom: c.y + 40 }, s.platforms);
      if (spot && (!b.goal || b.goal.platform !== spot.platform || Math.abs(b.goal.x - spot.x) > 30)) b.go(spot, true);
      return;
    }
    if (t.goal && !t.started) { t.started = true; b.go(t.goal, !!t.run); return; }
    if (t.goal && !b.goal) {                          // arrived: does its thing for a while
      if (b.on?.id !== t.goal.platform) {              // no way there: something else (an order is done where it is)
        this.noWay.set(t.goal.platform, s.now + 45);
        t.goal = undefined;
        if (t.order) t.until = s.now + 4; else this.task = null;
        return;
      }
      if (b.on?.el) this.visited.set(b.on.el, s.now);
      t.goal = undefined;
      t.until = s.now + (t.act === 'go' ? 2.5 : t.act === 'sleep' ? 40 : 4);
      if (t.order) this.news.push('arrived');
      else if (t.act === 'play') this.news.push('beside');
    }
  }

  /** The animation that shows what it is doing. */
  anim(now: number): string {
    const b = this.body;
    if (this.hug) return 'happy';
    if (b.held) return 'held';
    if (!b.on) return b.vy < 0 ? 'jump' : 'fall';
    if (now < this.landedAt + .22) return 'land';
    if (now < this.pose.until) return this.pose.anim;
    if (b.goal) return b.running ? 'run' : 'walk';
    if (now < this.pawUntil) return 'play';
    if (this.hand.near(now) && (this.task?.act === 'sit' || this.task?.act === 'go')) return 'look';
    return this.task?.act === 'chase' ? 'play' : this.task?.anim ?? 'idle';
  }
}

const RESTS = new Set<PetAct>(['sit', 'go', 'groom', 'sleep']);
const INVITED = 'a click invited it';
const ANIM: Record<PetAct, string> = { go: 'sit', sit: 'sit', sleep: 'sleep', play: 'play', chase: 'run', groom: 'groom', look: 'look', cheer: 'happy' };
