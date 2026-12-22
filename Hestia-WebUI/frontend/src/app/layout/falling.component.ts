import { ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, input } from '@angular/core';
import { Kind, path, pieces } from './falling';

/**
 * Snowflakes, leaves, petals, pumpkins, confetti, hearts or stars falling (`falling.ts`). Every piece is painted once and
 * then only moved, by one animation of `transform` that the browser runs by itself: no code of ours works while it falls.
 */
@Component({
  selector: 'hx-falling',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @for (f of falling(); track f) {
      <svg viewBox="-50 -50 100 100" [style.left.%]="f.left" [style.width.px]="f.size" [style.height.px]="f.size" [style.opacity]="f.opacity">
        @for (p of f.parts; track $index) {
          <path [attr.d]="p.d" [style.fill]="colour(p.fill, f.tint)" [style.stroke]="colour(p.line, f.tint)"
                [style.stroke-width]="p.width ?? f.stroke" [style.opacity]="p.opacity" />
        }
      </svg>
    }`,
  styles: [`
    :host { position: absolute; inset: 0; }
    svg { position: absolute; top: -64px; overflow: visible; stroke-linecap: round; stroke-linejoin: round; will-change: transform; }
    /* A narrow screen gets every other piece: the same density. */
    @media (max-width: 700px) { svg:nth-child(even) { display: none; } }
  `],
})
export class FallingComponent {
  readonly kind = input.required<Kind>();
  readonly falling = computed(() => pieces(this.kind()));

  constructor() {
    const host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
    afterRenderEffect(() => {
      const falling = this.falling();
      host.querySelectorAll('svg').forEach((el, i) => {
        const f = falling[i];
        el.animate(path(f), { duration: f.fall * 1000, delay: f.delay * 1000, iterations: Infinity });
      });
    });
  }

  colour(c: number | string | undefined, tint: string[]): string {
    return c === undefined ? 'none' : typeof c === 'number' ? tint[c] : c;
  }
}
