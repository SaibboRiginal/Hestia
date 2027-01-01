import {
  afterRenderEffect, ChangeDetectionStrategy, OnDestroy, Component, ElementRef, computed, effect, inject, signal, untracked, viewChild,
} from '@angular/core';
import { ChatService } from '../../services/chat.service';
import { SessionService } from '../../services/session.service';
import { SettingsService } from '../../services/settings.service';
import { FeedbackService } from '../../services/feedback.service';
import { SignalRService } from '../../services/signalr.service';
import { ChatChange, ChatMessage, ChatStep, Shows, ThinkingStep } from '../../models/chat.models';
import { AssistantTextComponent } from './assistant-text.component';
import { ChatsService } from '../../services/chats.service';
import { PluginsService } from '../plugins/plugins.service';
import { Router } from '@angular/router';
import { ButtonComponent, DialogService, FollowScroll, IconComponent, MenuComponent, MenuItem, SpinnerComponent, ToastService } from '../../ui';
import { ThinkingStepsComponent } from './thinking-steps.component';
import { ChatGaugeComponent } from './chat-context.component';
import { ChatSideComponent, SidePart } from './chat-side.component';
import { AnswerThingsComponent, thingsOf } from './things.component';
import { WriteBarComponent } from './write-bar.component';
import { QuestionCardComponent } from './question-card.component';
import { NoticePrefsService } from '../../services/notice-prefs.service';
import { PresenceService } from '../../services/presence.service';
import { VoiceService } from '../../services/voice.service';
import { REACTION_EMOJI } from './reaction-emoji';
import { textOnly } from '../../services/notifications.service';
import { IdentityService } from '../../services/identity.service';
import { locale, tr, TrPipe } from '../../core/i18n';
import { copyText, htmlText } from '../../core/clipboard';
import { whyNot } from '../../core/why';

function dayKey(d: Date | undefined): string {
  return d && !isNaN(+d) ? `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}` : '';
}

/** «Today», «Yesterday», «Wed 5 Nov» (with the year when it is not this one). */
export function dayLabel(d: Date, now = new Date()): string {
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(now) - start(d)) / 86400000);
  if (diff === 0) return tr('Today');
  if (diff === 1) return tr('Yesterday');
  return new Intl.DateTimeFormat(locale(), { weekday: 'short', day: 'numeric', month: 'short',
    ...(d.getFullYear() !== now.getFullYear() ? { year: 'numeric' } : {}) }).format(d);
}

