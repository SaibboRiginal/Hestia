/** The pointer as the pet sees it: near, stopped close, shaken in front of it, stroking it. Pure: no DOM. */
export class Hand {
  /** From the pet to the pointer. */
  dx = 0;
  dy = 0;
  /** Size of the pet on the page (px). */
  size = { w: 60, h: 60 };
  private x = NaN;
  private way = 0;
  private movedAt = -99;
  /** When it changed direction near the pet, and when on it. */
  private turns: number[] = [];
  private rubs: number[] = [];

  see(c: { x: number; y: number; at: number } | null, body: { x: number; y: number }, now: number): void {
    if (!c) return;
    this.dx = c.x - body.x;
    this.dy = c.y - (body.y - this.size.h / 2);
    if (c.at === this.movedAt) return;
    this.movedAt = c.at;
    const d = c.x - this.x;
    if (Number.isNaN(d)) { this.x = c.x; return; }
    if (Math.abs(d) < 7) return;
    this.x = c.x;
    const way = Math.sign(d);
    if (way !== this.way && this.way) {
      if (this.on) this.rubs.push(now); else if (this.far < 240) this.turns.push(now);
      this.turns = this.turns.slice(-6);
      this.rubs = this.rubs.slice(-6);
    }
    this.way = way;
  }

  get far(): number { return Math.hypot(this.dx, this.dy); }
  private get on(): boolean { return Math.abs(this.dx) < this.size.w / 2 && Math.abs(this.dy) < this.size.h / 2; }

  /** Moving, within `px`. */
  near(now: number, px = 200): boolean { return now - this.movedAt < 1.4 && this.far < px; }
  /** Still for a moment, right next to it. */
  stopped(now: number): boolean { const t = now - this.movedAt; return t > .35 && t < 3 && !this.on && this.far < this.size.w * 1.3; }
  /** Still for a moment over its head, where a hop gets to it. */
  overhead(now: number): boolean { const t = now - this.movedAt; return t > .35 && t < 3 && Math.abs(this.dx) < this.size.w * .6 && this.dy < -this.size.h * .8 && this.dy > -210; }
  /** Seconds since it last moved. */
  idle(now: number): number { return now - this.movedAt; }
  /** Shaken left and right in front of it. */
  teased(now: number, within = 1.3): boolean { return this.turns.filter(t => now - t < within).length >= 3; }
  /** Moved to and fro on its fur. */
  strokes(now: number): boolean { return this.rubs.filter(t => now - t < 1.6).length >= 2; }
}
