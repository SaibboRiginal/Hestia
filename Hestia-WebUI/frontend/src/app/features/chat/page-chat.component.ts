import { afterRenderEffect, ChangeDetectionStrategy, Component, ElementRef, OnInit, effect, inject, input, output, untracked, viewChild } from '@angular/core';
import { FollowScroll } from '../../ui';
import { ChatService } from '../../services/chat.service';
import { TrPipe } from '../../core/i18n';
import { WriteBoxComponent } from '../today/write-box.component';
import { QuestionCardComponent } from './question-card.component';

/**
 * A conversation on one thing of a page (one house), inside the page: `host.chat(el, …)` of the plugins puts it there.
 * Its own session, so it is found again on that thing from any device; the writing bar is the site's own.
 */
@Component({
  selector: 'hx-page-chat',
  imports: [TrPipe, WriteBoxComponent, QuestionCardComponent],
  providers: [{ provide: ChatService, useFactory: () => { const c = new ChatService(); c.channel = 'page'; return c; } }],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (chat.messages().length) {
      <div class="msgs" #scroller role="log">
        @for (m of chat.messages(); track m.id) {
          @if (m.role === 'user') { <div class="u">{{ m.content }}</div> }
          @else if (m.role === 'assistant') {
            @if (m.content) { <div class="a hx-prose" [class.bad]="m.error" [innerHTML]="m.content"></div> }
            @else { <div class="a wait" role="status">{{ m.status || ('Thinking…' | tr) }}</div> }
          }
        }
      </div>
    }
    @if (chat.pendingQuestion(); as q) { <hx-question-card [question]="q" [compact]="true" (answered)="chat.answerQuestion(q.questionId, $event, session(), 'auto', context())" /> }
    <hx-write-box [hint]="placeholder()" [session]="session()" [context]="context()" />`,
  styles: [`
    :host { display: flex; flex-direction: column; gap: 12px; }
    hx-write-box { margin-right: var(--say-inset, 0px); }        /* clear of the shell's round button */
    .msgs { display: flex; flex-direction: column; gap: 10px; max-height: min(56vh, 520px); overflow: auto; padding: 2px 4px; }
    .u { align-self: flex-end; max-width: 85%; padding: 9px 14px; border-radius: 18px 18px 5px 18px; background: var(--user-bubble); color: var(--user-bubble-text); font-size: 15px; white-space: pre-wrap; overflow-wrap: anywhere; }
    .a { max-width: 95%; font-size: 15px; line-height: 1.55; overflow-wrap: anywhere; } .bad { color: var(--danger); }
    .wait { color: var(--text-3); animation: hx-pulse 1.4s ease-in-out infinite; }
    @media (prefers-reduced-motion: reduce) { .wait { animation: none; } }
  `],
})
export class PageChatComponent implements OnInit {
  readonly chat = inject(ChatService);
  readonly session = input.required<string>();
  readonly context = input('');
  readonly placeholder = input('');
  /** An answer ended: the page may have changed (the assistant works with the same data). */
  readonly answered = output<void>();
  private scroller = viewChild<ElementRef<HTMLElement>>('scroller');
  private follow = new FollowScroll();
  private busy = false;

  constructor() {
    afterRenderEffect(() => this.follow.after(this.scroller()?.nativeElement, this.chat.messages().length));
    effect(() => {
      const now = this.chat.isStreaming();
      if (this.busy && !now) untracked(() => this.answered.emit());
      this.busy = now;
    });
  }
  ngOnInit(): void { void this.chat.resumeConversation(this.session()); }
}
