import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, linkedSignal, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter, map } from 'rxjs';
import { CharactersComponent } from './characters/characters.component';
import { EffectsComponent } from './effects/effects.component';
import { falls } from './effects/shapes';
import { FireworksComponent } from './fireworks.component';
import { ThemeService } from '../core/theme/theme.service';
import { AppearanceService } from '../services/appearance.service';

/**
 * Never in the way (pointer-events off, behind the cards and the words): the light effect of the active graphic profile (snow, leaves, petals,
 * confetti, hearts, stars, pumpkins, fireworks, a warm sun), only on Home, and the characters on every page (`<hx-characters>`,
 * dossier 2026-12-22-mascot-game). What falls is `<hx-effects>`: soft and there for as long as the page is open, out while the
 * owner writes (dossier 2027-01-01-blocks-effects-speed). New Year starts with `<hx-fireworks>`, about ten seconds. With «reduce motion» or the «Animations: reduced» knob the effect is off.
 */
const PHONE = '(max-width: 860px)', SLOW = '(prefers-reduced-motion: reduce)';
const first = (url: string) => url === '/' || url.startsWith('/today') || url.startsWith('/home');

@Component({
  selector: 'hx-appearance-layer',
  imports: [CharactersComponent, EffectsComponent, FireworksComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (onHome()) {
      @if (effect() === 'sun') {
        <div class="sun" aria-hidden="true"></div>
      } @else if (effect() === 'fireworks' && !over()) {
        <div class="fx show" aria-hidden="true" (animationend)="ended($event)"><hx-fireworks /></div>
      } @else if (!still()) {
        @if (kind(); as k) { <div class="fx" aria-hidden="true"><hx-effects [kind]="k" /></div> }
      }
    }
    @if (!crowded()) { @defer (on idle) { <hx-characters /> } }`,
  styles: [`
    /* Behind the cards and the words, never over them (2026-12-25); the page's own backdrop stays under it (styles.scss). */
    .fx, .sun { position: fixed; inset: 0; pointer-events: none; z-index: -1; overflow: hidden; }
    /* Fireworks go out by themselves: the last ones are not dimmed while they open. */
    .fx.show { animation: hx-fx-show 11s var(--ease) forwards; }
    @keyframes hx-fx-show { 0% { opacity: 1; } 90% { opacity: 1; } 100% { opacity: 0; visibility: hidden; } }
    :host-context([data-motion=none]) .fx { display: none; }
    .sun { background: radial-gradient(circle at 92% -6%, color-mix(in srgb, var(--accent) 22%, transparent) 0, transparent 38%); }
    @media (prefers-reduced-motion: reduce) { .fx { display: none; } }
  `],
})
export class AppearanceLayerComponent {
  private look = inject(AppearanceService);
  private theme = inject(ThemeService);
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
  /** The fireworks are over: they leave the page, so nothing keeps moving unseen. A new visit starts them again. */
  readonly over = linkedSignal({ source: () => [this.effect(), this.onHome()], computation: () => false });
  /** What falls: the effect of the day, otherwise what the season lays on the cards. */
  readonly kind = computed(() => [this.effect(), this.look.now()?.decor?.topping ?? ''].find(falls) ?? null);
  /** «Reduce motion» or «Animations: none»: nothing falls. */
  private readonly slow = signal(matchMedia(SLOW).matches);
  readonly still = computed(() => this.slow() || this.theme.knobs().motion === 'none');

  constructor() {
    const m = matchMedia(PHONE), on = () => this.narrow.set(m.matches);
    const s = matchMedia(SLOW), calm = () => this.slow.set(s.matches);
    m.addEventListener('change', on); s.addEventListener('change', calm);
    inject(DestroyRef).onDestroy(() => { m.removeEventListener('change', on); s.removeEventListener('change', calm); });
  }

  ended(e: AnimationEvent): void { if (e.target === e.currentTarget) this.over.set(true); }
}
