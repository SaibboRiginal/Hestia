import type { PetNews } from './pet-brain';

/** What the assistant is really doing, from the chat, the voice and its presence. */
export type Doing = 'idle' | 'think' | 'talk' | 'listen' | 'sleep';
export type AssistantAct = 'go' | 'wave' | 'point' | 'look' | 'judge' | 'cheer' | 'come' | 'sit' | 'sleep' | 'play' | 'chase';
interface Pose { anim: string; until: number }
interface Vec { x: number; y: number }
interface Box { left: number; right: number; top: number; bottom: number }

/** The free place closest to `at` for a body of w × h (its middle); `at` itself when it is free or nothing is near. */
export function freeSpot(at: Vec, w: number, h: number, taken: Box[], area: Box, reach = 280): Vec {
  const free = (x: number, y: number) => x - w / 2 >= area.left && x + w / 2 <= area.right && y - h / 2 >= area.top && y + h / 2 <= area.bottom
    && !taken.some(b => x + w / 2 > b.left && x - w / 2 < b.right && y + h / 2 > b.top && y - h / 2 < b.bottom);
  if (!taken.some(b => at.x + w / 2 > b.left && at.x - w / 2 < b.right && at.y + h / 2 > b.top && at.y - h / 2 < b.bottom)) return at;
  for (let r = 14; r <= reach; r += 14) {
    for (let i = 0; i < 16; i++) {
      const x = at.x + r * Math.cos(i * Math.PI / 8), y = at.y + r * Math.sin(i * Math.PI / 8);
      if (free(x, y)) return { x: Math.round(x), y: Math.round(y) };
    }
  }
  // A wall of cards to press: over a card is better than over a button or a box to write in.
  const small = taken.filter(b => b.right - b.left < 260 || b.bottom - b.top < 60);
  return small.length < taken.length ? freeSpot(at, w, h, small, area, reach) : at;
}

/** How she comments what the pet just did: the first line is the usual one, the next when it does it again. */
const COMMENTS: Record<PetNews, string[]> = {
  fell: ['facepalm', 'sigh'], thrown: ['judge', 'facepalm'], chase: ['judge', 'eyeroll', 'sigh'], playing: ['eyeroll', 'judge', 'sigh'],
  poked: ['happy'], asleep: ['comfort'], arrived: ['happy'],
};
const QUIET = 9;             // seconds between two comments

/**
 * The assistant's figure: it floats, so it can stay anywhere; it goes back to its `home` (where the owner put it)
 * after an errand. It shows what the assistant is doing, watches the pet or the pointer and judges what the pet does.
 */
export class AssistantBrain {
  x = 0;
  y = 0;
  facing: 1 | -1 = -1;
  held = false;
  home: Vec = { x: 0, y: 0 };
  /** Where it waits when something to press is under its home; null = home. */
  aside: Vec | null = null;
  private vx = 0;
  private vy = 0;
  private target: Vec | null = null;
  private backAt = 0;
  private pose: Pose | null = null;
  private queued: { anim: string; secs: number; face?: number } | null = null;
  private lastComment = -99;
  private times: Partial<Record<PetNews, number>> = {};
  private watching = false;

  settle(x: number, y: number): void { this.home = { x, y }; this.aside = null; this.x = x; this.y = y; this.target = null; }

  get flying(): boolean { return !!this.target && Math.hypot(this.target.x - this.x, this.target.y - this.y) > 14; }

  play(anim: string, secs: number, now: number): void { this.pose = { anim, until: now + secs }; }

  /** An errand: goes near a point, does its gesture there, then comes back. */
  order(act: AssistantAct, now: number, at?: Vec & { face?: number }): void {
    const anim = { go: 'look', wave: 'wave', point: 'point', look: 'look', judge: 'judge', cheer: 'happy', come: 'wave', sit: 'idle', sleep: 'sleep', play: 'happy', chase: 'look' }[act];
    const secs = act === 'sleep' ? 20 : 4;
    if (!at) { this.play(anim, secs, now); return; }
    this.pose = null;
    this.target = { x: at.x, y: at.y };
    this.queued = { anim, secs, face: at.face };
    this.backAt = now + 14;
  }

  comment(news: PetNews, now: number, busy: boolean): void {
    if (busy || this.held || this.target || now - this.lastComment < QUIET) return;
    const lines = COMMENTS[news], n = this.times[news] ?? 0;
    this.times[news] = n + 1;
    this.lastComment = now;
    this.play(lines[n % lines.length], 2.6, now);
  }

  tick(dt: number, now: number, pet: (Vec & { lively: boolean }) | null, cursor: (Vec & { at: number }) | null): void {
    if (this.held) return;
    const to = this.target ?? this.aside ?? this.home;
    // A critically damped spring: it leaves and arrives softly.
    const k = 14, c = 2 * Math.sqrt(k);
    this.vx += ((to.x - this.x) * k - this.vx * c) * dt;
    this.vy += ((to.y - this.y) * k - this.vy * c) * dt;
    const top = 900, v = Math.hypot(this.vx, this.vy);
    if (v > top) { this.vx *= top / v; this.vy *= top / v; }
    this.x += this.vx * dt;
    this.y += this.vy * dt;
    if (this.target && !this.flying && this.queued) {
      this.play(this.queued.anim, this.queued.secs, now);
      if (this.queued.face !== undefined) this.facing = this.queued.face < this.x ? -1 : 1;
      this.backAt = now + this.queued.secs + .6;
      this.queued = null;
    }
    if (this.target && now > this.backAt) { this.target = null; this.queued = null; }
    if (this.pose && now >= this.pose.until) this.pose = null;
    if (this.flying || v > 120) { if (Math.abs(this.vx) > 30) this.facing = this.vx > 0 ? 1 : -1; return; }
    if (this.target) return;
    const eye = pet?.lively ? pet : cursor && now - cursor.at < 4 ? cursor : pet;
    this.watching = !!eye && eye !== null && (eye === pet ? !!pet?.lively : true);
    if (eye && Math.abs(eye.x - this.x) > 24) this.facing = eye.x > this.x ? 1 : -1;
  }

  /** What to draw: in her hands > flying > what she is really doing > a gesture > watching > still. */
  anim(doing: Doing): string {
    if (this.held) return 'held';
    if (this.flying) return 'fly';
    if (doing === 'talk' || doing === 'listen' || doing === 'think') return doing;
    if (this.pose) return this.pose.anim;
    if (doing === 'sleep') return 'sleep';
    return this.watching ? 'look' : 'idle';
  }
}
