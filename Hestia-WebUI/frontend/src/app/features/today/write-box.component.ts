import { ChangeDetectionStrategy, Component, inject, input, signal } from '@angular/core';
import { IconComponent, ToastService } from '../../ui';
import { ChatService } from '../../services/chat.service';
import { LiveVoiceService } from '../../services/live-voice.service';
import { MascotService } from '../../services/mascot.service';
import { SessionService } from '../../services/session.service';
import { TrPipe } from '../../core/i18n';

/** The box at the bottom of the home and of the day: a sentence to the assistant, answered in the small chat next to her. */
@Component({
  selector: 'hx-write-box',
  imports: [TrPipe, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <form class="box" (submit)="$event.preventDefault(); send()">
      <input [value]="draft()" (input)="draft.set($any($event.target).value)" [placeholder]="hint()" [attr.aria-label]="'Message' | tr" autocomplete="off" enterkeyhint="send">
      <button type="button" class="ib" (click)="talk()" [attr.aria-label]="(live.on ? 'Stop Talk' : 'Talk') | tr"><hx-icon name="waveform" [size]="18" /></button>
      <button type="submit" class="ib send" [disabled]="!draft().trim() || chat.isStreaming()" [attr.aria-label]="'Send' | tr"><hx-icon name="send" [size]="17" /></button>
    </form>`,
  styles: [`
    .box { display: flex; align-items: center; gap: 6px; padding: 6px 8px 6px 18px; background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--border); border-radius: 28px; box-shadow: var(--shadow-2); }
    .box:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
    input { flex: 1; min-width: 0; height: 42px; border: 0; background: none; font: inherit; font-size: 16px; color: var(--text); outline: none; }
    .ib { width: 42px; height: 42px; display: grid; place-items: center; border-radius: 50%; color: var(--text-3); flex: none; } .ib:hover { background: var(--surface-2); color: var(--text); }
    .send, .send:hover { background: var(--accent); color: var(--accent-contrast); } .send:disabled { opacity: .4; }
  `],
})
export class WriteBoxComponent {
  readonly hint = input('');
  readonly chat = inject(ChatService);
  readonly live = inject(LiveVoiceService);
  private mascot = inject(MascotService);
  private session = inject(SessionService);
  private toasts = inject(ToastService);
  readonly draft = signal('');

  send(): void {
    const t = this.draft().trim();
    if (!t || this.chat.isStreaming()) return;
    void this.chat.sendMessage(t, this.session.sessionId() || '', 'auto', 'generic');
    this.draft.set('');
    this.mascot.chatOpen.set(true);
  }
  talk(): void {
    if (this.live.on) { this.live.stop(); return; }
    void this.live.start().then(() => { if (this.live.error()) this.toasts.error(this.live.error()); });
  }
}
