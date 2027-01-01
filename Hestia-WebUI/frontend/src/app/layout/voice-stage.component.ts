import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, HostListener, NgZone, afterRenderEffect, computed, inject, signal, untracked, viewChild } from '@angular/core';
import { Router } from '@angular/router';
import { ButtonComponent, IconComponent, LogoComponent } from '../ui';
import { AppearanceService } from '../services/appearance.service';
import { ChatService } from '../services/chat.service';
import { LiveVoiceService } from '../services/live-voice.service';
import { SessionService } from '../services/session.service';
import { PageChipComponent } from '../features/chat/page-chip.component';
import { QuestionCardComponent } from '../features/chat/question-card.component';
import { assistantName, tr, TrPipe } from '../core/i18n';
import { Mood, VoiceLight } from './voice-light';

const LABELS: Record<string, string> = {
  starting: tr('Turning the microphone on…'), listening: tr('I\'m listening'), hearing: tr('I hear you…'), thinking: tr('Thinking…'), speaking: tr('Speaking'),
};
/** The drawing big enough for a whole page exists for her; anybody else, or nobody: the light alone. */
const FIGURES: Record<string, [string, string]> = { 'builtin:woman': ['/voice/assistant.webp', '/voice/assistant-faces.webp'] };

/**
 * «Talk»: the whole page becomes the conversation by voice — her (when she is on the site) in a light that follows the
 * voice, his words while he says them, hers while she speaks. «Keep it small» leaves a pill over the page in course, and
 * the conversation goes on while he looks around.
 */
