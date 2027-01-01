import { Injectable } from '@angular/core';
import type { Falling, Ledge } from './engine';

/** Where the blocks, the characters and the engine meet: a block lends its upper edge, who walks or flies moves what is there. */
@Injectable({ providedIn: 'root' })
export class EffectsService {
  /** What falls now; null = nothing. */
  falling: Falling | null = null;
  readonly ledges = new Map<HTMLCanvasElement, Ledge>();
  private seeds = 0;
  /** Cleared with the pointer since the last time somebody asked. */
  cleared = 0;

  add(canvas: HTMLCanvasElement): void {
    this.ledges.set(canvas, { left: 0, right: 0, top: 0, round: 24, seed: ++this.seeds * 1.9, on: false, up: new Float32Array(0), bits: [], changed: true });
  }
  remove(canvas: HTMLCanvasElement): void {
    const l = this.ledges.get(canvas);
    if (l) this.falling?.ledges.delete(l);
    this.ledges.delete(canvas);
  }
}
