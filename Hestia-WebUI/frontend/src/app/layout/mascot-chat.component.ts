import { afterRenderEffect, ChangeDetectionStrategy, Component, ElementRef, HostListener, computed, effect, inject, untracked, viewChild } from '@angular/core';
import { Router } from '@angular/router';
import { FollowScroll, IconComponent } from '../ui';
import { assistantName, tr, TrPipe } from '../core/i18n';
import { QuestionCardComponent } from '../features/chat/question-card.component';
import { AnswerThingsComponent, hrefOf, thingsOf } from '../features/chat/things.component';
import { WriteBarComponent } from '../features/chat/write-bar.component';
import { PluginsService } from '../features/plugins/plugins.service';
import { ChatMessage, Shows } from '../models/chat.models';
import { ChatDoorService } from '../services/chat-door.service';
import { ChatService } from '../services/chat.service';
import { ChatsService, ChatSummary } from '../services/chats.service';
import { LiveVoiceService } from '../services/live-voice.service';
import { MascotService } from '../services/mascot.service';
import { SessionService } from '../services/session.service';

/**
 * The small chat of the assistant's button, or of a click on her figure: it opens where the owner is with the page he
 * sees already attached, to take off if he wants to start from nothing (docs/work/2027-01-01-chat-from-this-page).
 * Opened again on the same page it goes on. Same conversation as the Chat page: «Open» continues there.
 */
