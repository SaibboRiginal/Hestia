import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, afterNextRender, inject, viewChild } from '@angular/core';
import { SHOW, programme } from './fireworks';
import { painter } from './fireworks-painter';

/**
 * Fireworks (`fireworks.ts`, painted by `fireworks-painter.ts`) on one canvas that fills the layer of the effect.
 * Nothing is painted with «reduce motion» (the canvas has no size) nor after the show.
 */
@Component({
  selector: 'hx-fireworks',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<canvas #sky></canvas>`,
  // The colour only says which theme is on: the canvas reads it back.
  styles: [`canvas { position: absolute; inset: 0; width: 100%; height: 100%; color: light-dark(#000, #fff); }`],
})
export class FireworksComponent {
  private readonly sky = viewChild.required<ElementRef<HTMLCanvasElement>>('sky');

  constructor() {
    let frame = 0;
    inject(DestroyRef).onDestroy(() => cancelAnimationFrame(frame));
    afterNextRender(() => {
      const canvas = this.sky().nativeElement, shells = programme(), start = performance.now();
      const paint = painter(canvas);
      const next = () => {
        const t = (performance.now() - start) / 1000;
        if (!canvas.clientWidth || t > SHOW) return;
        paint(shells, t);
        frame = requestAnimationFrame(next);
      };
      next();
    });
  }
}