/** Chat with Hestia (Oracle via SignalR): streaming, reasoning, questions, attachments, feedback. */
@Component({
  selector: 'app-chat-page',
  imports: [TrPipe, ButtonComponent, IconComponent, SpinnerComponent, MenuComponent, ThinkingStepsComponent, ChatGaugeComponent, ChatSideComponent, AnswerThingsComponent, WriteBarComponent,
            QuestionCardComponent, AssistantTextComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="col" (dragover)="bar()?.over($event)" (drop)="bar()?.drop($event)">
    <header class="top">
      <button hx-btn variant="ghost" size="sm" icon="history" (click)="chats.historyOpen.set(!chats.historyOpen())"
              [attr.aria-pressed]="chats.historyOpen()"  [title]="'All conversations' | tr">{{ "alt2::History" | tr }}</button>
      <span class="ttl">{{ chat.messages().length ? ('Conversation' | tr) : '' }}</span>
      <div class="hx-grow"></div>
      <hx-chat-gauge (press)="openSide('context')" />
      <button hx-btn variant="ghost" size="sm" icon="sidebar-right" iconOnly [attr.aria-pressed]="!!side()" [title]="'What it did, context and options' | tr"
              [attr.aria-label]="'What it did, context and options' | tr" (click)="side() ? side.set(null) : openSide('steps')"></button>
      <hx-menu [items]="menu" (select)="onMenu($event)">
        <button hx-btn variant="ghost" size="sm" icon="more" iconOnly trigger  [attr.aria-label]="'Other' | tr"></button>
      </hx-menu>
    </header>

    <div class="scroll" #scroller>
      <div class="thread">
        @if (!chat.messages().length) {
          <div class="welcome hx-fade-in">
            <div class="logo">◈</div>
            <h1>{{ greeting() }}</h1>
            <p>{{ "Ask something, plan in the agenda, have {assistant} developed." | tr }}</p>
            <div class="chips" data-perch="off">
              @for (s of suggestions; track s) { <button (click)="use(s)">{{ s }}</button> }
            </div>
          </div>
        }
        @for (m of chat.messages(); track m.id) {
          @if (marks()[m.id]; as k) {
            @if (k.day) { <div class="hx-divider" role="separator">{{ k.day }}</div> }
            @if (k.model) { <div class="hx-divider" role="separator"  [title]="'From here another model answers' | tr"><hx-icon name="brain" [size]="12" />{{ k.model }}</div> }
          }
          @if (m.role === 'user') {
            @if (m.audio) {
              <div class="msg user hx-fade-in"><div class="bubble voice">
                <div class="vrow">
                  <button class="vplay" (click)="playVoice(m)" [attr.aria-label]="voice.playing() === m.id ? ('alt::Stop' | tr) : ('Listen to the voice message' | tr)">
                    <hx-icon [name]="voice.playing() === m.id ? 'pause' : 'play'" [size]="15" /></button>
                  <hx-icon class="vwave" name="waveform" [size]="22" />
                  <span class="vdur">{{ duration(m.audio.seconds) }}</span>
                </div>
                @if (m.transcribing) { <div class="vtext muted">{{ "Transcribing…" | tr }}</div> }
                @else if (m.content) { <div class="vtext" [class.verr]="m.error">{{ m.content }}</div> }
                @if (m.reaction) { <span class="rx" [title]="('Reaction of ' | tr) + identity.assistant()">{{ m.reaction }}</span> }
              </div></div>
            } @else {
              @if (m.files?.length) { <div class="msg user hx-fade-in"><div class="sentf">@for (f of m.files; track $index) { @if (f.url) { <img [src]="f.url" [alt]="f.name"> } @else { <span><hx-icon name="file" [size]="15" />{{ f.name }}</span> } }</div></div> }
              @if (m.content) { <div class="msg user hx-fade-in"><div class="bubble">@if (m.icon) { <hx-icon class="bi" [name]="m.icon" [size]="14" /> }{{ m.content }}@if (m.reaction) { <span class="rx" [title]="('Reaction of ' | tr) + identity.assistant()">{{ m.reaction }}</span> }</div></div> }
            }
          } @else {
            <div class="msg asst hx-fade-in">
              @if (m.thinkingSteps?.length) {
                <chat-thinking [steps]="m.thinkingSteps!" [live]="!!m.isStreaming && !m.content" [display]="thinkingMode()" [panel]="true" (aside)="openSide('steps', m.id)" />
              }
              @if (m.isStreaming && !m.content && m.status) { <div class="status" role="status"><span class="sdot"></span>{{ m.status }}</div> }
              @if (m.origin; as o) { <div class="origin"><hx-icon name="zap" [size]="13" />{{ o.label || ('Started automatically' | tr) }}</div> }
              @if (m.error) { <div class="err"><hx-icon name="alert" tone="danger" [size]="15" /><span>{{ m.content }}</span></div> }
              @else { <hx-assistant-text [html]="m.content" [streaming]="!!m.isStreaming" [queued]="!!m.queuedId" (send)="use($event)" /> }
              @if (!m.isStreaming && things(m); as t) { @if (t.length) { <hx-answer-things [things]="t" (look)="openThing(m.id, $event)" /> } }
              @if (m.changes?.length && !m.isStreaming) {
                <div class="changes"  [attr.aria-label]="'I did it' | tr">
                  @if (didSomething(m)) { <div class="ch"><hx-icon name="check-circle" [size]="14" />{{ "I did it" | tr }}</div> }
                  @for (c of m.changes; track $index) {
                    <div class="cr" [class.done]="c.done">
                      <span class="ct">{{ c.title }}@if (c.detail) {<span class="cd"> · {{ c.detail }}</span>}</span>
                      @if (c.done) { <span class="cu">{{ "Cancelled" | tr }}</span> }
                      @else if (c.undo) { <button hx-btn variant="ghost" size="sm" icon="undo" [loading]="undoing() === m.id + $index" (click)="undo(m, $index, c)">{{ c.undo.label || ('Cancel' | tr) }}</button> }
                      @if (!c.done && c.undo && c.places?.length) {
                        <hx-menu [items]="placeItems(c)" (select)="place(m, $index, c, +$event)"><button hx-btn variant="ghost" size="sm" icon="folder" trigger [loading]="undoing() === m.id + 'p' + $index">{{ "Change place" | tr }}</button></hx-menu>
                      }
                    </div>
                    @if (!c.done && (c.more?.length || (!c.undo && c.places?.length))) {
                      <div class="cm">
                        @for (s of c.more; track s.label) {
                          @if (s.done) { <span class="cu">{{ s.label }} · {{ "Done" | tr }}</span> }
                          @else { <button hx-btn variant="secondary" size="sm" icon="bell" [loading]="undoing() === m.id + s.label" (click)="step(m, c, s)">{{ s.label }}</button> }
                        }
                        @if (!c.undo) { @for (s of c.places; track s.label; let k = $index) { <button hx-btn variant="secondary" size="sm" [disabled]="!!undoing()" (click)="place(m, m.changes!.indexOf(c), c, k)">{{ s.label }}</button> } }
                      </div>
                    }
                  }
                </div>
              }
              @if (m.queuedId) { <div class="inq"><hx-icon name="clock" [size]="14" /> {{ "Queued" | tr }}</div> }
              @if (m.notices?.length && notices.inline()) {
                <div class="hx-notices" [class.rich]="notices.prefs().style === 'rich'">
                  @for (n of m.notices; track n.id) {
                    <div class="hx-notice hx-fade-in" [attr.data-level]="n.level" [title]="n.kind">
                      <hx-icon [name]="n.icon" [size]="14" />
                      <span class="nt">{{ n.title }}</span>
                      @if (n.detail) { <span class="nd">{{ n.detail }}</span> }
                    </div>
                  }
                </div>
              }
              @if (m.reaction && !m.isStreaming) {
                <button class="rx mine" (click)="chat.reactTo(m.id, m.reaction!)"  [title]="'Remove the reaction' | tr">{{ m.reaction }}</button>
              }
              @if (!m.isStreaming && m.content && !m.queuedId) {
                <div class="foot">
                  <span class="rxw">
                    <button class="fb" [class.on]="picker() === m.id" (click)="picker.set(picker() === m.id ? null : m.id)"  [title]="'React' | tr" aria-haspopup="true"><hx-icon name="smile" [size]="15" /></button>
                    @if (picker() === m.id) {
                      <span class="rxp hx-fade-in" role="menu">
                        @for (e of reactions; track e) { <button role="menuitem" [class.on]="m.reaction === e" (click)="react(m, e)">{{ e }}</button> }
                      </span>
                    }
                  </span>
                  <button class="fb" [class.on]="rated()[m.id] === 'good'" (click)="feedback('good', m)"  [title]="'Useful' | tr"><hx-icon name="thumb-up" [size]="15" /></button>
                  <button class="fb" [class.on]="rated()[m.id] === 'bad'" (click)="feedback('bad', m)"  [title]="'Not useful' | tr"><hx-icon name="thumb-down" [size]="15" /></button>
                  <button class="fb" (click)="copy(m)"  [title]="'Copy' | tr"><hx-icon name="copy" [size]="15" /></button>
                  <button class="fb" [class.on]="voice.playing() === m.id" [class.busy]="voice.loading() === m.id" (click)="voice.toggle(m.id, m.content)"
                          [title]="voice.loading() === m.id ? ('Preparing the voice… (click to stop)' | tr) : voice.playing() === m.id ? ('alt::Stop' | tr) : ('Listen' | tr)"
                          [attr.aria-label]="voice.loading() === m.id ? ('Preparing the voice' | tr) : voice.playing() === m.id ? ('alt::Stop' | tr) : ('Listen' | tr)">
                    @if (voice.loading() === m.id) { <hx-spinner [size]="14" /> }
                    @else { <hx-icon [name]="voice.playing() === m.id ? 'stop' : 'volume'" [size]="15" /> }</button>
                  @if ($last) { <button class="fb" (click)="chat.retry(session.sessionId() || '', mode())" [disabled]="chat.isStreaming()"  [title]="'Regenerate' | tr"><hx-icon name="refresh" [size]="15" /></button> }
                </div>
              }
            </div>
          }
        }
      </div>
    </div>

    <div class="composer-wrap">
      @if (presence.chatQueued()) {
        <div class="offline hx-fade-in" role="status">
          <hx-icon class="oe" name="hourglass" tone="warning" [size]="16" />
          <span><b>{{ "Unavailable" | tr }}</b> {{ "· messages stay queued and will be answered as soon as possible." | tr }}</span>
        </div>
      }
      @if (chat.pendingQuestion(); as q) { <hx-question-card [question]="q" (answered)="answer(q.questionId, $event)" /> }
      <hx-write-bar [(text)]="text" [(mode)]="mode" [hint]="('Write to ' | tr) + identity.assistant() + '…'" [off]="signalR.connectionState() !== 'connected'" />
    </div>
    </div>
    @if (side(); as s) { <hx-chat-side [steps]="sideSteps()" [part]="s.part" [(look)]="look" (closed)="side.set(null); look.set(null)" /> }
  `,
  styles: [`
    :host { display: flex; flex: 1; min-height: 0; min-width: 0; }
    .col { position: relative; display: flex; flex-direction: column; flex: 1; min-width: 0; min-height: 0; }
    .sentf { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; max-width: 80%; } .sentf img { max-width: min(280px, 100%); max-height: 240px; border-radius: var(--radius-lg); display: block; }
    .sentf span { display: inline-flex; align-items: center; gap: 8px; padding: 9px 13px; border-radius: var(--radius-lg); background: var(--surface-2); font-size: 13.5px; overflow-wrap: anywhere; } .sentf hx-icon { color: var(--accent); }
    .top { display: flex; align-items: center; gap: 8px; padding: 10px 16px 8px 56px; min-height: 52px; }
    .ttl { font-size: 14px; color: var(--text-2); }
    .scroll { flex: 1; overflow-y: auto; }
    .thread { max-width: var(--chat-width); margin: 0 auto; padding: 8px 20px 24px; display: flex; flex-direction: column; gap: 22px; }
    .welcome { text-align: center; padding: 12vh 0 0; display: flex; flex-direction: column; align-items: center; gap: 10px; }
    .welcome .logo { font-size: 34px; color: var(--accent); }
    .welcome h1 { font-family: var(--font-serif); font-weight: 400; font-size: 32px; }
    .welcome p { color: var(--text-3); }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 14px; max-width: 600px; }
    .chips button { border: 1px solid var(--border-strong); border-radius: var(--radius-full); padding: 7px 14px; font-size: 13.5px; color: var(--text-2); background: var(--surface); }
    .chips button:hover { background: var(--surface-2); color: var(--text); }
    .msg.user { display: flex; justify-content: flex-end; }
    .bubble .bi { vertical-align: -2px; margin-right: 6px; opacity: .8; }
    .err { display: flex; gap: 8px; align-items: flex-start; color: var(--text-2); }
    .err hx-icon { margin-top: 2px; }
    .bubble { background: var(--user-bubble); color: var(--user-bubble-text); padding: 10px 15px; border-radius: var(--radius-xl);
              max-width: 80%; white-space: pre-wrap; word-wrap: break-word; font-size: 15px; }
    .msg.asst { position: relative; }
    .foot { display: flex; gap: 2px; margin-top: 8px; opacity: 0; transition: opacity var(--dur); }
    .bubble { position: relative; }
    .rx { position: absolute; bottom: -12px; left: -6px; font-size: 14px; line-height: 1; padding: 3px 5px; border-radius: var(--radius-full);
          background: var(--surface); border: 1px solid var(--border); box-shadow: var(--shadow-sm); white-space: nowrap; }
    .rx.mine { position: static; display: inline-block; margin-top: 6px; cursor: pointer; }
    .rxw { position: relative; display: inline-flex; }
    .rxp { position: absolute; bottom: 100%; left: 0; margin-bottom: 4px; display: flex; gap: 2px; padding: 4px; z-index: 5;
           background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-full); box-shadow: var(--shadow-md); }
    .rxp button { font-size: 18px; line-height: 1; padding: 5px; border-radius: var(--radius-full); }
    .rxp button:hover, .rxp button.on { background: var(--surface-2); }
    .msg.asst:hover .foot, .msg.asst:last-child .foot, .foot:focus-within { opacity: 1; }
    @media (hover: none) { .foot { opacity: 1; } }
    .fb { width: 28px; height: 28px; border-radius: var(--radius-sm); display: grid; place-items: center; color: var(--text-3); }
    .fb:hover:not(:disabled) { background: var(--surface-2); color: var(--text); }
    .fb.on { color: var(--accent); }
    .composer-wrap { padding: 0 20px 10px; max-width: calc(var(--chat-width) + 40px); width: 100%; margin: 0 auto; }
    .offline { display: flex; align-items: center; gap: 8px; background: var(--warning-soft); color: var(--text);
               border-radius: var(--radius-lg); padding: 9px 14px; margin-bottom: 10px; font-size: 13.5px; }
    .offline .oe { font-size: 16px; }
    .origin { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: var(--text-3); margin-bottom: 6px;
              border: 1px solid var(--border); border-radius: var(--radius-full); padding: 2px 9px; }
    .origin hx-icon { color: var(--accent); }
    .changes { margin-top: 10px; border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 8px 10px; background: var(--surface); }
    .ch { display: flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 600; color: var(--text-3); margin-bottom: 4px; }
    .ch hx-icon { color: var(--success); }
    .cr { display: flex; align-items: center; gap: 8px; min-height: 32px; font-size: 13.5px; }
    .cr .ct { flex: 1; min-width: 0; overflow-wrap: anywhere; } .cd { color: var(--text-3); }
    .cr.done .ct { color: var(--text-3); text-decoration: line-through; }
    .cm { display: flex; flex-wrap: wrap; gap: 6px; padding: 2px 0 6px; }
    .cu { font-size: 12px; color: var(--text-3); }
    .inq { display: inline-flex; align-items: center; gap: 5px; margin-top: 6px; font-size: 12px; color: var(--warning); }
    .bubble.voice { min-width: 200px; }
    .vrow { display: flex; align-items: center; gap: 8px; }
    .vplay { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; background: var(--surface); color: var(--accent); flex: none; }
    .vwave { opacity: .7; }
    .vdur { font-size: 12.5px; font-variant-numeric: tabular-nums; opacity: .8; margin-left: auto; }
    .vtext { margin-top: 6px; font-size: 14px; font-style: italic; opacity: .9; }
    .vtext.verr { font-style: normal; color: var(--danger); }
    .fb.busy { color: var(--accent); }
    .status { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--text-3); margin: 2px 0 6px; }
    .status .sdot { width: 7px; height: 7px; border-radius: 50%; background: var(--accent); animation: hx-pulse 1.4s ease-in-out infinite; }
    @media (max-width: 720px) { .top { gap: 4px; padding-right: 8px; } .ttl { display: none; } .thread { padding: 4px 12px 18px; } .composer-wrap { padding: 0 10px 8px; } .welcome h1 { font-size: 25px; } }
  `],
})
export class ChatPageComponent implements OnDestroy {
  chat = inject(ChatService);
  chats = inject(ChatsService);
  private plugins = inject(PluginsService);
  undoing = signal('');
  signalR = inject(SignalRService);
  session = inject(SessionService);
  private settings = inject(SettingsService);
  notices = inject(NoticePrefsService);
  presence = inject(PresenceService);
  private fb = inject(FeedbackService);
  private toast = inject(ToastService);
  private dialogs = inject(DialogService);
  private scroller = viewChild<ElementRef<HTMLElement>>('scroller');
  readonly bar = viewChild(WriteBarComponent);
  voice = inject(VoiceService);

  private router = inject(Router);
  readonly text = signal('');
  readonly mode = signal('auto');   // this conversation's way of working (Themis), sent with every message

  /** The side panel: which part is open and of which answer (none = the last one). */
  readonly side = signal<{ part: SidePart; id?: string } | null>(null);
  readonly look = signal<Shows | null>(null);
  readonly sideSteps = computed(() => {
    const all = this.chat.messages(), id = this.side()?.id;
    return (id ? all.find(m => m.id === id) : [...all].reverse().find(m => m.role === 'assistant'))?.thinkingSteps ?? [];
  });
  openSide(part: SidePart, id?: string) { this.look.set(null); this.side.set({ part, id }); }
  openThing(id: string, x: Shows) { this.side.set({ part: 'things', id }); this.look.set(x); }
  private found = new WeakMap<ThinkingStep[], Shows[]>();
  things(m: ChatMessage): Shows[] {
    if (!m.thinkingSteps?.length) return [];
    let t = this.found.get(m.thinkingSteps);
    if (!t) this.found.set(m.thinkingSteps, t = thingsOf(m.thinkingSteps));
    return t;
  }
  rated = signal<Record<string, 'good' | 'bad'>>({});
  /** Emoji reactions on Hestia's messages, like any chat (docs/work/2026-11-06-living-hestia F4). */
  readonly reactions = REACTION_EMOJI;
  /** The assistant's chosen name (personal setting): the chat talks about her or him by name. */
  readonly identity = inject(IdentityService);
  picker = signal<string | null>(null);

  react(m: ChatMessage, emoji: string): void {
    this.picker.set(null);
    void this.chat.reactTo(m.id, emoji);
  }
  private follow = new FollowScroll();

  readonly suggestions = [tr('What do I have in the agenda this week?'), tr('Summarise the last important emails'), tr('What have you planned for tonight?'), tr('Are there new interesting houses?')];
  readonly menu: MenuItem[] = [
    { id: 'new', label: tr('New conversation'), icon: 'plus' },
    { id: 'clear', label: tr('Clear screen'), icon: 'trash' },
  ];

  /** Dividers of the conversation: the day when it changes (always before the first message of another day than
   *  today) and the model when another one starts answering. */
  marks = computed(() => {
    const out: Record<string, { day?: string; model?: string }> = {};
    let day = '', model = '';
    for (const m of this.chat.messages()) {
      const d = dayKey(m.timestamp);
      if (d && d !== day) {
        if (day || d !== dayKey(new Date())) out[m.id] = { day: dayLabel(m.timestamp) };
        day = d;
      }
      if (m.role === 'assistant' && m.model) {
        if (model && m.model !== model) out[m.id] = { ...out[m.id], model: m.model };
        model = m.model;
      }
    }
    return out;
  });

  thinkingMode = computed(() => this.settings.settings().thinkingDisplay || 'simple');
  greeting = computed(() => {
    const h = new Date().getHours();
    const hello = h < 6 ? tr('Good night') : h < 13 ? tr('Good morning') : h < 18 ? tr('Good afternoon') : tr('Good evening');
    const owner = this.identity.ownerCall() || this.identity.ownerName();   // how he asked to be called
    return owner ? `${hello}, ${owner}` : hello;
  });

  constructor() {
    afterRenderEffect(() => this.follow.after(this.scroller()?.nativeElement, this.chat.messages().length));
    // After a reload: queued messages keep their hourglass and an open question comes back (oracle-offline v3).
    void this.chat.restorePending();
    void this.identity.load();
    // «Listen» that gives no sound says why, with the way to the voice page.
    let seen = this.voice.failed()?.n ?? 0;
    effect(() => {
      const f = this.voice.failed();
      if (!f || f.n === seen) return;
      seen = f.n;
      untracked(() => this.toast.show(f.text, 'danger', { label: tr('Open Voice'), run: () => void this.router.navigateByUrl('/p/echo/voice') }, 9000));
    });
  }

  ngOnDestroy() {
    // the conversation by voice goes on over the other pages (layout/voice-stage)
    this.voice.stop();
  }

  use(s: string) { this.text.set(s); queueMicrotask(() => this.bar()?.send()); }

  /** «Undo» under «Done»: the inverse tool, through the commands door (Hestia-MCP). */
  async undo(m: ChatMessage, i: number, c: ChatChange) {
    if (!c.undo) return;
    this.undoing.set(m.id + i);
    const r = await this.plugins.call<{ ok?: boolean; error?: string }>('mcp', 'POST', '/api/mcp/ui/tools/call',
      { body: { command: c.undo.tool, args: c.undo.args ?? {} } });
    this.undoing.set('');
    if (!r.ok || r.data?.ok === false) { this.toast.error(r.data?.error || tr('Not undone')); return; }
    this.chat.patch(m.id, { changes: (m.changes ?? []).map((x, k) => k === i ? { ...x, done: true } : x) });
    this.toast.success(tr('Undone'));
  }

  didSomething(m: ChatMessage): boolean { return (m.changes ?? []).some(c => c.undo || !c.places?.length); }
  placeItems(c: ChatChange) { return (c.places ?? []).map((p, i) => ({ id: String(i), label: p.label })); }

  private async tool(key: string, s: ChatStep): Promise<{ ok: boolean; result?: any }> {
    this.undoing.set(key);
    const r = await this.plugins.call<{ ok?: boolean; error?: string; result?: any }>('mcp', 'POST', '/api/mcp/ui/tools/call',
      { body: { command: s.tool, args: s.args ?? {} } });
    this.undoing.set('');
    if (!r.ok || r.data?.ok === false) { this.toast.error(r.data?.error || tr('Command failed')); return { ok: false }; }
    return { ok: true, result: r.data?.result };
  }

  /** A next step offered with what was done («Remind me on …»). */
  async step(m: ChatMessage, c: ChatChange, s: ChatStep) {
    if (!(await this.tool(m.id + s.label, s)).ok) return;
    this.chat.patch(m.id, { changes: (m.changes ?? []).map(x => x === c ? { ...x, more: x.more?.map(y => y === s ? { ...y, done: true } : y) } : x) });
  }

  /** «Change place»: the file goes to another area, the line under the answer becomes the new one. */
  async place(m: ChatMessage, i: number, c: ChatChange, k: number) {
    const p = c.places?.[k];
    if (!p) return;
    const r = await this.tool(m.id + 'p' + i, p);
    if (!r.ok) return;
    if (r.result?.change) this.chat.patch(m.id, { changes: (m.changes ?? []).map((x, n) => n === i ? r.result.change : x) });
    this.toast.show(r.result?.message || tr('Done'), 'success');
  }

  duration(seconds: number): string {
    const v = Math.max(0, Math.round(seconds || 0));
    return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, '0')}`;
  }

  playVoice(m: ChatMessage) {
    if (!m.audio) return;
    if (this.voice.playing() === m.id) { this.voice.stop(); return; }
    void fetch(m.audio.url).then(r => r.blob()).then(b => this.voice.play(m.id, b));
  }

  answer(id: string, v: string) { this.chat.answerQuestion(id, v, this.session.sessionId() || '', this.mode()); }

  async feedback(label: 'good' | 'bad', m: ChatMessage) {
    const msgs = this.chat.messages();
    const idx = msgs.findIndex(x => x.id === m.id);
    const prompt = msgs.slice(0, Math.max(0, idx)).reverse().find(x => x.role === 'user')?.content || '';
    if (await this.fb.submit(label, '', { interactionId: m.traceId || m.id, prompt, response: textOnly(m.content) })) {
      this.rated.update(r => ({ ...r, [m.id]: label }));
      this.toast.success(tr('Thanks for the feedback'));
    } else {
      this.toast.error(tr('Not saved'));
    }
  }

  async copy(m: ChatMessage) {
    if (await copyText(htmlText(m.content))) this.toast.success(tr('Copied'));
    else this.toast.error(tr('Copy failed: select it by hand'));
  }

  async onMenu(id: string) {
    if (id === 'clear') this.chat.clearMessages();
    if (id === 'new' && await this.dialogs.confirm(tr('New conversation?'), tr('{assistant} forgets the context of this chat (the memories stay).'))) {
      try { await this.session.clear(); } catch (e) { this.toast.error(whyNot(e)); return; }
      this.chat.clearMessages();
    }
  }
}