@Component({
  selector: 'hx-voice-stage',
  imports: [TrPipe, ButtonComponent, IconComponent, LogoComponent, PageChipComponent, QuestionCardComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (live.on && live.small()) {
      <div class="pill hx-fade-in" role="status" [attr.data-state]="live.state()">
        <button class="open" (click)="live.small.set(false)" [attr.aria-label]="'Back to the whole page' | tr">
          <span class="ring"><hx-icon name="waveform" [size]="18" /></span>
          <span class="txt"><b>{{ label() }}</b>@if (words()) { <small>{{ words() }}</small> }</span>
        </button>
        @if (busy()) { <button hx-btn variant="secondary" size="sm" icon="stop" (click)="live.interrupt()">{{ "alt2::Stop" | tr }}</button> }
        <button hx-btn variant="ghost" size="sm" icon="x" iconOnly [attr.aria-label]="'Close Talk' | tr" (click)="live.stop()"></button>
      </div>
    } @else if (live.on) {
      <dialog class="stage" #stage [attr.aria-label]="'Talk with {assistant} by voice' | tr" (cancel)="$event.preventDefault(); live.stop()">
        <canvas #light aria-hidden="true"></canvas>
        <div class="top">
          <hx-logo [size]="26" /><b>{{ name() }}</b><span class="state" role="status">{{ live.muted() ? ('Microphone closed' | tr) : label() }}</span>
          <button (click)="live.small.set(true)" [title]="'Keep it small' | tr" [attr.aria-label]="'Keep it small and look at the pages' | tr"><hx-icon name="chevron-down" [size]="22" /></button>
        </div>
        <div class="low">
          <div class="cap" [class.his]="live.state() !== 'speaking'" [class.long]="all().length > 34">
            @for (w of all(); track $index) { <i [class.on]="$index < shown()">{{ w }}</i>{{ ' ' }} }
          </div>
          @if (chat.pendingQuestion(); as q) { <div class="ask"><hx-question-card [question]="q" [compact]="true" (answered)="chat.answerQuestion(q.questionId, $event, session.sessionId() || '')" /></div> }
          <hx-page-chip class="pg" />
          <div class="ctl">
            <button (click)="write()"><span><hx-icon name="keyboard" [size]="22" /></span>{{ "Write" | tr }}</button>
            <button (click)="photo.click()"><span><hx-icon name="camera" [size]="22" /></span>{{ "Show" | tr }}</button>
            @if (busy()) { <button (click)="live.interrupt()"><span><hx-icon name="stop" [size]="22" /></span>{{ "alt2::Stop" | tr }}</button> }
            @else { <button (click)="live.muted.set(!live.muted())" [attr.aria-pressed]="live.muted()"><span [class.off]="live.muted()"><hx-icon [name]="live.muted() ? 'mic-off' : 'mic'" [size]="22" /></span>{{ "Microphone" | tr }}</button> }
            <button (click)="live.stop()"><span class="red"><hx-icon name="x" [size]="22" /></span>{{ "Close" | tr }}</button>
          </div>
        </div>
        <input #photo type="file" accept="image/*" capture="environment" hidden (change)="show($event)">
      </dialog>
    }`,
  styles: [`
    .stage { position: fixed; inset: 0; width: 100%; height: 100%; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; overflow: hidden; color: #eef6f8; color-scheme: dark;
             background: radial-gradient(70% 55% at 50% 100%, #12505a, transparent), radial-gradient(60% 50% at 50% 35%, #1b3a78, transparent), #050c12; animation: come .5s var(--ease); }
    .stage::backdrop { background: #050c12; } @keyframes come { from { opacity: 0; } }
    canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
    .top { position: absolute; top: max(16px, env(safe-area-inset-top, 0px)); left: 20px; right: 12px; display: flex; align-items: center; gap: 10px; font-size: 15px; } .top b { font-weight: 600; }
    .state { margin-left: auto; color: #cfe0e5; } .top button { width: 44px; height: 44px; display: grid; place-items: center; border-radius: 50%; color: inherit; } .top button:hover { background: #ffffff1a; }
    .stage::after { content: ''; position: absolute; inset: 62% 0 0; background: linear-gradient(transparent, #050c12c4); pointer-events: none; }   /* words read on any light */
    .low { z-index: 1; position: absolute; left: 0; right: 0; bottom: max(24px, env(safe-area-inset-bottom, 0px)); display: flex; flex-direction: column; align-items: center; gap: 22px; max-height: 74%; justify-content: flex-end; }
    .cap { width: min(860px, calc(100% - 40px)); min-height: 2.6em; display: block; text-align: center; font-weight: 500; letter-spacing: -.012em; line-height: 1.3; font-size: clamp(21px, 2.5vw, 31px); text-wrap: balance; text-shadow: 0 2px 24px #050c12, 0 0 8px #050c12; }
    .cap.long { font-size: clamp(17px, 1.7vw, 22px); max-height: 9.1em; overflow-y: auto; display: flex; flex-wrap: wrap; gap: 0 .28em; justify-content: center; align-content: flex-end; }
    .cap i { font-style: normal; opacity: 0; filter: blur(5px); transition: opacity .45s, filter .45s; } .cap i.on { opacity: 1; filter: none; } .cap.his i { opacity: 1; filter: none; animation: word .4s; }
    @keyframes word { from { opacity: 0; filter: blur(5px); } }
    .ask { width: min(560px, calc(100% - 32px)); overflow: auto; }
    .pg { --chip: #ffffff1f; --chip-icon: #bfe3ea; max-width: min(420px, calc(100% - 40px)); }
    .ctl { display: flex; justify-content: center; gap: clamp(14px, 4vw, 24px); }
    .ctl button { display: grid; justify-items: center; gap: 6px; min-width: 62px; font-size: 13px; color: #d6e4e8; }
    .ctl span { width: 56px; height: 56px; border-radius: 50%; display: grid; place-items: center; background: #ffffff17; box-shadow: inset 0 0 0 1px #ffffff1f; backdrop-filter: blur(14px); transition: background .2s; }
    .ctl button:hover span { background: #ffffff2b; } .ctl .red, .ctl button:hover .red { background: #e25f5f; color: #fff; } .ctl .off, .ctl button:hover .off { background: #eef6f8; color: #0b1d22; }
    .stage :focus-visible { outline: 2px solid #7fe3d6; outline-offset: 3px; }
    .pill { position: fixed; left: 0; right: 0; top: 10px; margin: 0 auto; z-index: 950; display: flex; align-items: center; gap: 8px; width: min(520px, calc(100vw - 24px)); padding: 7px 9px 7px 7px;
            background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--accent); border-radius: var(--radius-full); box-shadow: var(--shadow-3); }
    .open { display: flex; align-items: center; gap: 11px; flex: 1; min-width: 0; text-align: left; color: var(--text); }
    .ring { width: 42px; height: 42px; border-radius: 50%; display: grid; place-items: center; flex: none; background: var(--accent-soft); color: var(--accent); } .pill[data-state=hearing] .ring, .pill[data-state=speaking] .ring { animation: hx-pulse 1s infinite; }
    .txt { min-width: 0; } .txt b { display: block; font-size: 14px; font-weight: 600; } .txt small { display: block; font-size: 13px; color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    @media (max-width: 860px) { .pill { top: calc(66px + env(safe-area-inset-top, 0px)); } }   /* under the bar of the page; the bottom is where he writes */
    @media (prefers-reduced-motion: reduce) { .stage, .ring { animation: none !important; } .cap i { transition: none; animation: none !important; } }
  `],
})
export class VoiceStageComponent {
  readonly live = inject(LiveVoiceService);
  readonly chat = inject(ChatService);
  readonly session = inject(SessionService);
  private look = inject(AppearanceService);
  private router = inject(Router);
  private stage = viewChild<ElementRef<HTMLDialogElement>>('stage');
  private canvas = viewChild<ElementRef<HTMLCanvasElement>>('light');

  readonly name = computed(() => assistantName() || tr('Assistant'));
  readonly label = computed(() => LABELS[this.live.state()] || '');
  readonly busy = computed(() => this.live.state() === 'speaking' || this.live.state() === 'thinking');
  readonly words = computed(() => this.live.state() === 'speaking' ? this.live.saying() : this.live.partial() || (this.live.state() === 'thinking' ? this.live.said() : this.live.unread()));
  readonly all = computed(() => this.words().split(/\s+/).filter(Boolean));
  /** How many words of hers have been spoken (his are there as soon as they are heard). */
  readonly shown = signal(0);
  private figure = computed(() => FIGURES[this.look.assistant()?.id ?? '']);

  constructor() {
    const zone = inject(NgZone);
    let stop = () => {};
    afterRenderEffect(() => {
      const d = this.stage()?.nativeElement, c = this.canvas()?.nativeElement;
      stop();
      stop = () => {};
      if (!d || !c) return;
      if (!d.open) d.showModal();
      untracked(() => zone.runOutsideAngular(() => { stop = this.run(c); }));
    });
    inject(DestroyRef).onDestroy(() => stop());
  }

  private run(c: HTMLCanvasElement): () => void {
    const light = VoiceLight.open(c), files = this.figure(), still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!light) c.style.display = 'none';
    else if (files) void light.load(...files);
    let frame = 0;
    const step = (ms: number) => {
      frame = requestAnimationFrame(step);
      const s = this.live.state();
      const n = s === 'speaking' ? Math.ceil((this.live.spoken() * 1.08 + .04) * this.all().length) : 999;
      if (n !== this.shown()) this.shown.set(n);
      light?.draw(ms / 1000, s === 'speaking' ? 'speak' : s === 'thinking' || s === 'starting' ? 'think' : 'listen', this.live.level(), !!files, still);
    };
    frame = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(frame); light?.close(); };
  }

  write(): void {
    this.live.stop();
    void this.router.navigateByUrl('/chat').then(() => setTimeout(() => document.querySelector<HTMLTextAreaElement>('app-chat-page hx-write-bar textarea')?.focus(), 80));
  }
  show(e: Event): void {
    const field = e.target as HTMLInputElement, photo = field.files?.[0];
    field.value = '';
    if (photo) this.live.show(photo);
  }

  /** Space = the microphone, as in a call. */
  @HostListener('document:keydown', ['$event']) onKey(e: KeyboardEvent): void {
    if (!this.live.on || this.live.small() || e.key !== ' ' || (e.target as HTMLElement).closest('button, input, textarea')) return;
    e.preventDefault();
    this.live.muted.update(v => !v);
  }
}
