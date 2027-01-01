import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

const COLOURS: Record<string, string[]> = {
  lights: ['#ffb648', '#ff6b5e', '#6fd39a', '#ffd98a'], hearts: ['#e2558f', '#f08cb4', '#d93a6a'], eggs: ['#f2c14e', '#8fc93a', '#e58fb1', '#6db3e8'],
  pumpkins: ['#ea7a1a', '#8b5cf6', '#ea7a1a'], balloons: ['#d97706', '#db2777', '#3b6fe0', '#22a06b'], flags: ['#8b5cf6', '#d97706', '#22a06b', '#e2558f'],
};
/** What hangs from the string, around 0,0 (the string is at the top). */
const SHAPES: Record<string, string> = {
  hearts: 'M0 14C-9 7-10 0-5-1-2-1.500 0 1 0 3 0 1 2-1.500 5-1 10 0 9 7 0 14Z', eggs: 'M0-1C5-1 7.500 6 7.500 9.500A7.500 7 0 0 1-7.500 9.500C-7.500 6-5-1 0-1Z',
  pumpkins: 'M0 2C6-1 11 3 10 8 9 14 4 14 0 13-4 14-9 14-10 8-11 3-6-1 0 2ZM-1 2-1-2H2L1 2Z',
  balloons: 'M0-14C6-14 8-9 8-6 8-1 3 2 1 3L2 5H-2L-1 3C-3 2-8-1-8-6-8-9-6-14 0-14Z', flags: 'M-8-2H8L0 13Z',
};
const STEP = 34;

/** A garland across the top of the home on a holiday: lights that breathe, hearts, eggs, pumpkins, balloons, flags. */
@Component({
  selector: 'hx-garland',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { 'aria-hidden': 'true' },
  template: `
    <svg [attr.width]="width" height="52" [attr.viewBox]="'0 0 ' + width + ' 52'">
      <path [attr.d]="string" fill="none" stroke="var(--border-strong)" stroke-width="1.500" />
      @for (p of parts(); track p.x) {
        <g [attr.transform]="'translate(' + p.x + ' ' + p.y + ')'">
          @if (shape(); as d) { <path [attr.d]="d" [attr.fill]="p.c" opacity=".92" /> }
          @else { <circle cy="7" r="3.800" [attr.fill]="p.c" /> }
        </g>
      }
    </svg>
    @if (!shape()) {
      @for (turn of [0, 1]; track turn) {
        <svg class="glow" [style.animation-delay.s]="-turn * 1.6" [attr.width]="width" height="52" [attr.viewBox]="'0 0 ' + width + ' 52'">
          @for (p of parts(); track p.x; let i = $index) { @if (i % 2 === turn) { <circle [attr.cx]="p.x" [attr.cy]="p.y + 7" r="11" [attr.fill]="p.c" opacity=".48" /> } }
        </svg>
      }
    }`,
  styles: [`
    :host { position: absolute; inset: 0 0 auto; height: 52px; overflow: hidden; pointer-events: none; z-index: 0; }
    svg { position: absolute; left: 0; top: 0; }
    /* Two strips of light that breathe in turn, each one moved by the graphics chip: eighty circles animated one by one inside a
       drawing were painted again by the processor at every frame, half of the time of a phone (2027-01-01). */
    .glow { opacity: .42; animation: glow 3.2s ease-in-out infinite; will-change: opacity; } @keyframes glow { 50% { opacity: .9; } }
    :host-context([data-motion=none]) .glow { animation: none; } @media (prefers-reduced-motion: reduce) { .glow { animation: none; } }
  `],
})
export class GarlandComponent {
  readonly kind = input('lights');
  readonly width = 2720;
  private y(x: number): number { return 8 + 14 * Math.sin(Math.PI * ((x % (STEP * 4)) / (STEP * 4))); }
  readonly string = 'M0 8' + Array.from({ length: Math.ceil(this.width / (STEP * 4)) }, (_, i) => ` Q${(i + .5) * STEP * 4} 36 ${(i + 1) * STEP * 4} 8`).join('');
  readonly shape = computed(() => SHAPES[this.kind()] ?? '');
  readonly parts = computed(() => {
    const c = COLOURS[this.kind()] ?? COLOURS['lights'];
    return Array.from({ length: Math.floor(this.width / STEP) }, (_, i) => ({ x: (i + .5) * STEP, y: this.y((i + .5) * STEP), c: c[i % c.length] }));
  });
}

/** What lies on a card in a season: a cap of snow, a few leaves, a few petals. */
@Component({
  selector: 'hx-topping',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { 'aria-hidden': 'true', '[attr.data-kind]': 'kind()' },
  template: `
    @if (kind() === 'snow') {
      <svg class="cap" viewBox="0 0 170 24" preserveAspectRatio="none">
        <path d="M3 15 C6 3 24 1 40 4 S66 1 86 3 S118 0 134 4 S163 2 167 15 C165 21 157 18 151 14 S138 20 129 14 S112 12 101 15 S84 23 74 15 S56 12 46 14 S34 21 24 14 S6 21 3 15Z" fill="#f4fafd" />
        <path d="M6 14 C14 8 30 9 46 10 S90 9 120 9 S158 9 164 14" stroke="#cfe2ec" stroke-width="1.500" fill="none" opacity=".8" vector-effect="non-scaling-stroke" />
      </svg>
    } @else if (kind() === 'leaves') {
      <svg class="bit" viewBox="0 0 64 26">
        <path d="M6 22C4 12 12 5 23 6 24 16 16 23 6 22Zm0 0L18 11" fill="#c2570c" stroke="#8a3c08" stroke-width="1" /><path d="M26 23C28 13 37 9 46 13 43 22 35 26 26 23Zm0 0L39 16" fill="#d9971e" stroke="#9a6810" stroke-width="1" />
        <path d="M46 24C47 18 52 15 59 17 57 23 52 26 46 24Z" fill="#a8421a" />
      </svg>
    } @else if (kind() === 'petals') {
      <svg class="bit" viewBox="0 0 64 26">
        <path d="M8 22C6 14 14 9 21 13 20 21 15 24 8 22Z" fill="#f4a9c4" /><path d="M24 23C26 17 33 15 38 19 34 24 29 26 24 23Z" fill="#f7c5d7" /><path d="M42 24C42 17 48 14 54 17 53 23 48 26 42 24Z" fill="#ee90b2" />
      </svg>
    }`,
  styles: [`
    :host { position: absolute; left: -3px; right: -3px; top: -11px; height: 24px; pointer-events: none; z-index: 2; }
    .cap { width: 100%; height: 24px; display: block; filter: drop-shadow(0 1px 1px rgba(20, 50, 70, .18)); }
    .bit { position: absolute; right: 14px; top: -7px; height: 24px; }
  `],
})
export class ToppingComponent { readonly kind = input(''); }
