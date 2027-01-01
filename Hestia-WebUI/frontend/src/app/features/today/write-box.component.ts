import { ChangeDetectionStrategy, Component, ElementRef, OnDestroy, inject, input, signal, viewChild } from '@angular/core';
import { IconComponent, ToastService } from '../../ui';
import { ChatService } from '../../services/chat.service';
import { LiveVoiceService } from '../../services/live-voice.service';
import { MascotService } from '../../services/mascot.service';
import { MicRecorder, VoiceService } from '../../services/voice.service';
import { SessionService } from '../../services/session.service';
import { tr, TrPipe } from '../../core/i18n';

/** The box at the bottom of the home and of the day: a sentence to the assistant, answered in the small chat next to her.
 *  With a `session` (the chat inside a page) it writes there, and its microphone dictates: the words land in the box. */
@Component({
  selector: 'hx-write-box',
  imports: [TrPipe, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <form class="box" (submit)="$event.preventDefault(); send()">
      <textarea #ta rows="1" [value]="draft()" (input)="draft.set($any($event.target).value)" (keydown)="onKey($event)" [placeholder]="dictating() ? ('I\\'m listening: tap again to write the text' | tr) : busy() ? ('I am writing what you said…' | tr) : hint()"
                [attr.aria-label]="'Message' | tr" autocomplete="off" enterkeyhint="send"></textarea>
      @if (session()) {
        <button type="button" class="ib" [class.on]="dictating()" [disabled]="busy()" (click)="dictate()" [attr.aria-pressed]="dictating()" [title]="'Dictate' | tr" [attr.aria-label]="'Dictate' | tr"><hx-icon [name]="dictating() ? 'stop' : 'mic'" [size]="18" /></button>
      } @else {
        <button type="button" class="ib" (click)="talk()" [attr.aria-label]="(live.on ? 'Stop Talk' : 'Talk') | tr"><hx-icon name="waveform" [size]="18" /></button>
      }
      <button type="submit" class="ib send" [disabled]="!draft().trim() || chat.isStreaming()" [attr.aria-label]="'Send' | tr"><hx-icon name="send" [size]="17" /></button>
    </form>`,
  styles: [`
    .box { display: flex; align-items: center; gap: 6px; padding: 6px 8px 6px 18px; background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--border); border-radius: 28px; box-shadow: var(--shadow-2); }
    .box:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
    textarea { flex: 1; min-width: 0; min-height: 42px; max-height: 160px; padding: 10px 0; border: 0; background: none; resize: none; field-sizing: content; font: inherit; font-size: 16px; line-height: 22px; color: var(--text); outline: none; }
    .ib { width: 42px; height: 42px; display: grid; place-items: center; border-radius: 50%; color: var(--text-3); flex: none; } .ib:hover { background: var(--surface-2); color: var(--text); }
    .on, .on:hover { background: var(--danger); color: #fff; animation: hx-pulse 1.4s ease-in-out infinite; }
    .send, .send:hover { background: var(--accent); color: var(--accent-contrast); } .send:disabled { opacity: .4; }
    @media (prefers-reduced-motion: reduce) { .on { animation: none; } }
  `],
})
export class WriteBoxComponent implements OnDestroy {
  readonly hint = input('');
  readonly session = input('');
  readonly context = input('');
  readonly chat = inject(ChatService);
  readonly live = inject(LiveVoiceService);
  private mascot = inject(MascotService);
  private mine = inject(SessionService);
  private toasts = inject(ToastService);
  private voice = inject(VoiceService);
  private mic = new MicRecorder();
  private ta = viewChild<ElementRef<HTMLTextAreaElement>>('ta');
  readonly draft = signal('');
  readonly dictating = signal(false);
  readonly busy = signal(false);

  onKey(e: KeyboardEvent): void { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); this.send(); } }
  send(): void {
    const t = this.draft().trim();
    if (!t || this.chat.isStreaming()) return;
    void this.chat.sendMessage(t, this.session() || this.mine.sessionId() || '', 'auto', 'generic', this.context() || undefined);
    this.draft.set('');
    if (!this.session()) this.mascot.chatOpen.set(true);
  }
  talk(): void {
    if (this.live.on) { this.live.stop(); return; }
    void this.live.start().then(() => { if (this.live.error()) this.toasts.error(this.live.error()); });
  }
  async dictate(): Promise<void> {
    if (!this.dictating()) {
      try { await this.mic.start(); } catch { this.toasts.error(tr('The browser does not give me the microphone')); return; }
      this.dictating.set(true);
      return;
    }
    this.dictating.set(false);
    const out = await this.mic.stop();
    if (!out) return;
    this.busy.set(true);
    try {
      const said = (await this.voice.dictate(out.blob, this.mic.mime)).text?.trim();
      if (said) this.draft.update(d => [d.trim(), said].filter(Boolean).join(' ')); else this.toasts.show(tr('I heard nothing'), 'warning');
    } catch { this.toasts.error(tr('Dictation not available now')); }
    this.busy.set(false);
    this.ta()?.nativeElement.focus();
  }
  ngOnDestroy(): void { if (this.mic.active) void this.mic.stop(true); }
}
