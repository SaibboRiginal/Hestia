import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, NgZone, inject, input, viewChild, afterNextRender } from '@angular/core';

/** <hx-voice-wave [level]="mic.level" /> — the voice as it is heard: one bar every 55 ms, the newest on the right. */
@Component({
  selector: 'hx-voice-wave',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: '<canvas #c aria-hidden="true"></canvas>',
  styles: [`:host { display: block; flex: 1; min-width: 0; height: 34px; } canvas { display: block; width: 100%; height: 100%; }`],
})
export class VoiceWaveComponent {
  /** 0…1, read at every step. */
  readonly level = input.required<() => number>();
  /** Nobody is being heard any more: the bars stay still and low. */
  readonly quiet = input(false);
  private canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('c');
  private seen: number[] = [];

  constructor() {
    const zone = inject(NgZone), gone = inject(DestroyRef);
    afterNextRender(() => zone.runOutsideAngular(() => {
      let frame = 0, next = 0;
      const draw = (now: number) => {
        frame = requestAnimationFrame(draw);
        if (now >= next) {
          next = now + 55;
          this.seen.unshift(this.quiet() ? 0 : this.level()());
          this.seen.length = Math.min(this.seen.length, 400);
        }
        this.paint(Math.max(0, 1 - (next - now) / 55));
      };
      frame = requestAnimationFrame(draw);
      gone.onDestroy(() => cancelAnimationFrame(frame));
    }));
  }

  private paint(part: number): void {
    const c = this.canvas().nativeElement, w = c.clientWidth, h = c.clientHeight, d = Math.min(2, devicePixelRatio || 1);
    if (!w) return;
    if (c.width !== Math.round(w * d) || c.height !== Math.round(h * d)) { c.width = Math.round(w * d); c.height = Math.round(h * d); }
    const g = c.getContext('2d')!, look = getComputedStyle(c), step = 5;
    g.setTransform(d, 0, 0, d, 0, 0);
    g.clearRect(0, 0, w, h);
    for (let i = 0, x = w - 3 + step * (1 - part); x > -3; i++, x -= step) {
      const v = this.seen[i];
      const tall = v === undefined ? 2 : Math.max(3, v * h * .94);
      g.fillStyle = look.getPropertyValue(v === undefined ? '--border-strong' : '--accent');
      g.globalAlpha = Math.min(1, x / 40);                        // it fades away on the left
      g.beginPath();
      g.roundRect(x, h / 2 - tall / 2, 2.8, tall, 1.4);
      g.fill();
    }
  }
}
