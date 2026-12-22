import { Body } from './body';
import { Platform, Spot, firstStep, inner } from './path';

/** What the pet can be told to do (by the brain, or by an order of the assistant). */
export type PetAct = 'go' | 'sit' | 'sleep' | 'play' | 'chase' | 'groom' | 'look' | 'cheer';
export type PetNews = 'fell' | 'thrown' | 'chase' | 'poked' | 'asleep' | 'playing' | 'arrived';

/** What the pet knows of the page at this moment. */
export interface Senses {
  now: number;                                    // seconds
  platforms: Platform[];
  cursor: { x: number; y: number; at: number } | null;   // `at` = last time it moved
  assistant: { x: number; y: number } | null;
  /** The owner is writing: no running around. */
  calm: boolean;
  /** The assistant sleeps (its presence): the pet too. */
  night: boolean;
}

interface Task { act: PetAct; until: number; goal?: Spot; anim: string; run?: boolean; order?: boolean; started?: boolean; why: string }

/**
 * The pet's head: four needs (energy, boredom, curiosity, affection) give a score to each thing it could do, the best
 * one wins — the «utility AI» of videogames, no model and no dice: every choice has its `why`.
 */
export class PetBrain {
  energy = .9;
  boredom = .5;
  affection = .3;
  task: Task | null = null;
  readonly news: PetNews[] = [];
  private interests = new Map<Element, { until: number; strength: number }>();
  private visited = new WeakMap<Element, number>();
  /** Blocks with no way to them now: not tried again for a while. */
  private noWay = new Map<number, number>();
  private last: Partial<Record<PetAct, number>> = {};
  private landedAt = -9;
  private happyUntil = 0;
  private tossed = false;
  private aimAt = 0;

  constructor(readonly body: Body) {}

  /** Something worth a look: a new notice, the block the owner just used. */
  notice(el: Element | null | undefined, strength: number, now: number): void {
    if (el) this.interests.set(el, { until: now + 25, strength });
  }

  /** The owner tapped it. */
  poke(now: number): void {
    this.affection = Math.min(1, this.affection + .35);
    this.energy = Math.min(1, this.energy + .15);
    this.body.stop();
    this.task = null;
    this.happyUntil = now + 2.4;
    this.news.push('poked');
  }

  thrown(speed: number): void { this.task = null; this.tossed = speed > 500; if (this.tossed) this.news.push('thrown'); }

  order(act: PetAct, now: number, goal?: Spot): void {
    this.happyUntil = 0;
    this.task = { act, goal, order: true, until: now + (act === 'sleep' ? 40 : act === 'cheer' ? 3 : goal ? 16 : 8), anim: ANIM[act], run: act !== 'sleep' && act !== 'sit', why: 'asked by the assistant' };
    if (act === 'chase') this.task.until = now + 7;
    this.body.stop();
  }

  tick(dt: number, s: Senses): void {
    const b = this.body;
    if (b.held) return;
    if (b.tick(dt, s.platforms, this.bounds)) {
      this.landedAt = s.now;
      if (b.fell > 230 || this.tossed) this.news.push('fell');
      this.tossed = false;
    }
    this.needs(dt, s);
    if (!b.on || s.now < this.landedAt + .22 || s.now < this.happyUntil) return;
    if (!this.task || this.over(this.task, s)) this.task = this.choose(s);
    this.act(this.task, s);
  }

  bounds = { x1: 20, x2: 1000, floor: 700 };

  private needs(dt: number, s: Senses): void {
    const t = this.task?.act, moving = this.body.moving;
    const e = t === 'sleep' && !moving ? .022 : moving ? (this.body.running ? -.016 : -.006) : .003;
    this.energy = Math.max(0, Math.min(1, this.energy + e * dt));
    this.boredom = Math.max(0, Math.min(1, this.boredom + (moving || t === 'play' || t === 'chase' ? -.11 : t === 'sleep' ? 0 : .08) * dt));
    this.affection = Math.max(.1, this.affection - .004 * dt);
    for (const [el, i] of this.interests) if (i.until < s.now || !el.isConnected) this.interests.delete(el);
  }

