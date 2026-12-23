import type { AssistantBrain } from './assistant-brain';
import type { PetBrain, PetNews } from './pet-brain';

/**
 * What the two do with each other: small scenes of a few seconds, always the same ones in turn (no dice, no model).
 * The pet goes to her by itself when it is bored, or the owner puts one next to the other.
 */
export class Together {
  private todo: { at: number; fn: (now: number) => void }[] = [];
  private turn = 0;

  constructor(private pet: PetBrain, private her: AssistantBrain) {}

  /** What the pet just did; `busy` = the assistant is talking, thinking… and has no time. */
  news(n: PetNews, now: number, busy: boolean): void {
    if (n !== 'beside') { this.her.comment(n, now, busy); return; }
    if (busy || this.her.held || this.her.flying) return;               // it plays there on its own
    this.look();
    [this.cuddle, this.trick, this.fright][this.turn++ % 3].call(this, now);
  }

  /** The owner put one next to the other. */
  cuddle(now: number): void {
    this.look();
    this.her.show('comfort', 3, now, 'heart');
    this.after(now + .5, t => this.pet.show('happy', 2.4, t, 'heart'));
  }

  /** She points, it jumps, she is pleased. */
  private trick(now: number): void {
    this.her.show('point', 1.4, now);
    this.after(now + .8, () => this.pet.hop(90, 'play', 1.4, 'note'));
    this.after(now + 1.9, t => this.her.show('happy', 1.8, t, 'heart'));
  }

  /** It jumps up at her, she is startled and then rolls her eyes. */
  private fright(now: number): void {
    this.pet.hop(80, 'happy', 2, 'note');
    this.after(now + .25, t => this.her.show('surprised', 1.2, t, 'surprise'));
    this.after(now + 1.5, t => this.her.show('eyeroll', 1.6, t));
  }

  /** The owner drops the pet on her: she holds it for a while. */
  hold(now: number): void {
    this.todo = [];
    this.her.show('comfort', 3.2, now, 'heart');
    this.pet.snuggle(3, now);
    this.carry();
  }

  /** The two are close enough to touch. */
  get close(): boolean { return Math.hypot(this.pet.body.x - this.her.x, this.pet.body.y - this.her.y - this.her.hand.size.h / 2) < 110; }

  /** The pet was let go on her. */
  get onHer(): boolean {
    const { w, h } = this.her.hand.size, b = this.pet.body;
    return Math.abs(b.x - this.her.x) < w * .8 && Math.abs(b.y - this.pet.hand.size.h / 2 - this.her.y) < h * .65;
  }

  tick(now: number): void {
    this.carry();
    for (const t of this.todo.filter(t => t.at <= now)) t.fn(now);
    this.todo = this.todo.filter(t => t.at > now);
  }

  private carry(): void {
    if (this.pet.hug) Object.assign(this.pet.hug, { x: this.her.x + this.her.facing * 6, y: this.her.y + this.her.hand.size.h * .2 });
  }
  private after(at: number, fn: (now: number) => void): void { this.todo.push({ at, fn }); }
  private look(): void { this.pet.body.facing = this.her.x > this.pet.body.x ? 1 : -1; }
}
