import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, NgZone, afterRenderEffect, inject, input, viewChild } from '@angular/core';
import { ThemeService } from '../../core/theme/theme.service';
import { EffectsService } from './effects.service';
import { Falling } from './engine';
import { OVER, Painter } from './painter';
import { Kind } from './shapes';

/** Steps a second when nothing is moved by hand: what falls slowly does not need more, and the battery thanks. */
const CALM = 1000 / 26, QUIET = 5;

/**
 * What falls on the home, for as long as it is open: one canvas behind the cards for what is in the air, the blocks' own ones
 * (`<hx-ledge>`) for what lies down. Pointer and fingers move it. It goes out while the owner writes.
 */
@Component({
  selector: 'hx-effects',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { 'aria-hidden': 'true' },
  template: `<canvas #c></canvas>`,
  styles: [`:host, canvas { position: absolute; inset: 0; width: 100%; height: 100%; } canvas { transition: opacity .6s var(--ease); } canvas.quiet { opacity: 0; }`],
})
export class EffectsComponent {
  readonly kind = input.required<Kind>();
  private fx = inject(EffectsService);
  private theme = inject(ThemeService);
  private canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('c');
  private painter!: Painter;
  private id = 0;
  private last = 0;
  private typed = -9;
  /** Since when the owner writes. */
  private since = 0;
  private steps = 0;
  private k = 1;
  private was: { x: number; y: number; t: number } | null = null;

  constructor() {
    const stop = new AbortController(), on = (t: EventTarget, name: string, fn: (e: any) => void) => t.addEventListener(name, fn, { passive: true, capture: true, signal: stop.signal });
    inject(NgZone).runOutsideAngular(() => {
      on(window, 'pointermove', (e: PointerEvent) => { if (e.pointerType === 'mouse') this.hand(e.clientX, e.clientY); });
      // A finger that scrolls is a pointer no more: its touches go on.
      on(window, 'touchstart', () => { this.was = null; });
      on(window, 'touchmove', (e: TouchEvent) => this.hand(e.touches[0].clientX, e.touches[0].clientY));
      on(window, 'keydown', () => { this.typed = performance.now() / 1000; });
      on(window, 'resize', () => this.size());
      on(document, 'visibilitychange', () => this.go());
    });
    afterRenderEffect(() => this.start(this.kind(), this.theme.active().mode === 'dark'));
    inject(DestroyRef).onDestroy(() => {
      stop.abort(); this.stop(); this.fx.falling = null;
      for (const c of this.fx.ledges.keys()) c.getContext('2d')?.clearRect(0, 0, c.width, c.height);
    });
  }

  private start(kind: Kind, dark: boolean): void {
    this.painter = new Painter(kind, dark);
    if (this.fx.falling?.kind !== kind) this.fx.falling = new Falling(kind, innerWidth, innerHeight, new Date().getFullYear(), this.painter.arts);
    for (const l of this.fx.ledges.values()) l.changed = true;
    this.size();
    this.go();
  }
  private size(): void {
    const c = this.canvas().nativeElement;
    this.k = Math.min(devicePixelRatio || 1, this.fx.falling?.snow ? 1 : 1.5);       // a soft flake looks the same with fewer pixels, and costs less
    c.width = innerWidth * this.k; c.height = innerHeight * this.k;
    this.fx.falling?.size(innerWidth, innerHeight);
  }
  private stop(): void { cancelAnimationFrame(this.id); clearTimeout(this.timer); }
  private go(): void { this.stop(); this.last = performance.now() / 1000; if (!document.hidden) this.id = requestAnimationFrame(() => this.frame()); }

  /** The next step: at once while something is moved by hand, otherwise the browser rests in between (an empty frame costs too). */
  private next(wait: number): void {
    clearTimeout(this.timer);
    const ask = () => { this.id = requestAnimationFrame(() => this.frame()); };
    if (wait > 0) this.timer = setTimeout(ask, wait); else ask();
  }
  private timer: ReturnType<typeof setTimeout> | undefined;
  private frame(): void {
    const f = this.fx.falling, now = performance.now() / 1000, dt = now - this.last;
    if (!f) return;
    const quiet = now - this.typed < QUIET;
    if (!quiet) this.since = now;
    const out = now - this.since > .7;                                   // it has faded out: nothing works until the writing ends
    this.next(out ? 300 : f.lively ? 0 : CALM - 12);
    if (dt < 1 / 75) return;
    this.last = now;
    const c = this.canvas().nativeElement;
    c.classList.toggle('quiet', quiet);
    if (out) return;
    this.see(f);
    f.step(Math.min(dt, .05));
    this.painter.air(c.getContext('2d')!, f, this.k);
    // A heap grows slowly: now and then is enough, unless somebody is moving it.
    if (f.lively || ++this.steps % 16 === 0) for (const [el, l] of this.fx.ledges) if (l.on && l.changed) { l.changed = false; this.painter.ledge(el, f, l, Math.min(devicePixelRatio || 1, 2)); }
  }
  /** Where the blocks are now. Out of the window nothing lands and nothing is drawn. */
  private see(f: Falling): void {
    for (const [el, l] of this.fx.ledges) {
      const r = el.getBoundingClientRect();
      l.left = r.left; l.right = r.right; l.top = r.top + OVER;
      l.on = r.width > 60 && r.right > 0 && r.left < innerWidth && l.top > 0 && l.top < innerHeight;
      if (!l.on) continue;
      if (!f.ledges.has(l)) f.add(l); else f.fit(l);
    }
  }
  private hand(x: number, y: number): void {
    const t = performance.now() / 1000, d = this.was ? Math.max(.008, t - this.was.t) : 1, near = d < .2;
    this.fx.cleared += this.fx.falling?.hand(x, y, near ? (x - this.was!.x) / d : 0, near ? (y - this.was!.y) / d : 0) ?? 0;
    this.was = { x, y, t };
  }
}