  private over(t: Task, s: Senses): boolean {
    if (s.now >= t.until) return true;
    if (t.order) return false;
    if (t.act === 'sleep') return !s.night && this.energy > .95;
    if (s.calm && t.act === 'chase') return true;
    return this.bestInterest() > .85 && t.why !== 'something new';
  }

  private bestInterest(): number { return Math.max(0, ...[...this.interests.values()].map(i => i.strength)); }

  private since(act: PetAct, now: number): number { return now - (this.last[act] ?? -999); }

  /** Scores of everything it could do now; the highest wins. */
  private choose(s: Senses): Task {
    const { energy: e, boredom: w } = this;
    const near = s.cursor && s.now - s.cursor.at < 1.5 ? Math.hypot(s.cursor.x - this.body.x, s.cursor.y - this.body.y) : Infinity;
    const lively = s.calm ? .35 : 1;
    const options: [number, () => Task | null][] = [
      [s.night ? 2 : (1 - e) ** 2 * 1.3, () => ({ act: 'sleep', until: s.now + (s.night ? 120 : 45), anim: 'sleep', why: s.night ? 'the assistant sleeps' : 'tired' })],
      [this.bestInterest() * (.5 + e) * lively, () => this.inspect(s)],
      [near < 480 && this.since('chase', s.now) > 25 && !s.calm ? e * (.45 + w * .6) : 0,
        () => ({ act: 'chase', until: s.now + 6, anim: 'run', run: true, why: 'the pointer moves nearby' })],
      [s.assistant && this.since('play', s.now) > 30 ? w * e * .95 * lively : 0, () => this.playWith(s)],
      [w * (.3 + e * .45) * lively, () => this.explore(s)],
      [this.affection > .6 && near < 900 && this.since('look', s.now) > 20 ? this.affection * .8 : 0, () => this.comeClose(s)],
      [this.since('groom', s.now) > 40 ? .34 : 0, () => ({ act: 'groom', until: s.now + 4, anim: 'groom', why: 'time to wash' })],
      [.3 + (1 - w) * .25, () => ({ act: 'sit', until: s.now + 2.5 + (1 - w) * 3, anim: 'sit', why: 'resting' })],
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

  /** The block it has not seen for longest, the closer the better. */
  private explore(s: Senses): Task | null {
    let best: Platform | null = null, top = 0;
    for (const p of s.platforms) {
      if (p.id === this.body.on?.id || p.x2 - p.x1 < 30 || (this.noWay.get(p.id) ?? 0) > s.now) continue;
      const age = Math.min(1, (s.now - (p.el ? this.visited.get(p.el) ?? -200 : -20)) / 200);
      const far = Math.hypot((p.x1 + p.x2) / 2 - this.body.x, p.y - this.body.y);
      const score = age / (1 + Math.abs(far - 260) / 400);
      if (score > top) { top = score; best = p; }
    }
    if (!best) return null;
    const w = best.x2 - best.x1;
    // Not always the middle: the side it comes from, a third into the block.
    const x = this.body.x < (best.x1 + best.x2) / 2 ? best.x1 + w / 3 : best.x2 - w / 3;
    return { act: 'go', goal: this.spotOn(best, x), until: s.now + 14, anim: 'sit', run: this.energy > .55 && !s.calm, why: 'never been there' };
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
    }
  }

  /** The animation that shows what it is doing. */
  anim(now: number): string {
    const b = this.body;
    if (b.held) return 'held';
    if (!b.on) return b.vy < 0 ? 'jump' : 'fall';
    if (now < this.landedAt + .22) return 'land';
    if (now < this.happyUntil) return 'happy';
    if (b.goal) return b.running ? 'run' : 'walk';
    return this.task?.act === 'chase' ? 'play' : this.task?.anim ?? 'idle';
  }
}

const ANIM: Record<PetAct, string> = { go: 'sit', sit: 'sit', sleep: 'sleep', play: 'play', chase: 'run', groom: 'groom', look: 'look', cheer: 'happy' };
