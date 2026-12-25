import { GRAVITY, Platform, Spot, Step, firstStep, inner, jumpSpeed } from './path';

/** Feet of the pet at (x, y); `on` = the block it stands on. Pure: the world gives the platforms. */
export class Body {
  x = 0;
  y = 0;
  vx = 0;
  vy = 0;
  on: Platform | null = null;
  facing: 1 | -1 = 1;
  held = false;
  /** Height of the last fall, for whoever comments on it. */
  fell = 0;
  goal: Spot | null = null;
  running = false;
  private through = -1;
  private top = 0;
  private jump: Exclude<Step, { kind: 'walk' }> | null = null;
  private tries = 0;
  private stuck = 0;

  constructor(readonly speed = { walk: 95, run: 260 }) {}

  get moving(): boolean { return !!this.goal || !this.on; }

  place(x: number, y: number): void { this.x = x; this.y = y; this.vx = this.vy = 0; this.leave(); }

  go(goal: Spot, run = false): void { this.goal = goal; this.running = run; this.jump = null; this.tries = 0; }

  stop(): void { this.goal = null; this.jump = null; if (this.on) this.vx = 0; }

  grab(): void { this.held = true; this.stop(); this.on = null; }

  release(vx: number, vy: number): void {
    this.held = false;
    this.vx = Math.max(-1400, Math.min(1400, vx));
    this.vy = Math.max(-1500, Math.min(900, vy));
    this.leave();
  }

  /** A hop on the spot, `up` px high. */
  leap(up: number): void { if (!this.on) return; this.stop(); this.vx = 0; this.vy = -Math.sqrt(2 * GRAVITY * up); this.leave(); }

  private leave(): void { this.on = null; this.top = this.y; }

  /** One step of time; true on the frame it lands. */
  tick(dt: number, platforms: Platform[], bounds: { x1: number; x2: number; floor: number }): boolean {
    if (this.held) return false;
    if (this.on) {
      const was = this.x;
      this.walk(dt, platforms);
      this.keepInside(bounds);
      // Something holds it (the side of the window, a page that moves): it gives up, it never walks on the spot.
      this.stuck = this.goal && this.on && Math.abs(this.x - was) < .01 ? this.stuck + dt : 0;
      if (this.stuck > .4) { this.stuck = 0; this.stop(); }
      return false;
    }
    const before = this.y;
    this.vy = Math.min(1500, this.vy + GRAVITY * dt);
    this.x += this.vx * dt;
    this.y += this.vy * dt;
    this.top = Math.min(this.top, this.y);
    this.keepInside(bounds);
    if (this.vy <= 0) return false;
    let hit: Platform | null = null;
    for (const p of platforms) {
      if (p.id === this.through || before > p.y + 1 || this.y < p.y || this.x < p.x1 - 3 || this.x > p.x2 + 3) continue;
      if (!hit || p.y < hit.y) hit = p;
    }
    if (hit) { this.land(hit, hit.y); return true; }
    if (this.y > bounds.floor + 30) this.comeBack(platforms, bounds);
    return false;
  }

  /** Below the ground (it is cut by the message box, or the window got lower): back at once on the closest block, never out of sight. */
  private comeBack(platforms: Platform[], bounds: { x1: number; x2: number; floor: number }): void {
    let best: Platform | null = null, x = this.x, far = Infinity;
    for (const p of platforms) {
      if (p.y < 0 || p.y > bounds.floor + 1) continue;
      const [a, b] = inner(p), at = Math.max(a, Math.min(b, this.x)), d = Math.abs(at - this.x) + (bounds.floor - p.y) * .5;
      if (d < far) { best = p; x = at; far = d; }
    }
    this.vx = this.vy = 0;
    if (best) { this.x = x; this.top = best.y; this.land(best, best.y); } else this.y = bounds.floor;
  }

  private land(p: Platform, y: number): void {
    this.fell = y - this.top;
    this.y = y; this.on = p; this.vx = this.vy = 0; this.through = -1; this.jump = null;
  }

  private keepInside(b: { x1: number; x2: number }): void {
    if (this.x < b.x1) { this.x = b.x1; this.vx = Math.abs(this.vx) * .4; }
    if (this.x > b.x2) { this.x = b.x2; this.vx = -Math.abs(this.vx) * .4; }
  }

  private walk(dt: number, platforms: Platform[]): void {
    const here = this.on!;
    if (!this.goal) return;
    if (!this.jump) {
      const step = firstStep(platforms, { platform: here.id, x: this.x }, this.goal);
      if (!step || ++this.tries > 40) { this.stop(); return; }
      if (step.kind === 'walk') {
        const [a, b] = inner(here);
        if (this.towards(Math.max(a, Math.min(b, step.x)), dt)) this.stop();
        else this.tries--;
        return;
      }
      this.jump = step;
    }
    const s = this.jump;
    if (s.kind === 'drop' && !s.through) {
      // Off the edge: it falls by itself as soon as the feet are past it.
      this.towards(s.from, dt);
      if (this.x < here.x1 - 4 || this.x > here.x2 + 4) { this.vx = Math.sign(s.from - this.x || this.facing) * 60; this.vy = 0; this.leave(); }
      return;
    }
    if (!this.towards(s.from, dt)) return;
    if (s.kind === 'drop') { this.through = here.id; this.vx = 0; this.vy = 40; this.y += 2; this.leave(); return; }
    const to = platforms.find(p => p.id === s.to.platform);
    if (!to) { this.jump = null; return; }
    const v = jumpSpeed(s.to.x - this.x, here.y - to.y);
    this.vx = v.vx; this.vy = v.vy;
    if (Math.abs(v.vx) > 5) this.facing = v.vx > 0 ? 1 : -1;
    this.leave();
  }

  /** Moves towards x; true when it is there. */
  private towards(x: number, dt: number): boolean {
    const d = x - this.x, step = (this.running ? this.speed.run : this.speed.walk) * dt;
    if (Math.abs(d) <= Math.max(1, step)) { this.x = x; return true; }
    this.facing = d > 0 ? 1 : -1;
    this.x += Math.sign(d) * step;
    return false;
  }
}
