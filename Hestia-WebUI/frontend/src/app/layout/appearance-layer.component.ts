import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, linkedSignal, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter, map } from 'rxjs';
import { CharactersComponent } from './characters/characters.component';
import { falls } from './falling';
import { FallingComponent } from './falling.component';
import { AppearanceService } from '../services/appearance.service';

/**
 * Never in the way (pointer-events off): the light effect of the active graphic profile (snow, leaves, petals,
 * confetti, hearts, stars, pumpkins, a warm sun) — only on Home, and the falling bits fade out after about ten
 * seconds so reading is never disturbed (dossier 2026-10-29-frontend-review-and-tests §6.4) — and the characters on every
 * page (`<hx-characters>`, dossier 2026-12-22-mascot-game).
 * What falls is `<hx-falling>`. With «reduce motion» or the «Animations: reduced» knob the effect is off.
 */
const PHONE = '(max-width: 860px)';
const first = (url: string) => url === '/' || url.startsWith('/today') || url.startsWith('/home');

@Component({
  selector: 'hx-appearance-layer',
  imports: [CharactersComponent, FallingComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (onHome()) {
      @if (effect() === 'sun') {
        <div class="sun" aria-hidden="true"></div>
      } @else if (!over()) {
        @if (kind(); as k) { <div class="fx" aria-hidden="true" (animationend)="ended($event)"><hx-falling [kind]="k" /></div> }
      }
    }
    @if (!crowded()) { @defer (on idle) { <hx-characters /> } }`,
  styles: [`
    .fx, .sun { position: fixed; inset: 0; pointer-events: none; z-index: 5; overflow: hidden; }
    .fx { animation: hx-fx-life 11s var(--ease) forwards; }
    @keyframes hx-fx-life { 0% { opacity: 0; } 8% { opacity: 1; } 75% { opacity: 1; } 100% { opacity: 0; visibility: hidden; } }
    :host-context([data-motion=none]) .fx { display: none; }
    .sun { background: radial-gradient(circle at 92% -6%, color-mix(in srgb, var(--accent) 22%, transparent) 0, transparent 38%); }
    @media (prefers-reduced-motion: reduce) { .fx { display: none; } }
  `],
})
export class AppearanceLayerComponent {
  private look = inject(AppearanceService);
  private router = inject(Router);
  /** The light effect lives on Today and Home only (proposal 4). */
  readonly onHome = toSignal(this.router.events.pipe(filter(e => e instanceof NavigationEnd),
    map(() => first(this.router.url))), { initialValue: first(this.router.url) });
  /** The Chat on a phone: the conversation and its box take the whole width, whoever stands there covers a word or a button. */
  private readonly narrow = signal(matchMedia(PHONE).matches);
  private readonly inChat = toSignal(this.router.events.pipe(filter(e => e instanceof NavigationEnd),
    map(() => this.router.url.startsWith('/chat'))), { initialValue: this.router.url.startsWith('/chat') });
  readonly crowded = computed(() => this.narrow() && this.inChat());
  readonly effect = this.look.lightEffect;
  /** The effect has faded out: its elements leave the page, so nothing keeps moving unseen. A new visit starts it again. */
  readonly over = linkedSignal({ source: () => [this.effect(), this.onHome()], computation: () => false });
  readonly kind = computed(() => { const e = this.effect(); return falls(e) ? e : null; });

  constructor() {
    const m = matchMedia(PHONE), on = () => this.narrow.set(m.matches);
    m.addEventListener('change', on);
    inject(DestroyRef).onDestroy(() => m.removeEventListener('change', on));
  }

  ended(e: AnimationEvent): void { if (e.target === e.currentTarget) this.over.set(true); }
}