@Component({
  selector: 'hx-mascot-chat',
  imports: [TrPipe, IconComponent, QuestionCardComponent, WriteBarComponent, AnswerThingsComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (mascot.chatOpen()) {
      <section class="mc hx-fade-in" [class.few]="!shown().length" [style]="spot()" role="dialog" [attr.aria-label]="name()">
        <header>
          <b>{{ name() }}</b>
          <span class="grow"></span>
          @if (chat.messages().length) { <button class="ib" [disabled]="chat.isStreaming()" (click)="again()" [title]="'New conversation' | tr" [attr.aria-label]="'New conversation' | tr"><hx-icon name="plus" [size]="17" /></button> }
          <button class="ib" (click)="openFull()" [title]="'Open in chat' | tr" [attr.aria-label]="'Open in chat' | tr"><hx-icon name="external" [size]="16" /></button>
          <button class="ib" (click)="mascot.chatOpen.set(false)" [title]="'Close' | tr" [attr.aria-label]="'Close' | tr"><hx-icon name="x" [size]="16" /></button>
        </header>
        <div class="msgs" #scroller>
          @for (m of shown(); track m.id) {
            @if (m.role === 'user') { <div class="u">@for (f of m.files ?? []; track $index) { @if (f.url) { <img [src]="f.url" [alt]="f.name"> } @else { <span><hx-icon name="file" [size]="13" /> {{ f.name }}</span> } }{{ m.content }}</div> }
            @else if (m.role === 'assistant') {
              @if (m.content) { <div class="a" [innerHTML]="m.content"></div>@if (!m.isStreaming) { <hx-answer-things [things]="things(m)" (look)="openThing($event)" /> } }
              @else { <div class="a muted"><span class="dots"><i></i><i></i><i></i></span></div> }
            }
          } @empty {
            <div class="empty">{{ "Ask me anything, or tell me what to do." | tr }}
              @if (before(); as b) { <button type="button" (click)="resume(b.session_id)"><hx-icon name="history" [size]="15" /><span>{{ "Go on with «{0}»" | tr: b.title }}</span></button> }
            </div>
          }
        </div>
        @if (chat.pendingQuestion(); as q) { <div class="ask"><hx-question-card [question]="q" [compact]="true" (answered)="answer(q.questionId, $event)" /></div> }
        <div class="in"><hx-write-bar [(text)]="mascot.draft" [page]="true" /></div>
      </section>
    }`,
  styles: [`
    .mc { position: fixed; right: 92px; bottom: 18px; z-index: 790; width: min(380px, calc(100vw - 32px)); height: min(520px, calc(100vh - 120px));
          display: flex; flex-direction: column; background: linear-gradient(var(--surface), var(--surface)), var(--bg);
          border: 1px solid var(--border); border-radius: var(--radius-xl); box-shadow: var(--shadow-3); overflow: hidden; }
    .mc.few { height: 340px; }   /* nothing said yet: the page he wants to talk about stays in sight */
    header { display: flex; align-items: center; gap: 4px; padding: 10px 10px 10px 16px; border-bottom: 1px solid var(--border); }
    header b { font-size: 14.5px; } .grow { flex: 1; }
    .ib { width: 32px; height: 32px; display: grid; place-items: center; border-radius: var(--radius-md); color: var(--text-3); }
    .ib:hover { background: var(--surface-2); color: var(--text); }
    .msgs { flex: 1; overflow: auto; padding: 12px 14px; display: flex; flex-direction: column; gap: 8px; }
    .u { align-self: flex-end; max-width: 85%; padding: 7px 11px; border-radius: 14px 14px 4px 14px; background: var(--accent-soft); color: var(--text);
         font-size: 14px; white-space: pre-wrap; overflow-wrap: anywhere; }
    .u img { max-width: 100%; max-height: 160px; border-radius: 10px; display: block; margin-bottom: 4px; } .u span { display: block; }
    .a { max-width: 95%; font-size: 14px; line-height: 1.5; color: var(--text); overflow-wrap: anywhere; }
    .a :is(p, ul, ol) { margin: 0 0 6px; } .a.muted { color: var(--text-3); }
    .empty { margin: auto; text-align: center; color: var(--text-3); font-size: 13.5px; max-width: 30ch; }
    .empty button { display: flex; align-items: center; gap: 7px; margin: 14px auto 0; min-height: 36px; padding: 6px 12px; max-width: 100%; border: 1px solid var(--border); border-radius: var(--radius-full); color: var(--text-2); font-size: 13px; }
    .empty button:hover { background: var(--surface-2); color: var(--text); } .empty button span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .ask { padding: 0 10px; }
    .in { padding: 8px; }
    .dots { display: inline-flex; gap: 3px; } .dots i { width: 5px; height: 5px; border-radius: 50%; background: currentColor; opacity: .4; animation: hx-dot 1s infinite; }
    .dots i:nth-child(2) { animation-delay: .15s; } .dots i:nth-child(3) { animation-delay: .3s; }
    @keyframes hx-dot { 50% { opacity: 1; } }
    @media (max-width: 860px) { .mc { left: 16px !important; right: 16px !important; width: auto; top: auto !important; bottom: calc(128px + env(safe-area-inset-bottom, 0px)) !important; height: min(62vh, 520px); } .mc.few { height: 340px; } }
    @media (prefers-reduced-motion: reduce) { .dots i { animation: none; } }
  `],
})
export class MascotChatComponent {
  readonly mascot = inject(MascotService);
  readonly chat = inject(ChatService);
  private plugins = inject(PluginsService);
  private chats = inject(ChatsService);
  private door = inject(ChatDoorService);
  private live = inject(LiveVoiceService);
  private session = inject(SessionService);
  private router = inject(Router);
  private scroller = viewChild<ElementRef<HTMLElement>>('scroller');
  private bar = viewChild(WriteBarComponent);
  private follow = new FollowScroll();

  readonly name = computed(() => assistantName() || tr('Assistant'));
  /** The latest part of the conversation: enough to pick up the thread, the rest is in «Open». */
  readonly shown = computed(() => this.chat.messages().filter(m => m.role !== 'system').slice(-14));

  /** Next to the assistant's figure, wherever the owner put it, on the side with room. */
  readonly spot = computed(() => {
    const p = this.mascot.place();
    if (!p) return '';
    const w = window.innerWidth, h = window.innerHeight, tall = Math.min(this.shown().length ? 520 : 340, h - 120), away = 34 + 22 * this.mascot.size();
    const top = Math.max(16, Math.min(h - tall - 18, p.y - tall * .7));
    return `top:${top}px;bottom:auto;` + (p.x > w / 2 ? `right:${w - p.x + away}px` : `right:auto;left:${p.x + away}px`);
  });

  constructor() {
    afterRenderEffect(() => this.follow.after(this.scroller()?.nativeElement, this.shown() && this.chat.messages().length));
    effect(() => {
      if (!this.mascot.chatOpen()) return;
      untracked(() => {
        void this.arrive();
        setTimeout(() => this.bar()?.focus());
      });
    });
    // He changes page with the chat open: the conversation follows him, with the page he sees now.
    effect(() => { this.door.page(); if (untracked(() => this.mascot.chatOpen() && !this.arriving)) this.door.follow(); });
    // Written in the box of a page: sent from here; while an answer is being written it waits in this box.
    effect(() => {
      const o = this.mascot.outbox();
      if (o) untracked(async () => {
        this.mascot.outbox.set(null);
        await this.arrive();
        if (this.chat.isStreaming()) this.mascot.draft.set(o.text);
        else void this.chat.sendMessage(o.text, this.session.sessionId() || '', 'auto', 'generic', o.context || undefined);
      });
    });
  }

  /** Opened by the button, or by what he wrote in a page's box: one arrival for both. */
  private arriving: Promise<void> | null = null;
  private arrive(): Promise<void> {
    return this.arriving ??= (async () => {
      if (!this.live.on) await this.door.begin();
      if (!this.chat.messages().length) void this.chats.refreshRecent();
    })().finally(() => { this.arriving = null; });
  }

  /** The conversation before this one: one tap and it is here again. */
  readonly before = computed(() => this.chats.recent().filter(c => c.session_id !== this.session.sessionId())
    .reduce<ChatSummary | null>((a, c) => !a || (c.last_at ?? '') > (a.last_at ?? '') ? c : a, null));
  resume(id: string) { void this.chats.open(id, true).then(() => this.door.follow()); }

  async again() { await this.door.fresh(); void this.chats.refreshRecent(); this.bar()?.focus(); }

  /** A choice or a confirmation is answered right here: what was asked in the box of a page never waits unseen. */
  answer(id: string, value: string) { this.chat.answerQuestion(id, value, this.session.sessionId() || ''); }

  things(m: ChatMessage): Shows[] { return thingsOf(m.thinkingSteps); }
  /** There is no room here to look at it: its page opens, or the chat with its side panel. */
  openThing(x: Shows) {
    const url = hrefOf(this.plugins, x.open, x.service);
    if (url) void this.router.navigateByUrl(url); else this.openFull();
  }

  openFull() { this.mascot.chatOpen.set(false); void this.router.navigateByUrl('/chat'); }

  @HostListener('document:keydown.escape')
  onEsc() { if (this.mascot.chatOpen()) this.mascot.chatOpen.set(false); }
}
