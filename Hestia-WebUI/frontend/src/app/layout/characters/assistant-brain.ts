import { Hand } from './hand';
import type { Mark, PetNews } from './pet-brain';

/** What the assistant is really doing, from the chat, the voice and its presence. */
export type Doing = 'idle' | 'think' | 'talk' | 'listen' | 'sleep';
export type AssistantAct = 'go' | 'wave' | 'point' | 'look' | 'judge' | 'cheer' | 'come' | 'sit' | 'sleep' | 'play' | 'chase';
interface Pose { anim: string; until: number }
interface Vec { x: number; y: number }
interface Box { left: number; right: number; top: number; bottom: number; text?: true; read?: true }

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
  // In front of a text being read never: then as far as it takes, where the page has nothing.
  if (reach < area.right && taken.some(b => b.read)) return freeSpot(at, w, h, taken, area, area.right + area.bottom);
  // A wall of cards to press: over a card is better than over a button or a box to write in.
  const small = taken.filter(b => b.text || b.read || b.right - b.left < 260 || b.bottom - b.top < 60);
  return small.length < taken.length ? freeSpot(at, w, h, small, area, reach) : at;
}

const covers = (at: Vec, w: number, h: number, taken: Box[]) => taken.some(b => at.x + w / 2 > b.left && at.x - w / 2 < b.right && at.y + h / 2 > b.top && at.y - h / 2 < b.bottom);

/** Where she waits when something to press or to read is under her home (null = at home). She moves as little as she can: the place
 *  she has is kept while it is free, and she goes back only when home has been free for a while: a page that scrolls or
 *  changes must not keep her flying. `freeAt` = since when home is free (0 = it is not). */
export function waitingSpot(home: Vec, aside: Vec | null, w: number, h: number, taken: Box[], area: Box, freeAt: number, now: number): { aside: Vec | null; freeAt: number } {
  if (!covers(home, w, h, taken)) {
    const since = freeAt || now;
    return { aside: aside && now - since < 6 ? aside : null, freeAt: since };
  }
  if (aside && !covers(aside, w, h, taken) && (Math.hypot(aside.x - home.x, aside.y - home.y) < 300 || taken.some(b => b.read))) return { aside, freeAt: 0 };
  const spot = freeSpot(home, w, h, taken, area);
  // Words and buttons everywhere (a phone): she looks in from the closest side, half out of the window.
  if (covers(spot, w, h, taken.filter(b => b.text || b.read || b.right - b.left < 260 || b.bottom - b.top < 60))) return { aside: { x: home.x < (area.left + area.right) / 2 ? area.left : area.right, y: home.y }, freeAt: 0 };
  return { aside: spot.x === home.x && spot.y === home.y ? null : spot, freeAt: 0 };
}

/** How she comments what the pet just did: the first line is the usual one, the next when it does it again. */
const COMMENTS: Record<PetNews, string[]> = {
  fell: ['facepalm', 'sigh'], thrown: ['judge', 'facepalm'], chase: ['judge', 'eyeroll', 'sigh'], playing: ['wave', 'eyeroll', 'point'],
  poked: ['happy', 'look'], asleep: ['comfort'], arrived: ['happy'], dizzy: ['facepalm', 'comfort'], teased: ['judge', 'eyeroll'], woken: ['judge', 'sigh'],
  beside: ['comfort'],
};
const QUIET = 9;             // seconds between two comments

/**
 * The assistant's figure: it floats, so it can stay anywhere; it goes back to its `home` (where the owner put it)
 * after an errand. It shows what the assistant is doing, watches the pet or the pointer and judges what the pet does.
 * The pointer is noticed too: a wave to who comes back after a while, a smile when stroked, less patience every time.
 */
export class AssistantBrain {
  x = 0;
  y = 0;
  facing: 1 | -1 = -1;
  held = false;
  /** Fading from one place to another: she does not start on her own. */
  waits = false;
  home: Vec = { x: 0, y: 0 };
  /** Where it waits when something to press is under its home; null = home. */
  aside: Vec | null = null;
  /** Carried by the page she is on (it scrolls): no flight, she stays on her seat. */
  carry(dx: number, dy: number): void {
    if (this.held || this.target || !this.aside) return;
    this.x += dx; this.y += dy;
    this.aside = { x: this.aside.x + dx, y: this.aside.y + dy };
  }

  /** She is simply there: no flight across the page. */
  appear(x: number, y: number): void { this.x = x; this.y = y; this.vx = this.vy = 0; }

  private vx = 0;
  private vy = 0;
  private target: Vec | null = null;
  private backAt = 0;
  private pose: Pose | null = null;
  private queued: { anim: string; secs: number; face?: number } | null = null;
  private lastComment = -99;
  private times: Partial<Record<PetNews, number>> = {};
  private watching = false;
  readonly hand = new Hand();
  readonly marks: Mark[] = [];
  private nearAt = -999;
  private strokedAt = -99;
  private strokes = 0;
  private teasedAt = -99;
  private taps: number[] = [];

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

  show(anim: string, secs: number, now: number, mark?: Mark): void { this.play(anim, secs, now); if (mark) this.marks.push(mark); }

  /** A click on it (the page opens the chat): too many in a row and it loses its patience (false). */
  tapped(now: number): boolean {
    this.taps = [...this.taps.filter(t => now - t < 4), now];
    const patient = this.taps.length < 4;
    if (patient) this.show('happy', 1.2, now); else this.show('eyeroll', 1.8, now, 'puff');
    return patient;
  }

  /** Put down somewhere by the owner. */
  dropped(shaken: boolean, now: number): void {
    if (shaken) this.show('facepalm', 2.6, now, 'dizzy'); else this.show('happy', 1.4, now);
  }

  /** What the pointer does to it. */
  private touched(now: number): void {
    const h = this.hand;
    if (h.strokes(now) && now - this.strokedAt > 2.8) {
      this.strokes = now - this.strokedAt > 25 ? 1 : this.strokes + 1;
      this.strokedAt = this.nearAt = now;
      const [anim, mark] = ([['comfort', 'heart'], ['happy', 'heart'], ['judge', undefined], ['eyeroll', 'puff']] as [string, Mark?][])[Math.min(this.strokes, 4) - 1];
      this.show(anim, 2.4, now, mark);
    } else if (h.teased(now) && now - this.teasedAt > 20) {
      this.teasedAt = this.nearAt = now;
      this.show('eyeroll', 1.6, now);
    } else if (h.near(now, 130)) {
      if (now - this.nearAt > 120 && !this.pose) this.play('wave', 1.8, now);
      this.nearAt = now;
    }
  }

  comment(news: PetNews, now: number, busy: boolean): void {
    if (busy || this.held || this.target || now - this.lastComment < QUIET) return;
    const lines = COMMENTS[news], n = this.times[news] ?? 0;
    this.times[news] = n + 1;
    this.lastComment = now;
    this.play(lines[n % lines.length], 2.6, now);
  }

  tick(dt: number, now: number, pet: (Vec & { lively: boolean }) | null, cursor: (Vec & { at: number }) | null): void {
    if (this.held || this.waits) return;
    this.hand.see(cursor, { x: this.x, y: this.y + this.hand.size.h / 2 }, now);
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
    this.touched(now);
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
