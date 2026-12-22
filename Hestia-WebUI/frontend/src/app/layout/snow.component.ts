import { ChangeDetectionStrategy, Component, ElementRef, afterNextRender, inject } from '@angular/core';
import { CRYSTALS, path, snowfall } from './snow';

/**
 * Falling snow made of real crystals (`snow.ts`). Every flake is painted once and then only moved, by one animation of
 * `transform` that the browser runs by itself: no code of ours works while it snows.
 */
@Component({
  selector: 'hx-snow',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @for (f of flakes; track $index) {
      <svg viewBox="-50 -50 100 100" [style.left.%]="f.left" [style.width.px]="f.size" [style.height.px]="f.size"
           [style.opacity]="f.opacity" [attr.stroke-width]="f.stroke">
        @if (crystals[f.crystal].plate) { <path class="plate" [attr.d]="crystals[f.crystal].plate" /> }
        <path [attr.d]="crystals[f.crystal].lines" />
      </svg>
    }`,
  styles: [`
    :host { position: absolute; inset: 0; color: light-dark(#6a9dcc, #fff); }
    svg { position: absolute; top: -56px; overflow: visible; fill: none; stroke: currentColor; stroke-linecap: round;
          stroke-linejoin: round; will-change: transform; }
    .plate { fill: currentColor; fill-opacity: .18; stroke: none; }
    /* A narrow screen gets every other flake: the same thickness of snow. */
    @media (max-width: 700px) { svg:nth-child(even) { display: none; } }
  `],
})
export class SnowComponent {
  readonly crystals = CRYSTALS;
  readonly flakes = snowfall();

  constructor() {
    const host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
    afterNextRender(() => host.querySelectorAll('svg').forEach((el, i) => {
      const f = this.flakes[i];
      el.animate(path(f), { duration: f.fall * 1000, delay: f.delay * 1000, iterations: Infinity });
    }));
  }
}
