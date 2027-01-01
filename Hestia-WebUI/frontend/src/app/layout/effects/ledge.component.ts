import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, afterNextRender, inject, viewChild } from '@angular/core';
import { EffectsService } from './effects.service';
import { OVER, UNDER } from './painter';

/** The upper edge of a block where snow, leaves or petals lie down. Put inside the block (`position: relative`, round 24 px). */
@Component({
  selector: 'hx-ledge',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { 'aria-hidden': 'true' },
  template: `<canvas #c></canvas>`,
  styles: [`
    :host { position: absolute; left: -1px; right: -1px; top: ${-OVER - 1}px; height: ${OVER + UNDER}px; pointer-events: none; z-index: 2; }
    canvas { display: block; width: 100%; height: 100%; }
  `],
})
export class LedgeComponent {
  private canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('c');
  constructor() {
    const fx = inject(EffectsService), gone = inject(DestroyRef);
    afterNextRender(() => { const c = this.canvas().nativeElement; fx.add(c); gone.onDestroy(() => fx.remove(c)); });
  }
}
