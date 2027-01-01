import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter, map } from 'rxjs';
import { IconComponent } from '../ui';
import { AssistantService } from '../services/assistant.service';
import { LiveVoiceService } from '../services/live-voice.service';
import { MascotService } from '../services/mascot.service';
import { TrPipe } from '../core/i18n';

/**
 * The button at the bottom right of every page: one press and the chat is open, with the page he sees attached
 * (layout/mascot-chat; docs/work/2027-01-01-chat-from-this-page). Writing, dictating and «Talk» are in the chat's own bar.
 * Hidden on the Chat page, while the create panel is open and while the assistant's figure is on screen: a click on her
 * does the same, one door and never two.
 */
@Component({
  selector: 'hx-quick-bubble',
  imports: [TrPipe, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (shown()) {
      <button type="button" class="fab" [class.up]="live.on" [class.live]="live.on" (click)="toggle()" aria-haspopup="dialog" [attr.aria-expanded]="mascot.chatOpen()"
              [attr.aria-label]="'Write or talk with the assistant' | tr" [title]="'Write or talk with the assistant' | tr">
        <hx-icon [name]="mascot.chatOpen() ? 'x' : live.on ? 'waveform' : 'sparkle'" [size]="22" />
      </button>
    }`,
  styles: [`
    .fab { position: fixed; right: 18px; bottom: 18px; z-index: 780; width: 52px; height: 52px; border-radius: 50%; display: grid; place-items: center; background: var(--accent); color: var(--accent-contrast);
           box-shadow: var(--shadow-3); transition: transform var(--dur-fast) var(--ease); }
    .fab:hover { transform: scale(1.05); }
    .fab.live { animation: hx-pulse 1.6s ease-in-out infinite; }
    @media (max-width: 860px) { .fab { right: 14px; bottom: calc(76px + env(safe-area-inset-bottom, 0px)); width: 48px; height: 48px; }   /* above the bottom bar */
      .fab.up { bottom: 146px; } }   /* above the «Talk» bar */
    @media (prefers-reduced-motion: reduce) { .fab { animation: none !important; transition: none; } }
  `],
})
export class QuickBubbleComponent {
  readonly live = inject(LiveVoiceService);
  readonly mascot = inject(MascotService);
  private assistant = inject(AssistantService);
  private router = inject(Router);
  private url = toSignal(this.router.events.pipe(filter(e => e instanceof NavigationEnd), map(() => this.router.url)), { initialValue: this.router.url });
  readonly shown = computed(() => !this.url().startsWith('/chat') && !this.assistant.isOpen() && !this.mascot.present());

  toggle(): void { this.mascot.place.set(null); this.mascot.chatOpen.update(v => !v); }
}
