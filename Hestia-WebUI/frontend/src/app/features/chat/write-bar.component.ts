import { HttpClient } from '@angular/common/http';
import {
  ChangeDetectionStrategy, Component, ElementRef, OnDestroy, computed, effect, inject, input, model, output, signal, untracked, viewChild,
} from '@angular/core';
import { ChatService } from '../../services/chat.service';
import { Dictated, Dictation } from '../../services/dictation';
import { LiveVoiceService } from '../../services/live-voice.service';
import { ChatDoorService } from '../../services/chat-door.service';
import { SessionService } from '../../services/session.service';
import { MicRecorder, VoiceService } from '../../services/voice.service';
import { ButtonComponent, IconComponent, PopoverComponent } from '../../ui';
import { tr, TrPipe } from '../../core/i18n';
import { Waiting, filesOf, hasFiles, prepare } from './attach';
import { ChatBrainComponent } from './chat-brain.component';
import { ChatCommandsComponent } from './chat-commands.component';
import { PageChipComponent } from './page-chip.component';
import { VoiceWaveComponent } from './voice-wave.component';

/**
 * The one writing bar of the site (docs/work/2027-01-01-usable-chat): the chat, the home, the day, the small chat next
 * to the assistant and the chat inside a page. Text, «/» commands, files and photos seen before they go, the model and
 * its level, dictation inside the bar, voice messages, «Talk». It writes in the conversation of the nearest ChatService;
 * `session` + `context` = the conversation of a page.
 */
@Component({
  selector: 'hx-write-bar',
  imports: [TrPipe, ButtonComponent, IconComponent, PopoverComponent, ChatBrainComponent, ChatCommandsComponent, PageChipComponent, VoiceWaveComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(dragover)': 'over($event)', '(drop)': 'drop($event)' },
  template: `
    <div class="bar hx-glass" [class.drop]="dropping()" [class.off]="off()">
      <!-- Written while the answer runs: it goes when the answer ends, or «Add now» gives it to the answer being written. -->
      @if (chat.waiting().length) {
        <ul class="waiting" [attr.aria-label]="'Waiting to be sent' | tr">
          @for (w of chat.waiting(); track w.id) {
            <li>
              <hx-icon name="clock" [size]="14" /><span class="wt" [title]="w.text">{{ w.text }}</span>
              @if (chat.isStreaming()) {
                <button hx-btn variant="ghost" size="sm" [loading]="!!w.sent" [disabled]="!!w.sent" (click)="chat.steer(w.id)"
                        [title]="'Your assistant reads it at the next step of the answer it is writing' | tr">{{ "Add now" | tr }}</button>
              } @else { <button hx-btn variant="ghost" size="sm" icon="send" iconOnly [attr.aria-label]="'Send' | tr" (click)="sendWaiting(w.id)"></button> }
              <button hx-btn variant="ghost" size="sm" icon="edit" iconOnly [attr.aria-label]="'Edit' | tr" (click)="editWaiting(w.id)"></button>
              <button hx-btn variant="ghost" size="sm" icon="x" iconOnly [attr.aria-label]="'alt::Remove' | tr" (click)="chat.unqueue(w.id)"></button>
            </li>
          }
        </ul>
        @if (chat.isStreaming()) { <div class="hint">{{ "It goes as soon as the answer ends." | tr }}</div> }
      }
      @if (page() && door.attached(); as p) { <hx-page-chip class="pg" /> }
      @if (files().length) {
        <ul class="files" [attr.aria-label]="'Attached' | tr">
          @for (f of files(); track f.id) {
            <li [class.pic]="f.url">
              @if (f.url) { <img [src]="f.url" [alt]="f.name"> } @else { <hx-icon name="file" [size]="18" /><span><b>{{ f.name }}</b><small>{{ f.size }}</small></span> }
              <button type="button" (click)="drop1(f.id)" [attr.aria-label]="('alt::Remove' | tr) + ': ' + f.name" [title]="'alt::Remove' | tr"><hx-icon name="x" [size]="13" /></button>
            </li>
          }
        </ul>
      }
      @if (slash() !== null) { <hx-chat-commands #cmds [query]="slash() ?? ''" (done)="commandDone($event)" (closed)="slashClosed.set(true)" /> }

      @if (dict.busy) {
        <div class="live" role="status" aria-live="off" #live>
          @if (firm() || loose()) { {{ firm() }} <span>{{ loose() }}</span> } @else { <span>{{ (dict.state() === 'starting' ? ('Turning the microphone on…' | tr) : ('Speak: the words appear here.' | tr)) }}</span> }
        </div>
        <div class="tools rec">
          <button type="button" class="ib line" (click)="dict.cancel()" [title]="'Cancel' | tr" [attr.aria-label]="'Cancel the dictation' | tr"><hx-icon name="x" [size]="18" /></button>
          <hx-voice-wave [level]="dict.level" [quiet]="dict.state() !== 'on'" />
          <span class="time">{{ dict.state() === 'tidy' ? ('Putting it in order…' | tr) : clock(dict.seconds()) }}</span>
          <button type="button" class="ib line" [disabled]="dict.state() !== 'on'" (click)="endDictation(false)" [title]="'Keep the text' | tr" [attr.aria-label]="'Keep the text' | tr"><hx-icon name="check" [size]="18" /></button>
          <button type="button" class="ib go" [disabled]="dict.state() !== 'on'" (click)="endDictation(true)" [title]="'Send' | tr" [attr.aria-label]="'Send' | tr"><hx-icon name="send" [size]="18" /></button>
        </div>
      } @else if (recording()) {
        <div class="live"><span [class.bad]="letGo()">{{ (letGo() ? ('Release to cancel' | tr) : ('Release to send · slide left to cancel' | tr)) }}</span></div>
        <div class="tools rec">
          <span class="ib red"><hx-icon name="mic" [size]="18" /></span>
          <hx-voice-wave [level]="note.level" /><span class="time">{{ clock(noteSeconds()) }}</span>
        </div>
      } @else {
        <textarea #ta rows="1" [value]="text()" (input)="typed($any($event.target).value)" (keydown)="onKey($event)" (paste)="paste($event)"
                  [placeholder]="off() ? ('Connecting…' | tr) : hint() || ('Write to {assistant}…' | tr)" [attr.aria-label]="'Message' | tr" enterkeyhint="send"></textarea>
        @if (told()) { <div class="tidied" role="status"><hx-icon name="alert" [size]="14" />{{ told() }}</div> }
        @if (tidied(); as t) {
          <div class="tidied"><hx-icon name="sparkle" [size]="14" />{{ (mineBack() ? ('Your words' | tr) : ('Put in order' | tr)) }} ·
            <button type="button" (click)="swap(t)">{{ (mineBack() ? ('Put it in order again' | tr) : ('Give me my words back' | tr)) }}</button></div>
        }
      }
      <!-- Always drawn: the microphone held for a voice message must not disappear under the finger. -->
      <div class="tools" [class.under]="dict.busy || recording()">
        <button type="button" class="ib" #plus (mousedown)="$event.stopPropagation()" (click)="attach(plus)" aria-haspopup="menu" [attr.aria-expanded]="!!menu()" [title]="'Attach' | tr" [attr.aria-label]="'Attach' | tr"><hx-icon name="plus" [size]="20" /></button>
        <hx-chat-brain [(mode)]="mode" [session]="session()" />
        <span class="grow"></span>
        @if (chat.isStreaming()) {
          @if (text().trim()) { <button type="button" class="ib" (click)="send()" [title]="'Send when the answer ends' | tr" [attr.aria-label]="'Send when the answer ends' | tr"><hx-icon name="send" [size]="18" /></button> }
          <button type="button" class="ib line" (click)="stop()" [title]="'Stop' | tr" [attr.aria-label]="'Stop' | tr"><hx-icon name="stop" [size]="18" /></button>
        } @else {
          <button type="button" class="ib mic" [attr.aria-label]="micLabel" [title]="micLabel" (pointerdown)="micDown($event)" (pointermove)="micMove($event)" (pointerup)="micUp()"
                  (pointercancel)="micCancel()" (contextmenu)="$event.preventDefault()" (click)="$event.detail === 0 && dictate()"><hx-icon name="mic" [size]="19" /></button>
          @if (text().trim() || files().length) {
            <button type="button" class="ib go" (click)="send()" [title]="'Send' | tr" [attr.aria-label]="'Send' | tr"><hx-icon name="send" [size]="18" /></button>
          } @else if (!session()) {
            <button type="button" class="ib" [class.hot]="live.on" (click)="talk()" [attr.aria-pressed]="live.on" [title]="'Talk with {assistant} by voice' | tr" [attr.aria-label]="'Talk with {assistant} by voice' | tr"><hx-icon name="waveform" [size]="20" /></button>
          }
        }
      </div>
      <input #photo type="file" accept="image/*" multiple hidden (change)="picked($event)">
      <input #any type="file" multiple hidden (change)="picked($event)">
      <input #camera type="file" accept="image/*" capture="environment" hidden (change)="picked($event)">
      @if (dropping()) { <div class="here"><hx-icon name="download" [size]="18" />{{ "Drop it here" | tr }}</div> }
    </div>
    <hx-popover [open]="!!menu()" [anchor]="menu()" [width]="touch ? 320 : 250" (closed)="menu.set(null)">
      <div class="menu" [class.tiles]="touch" role="menu" [attr.aria-label]="'Attach' | tr">
        @if (page() && door.canAttach()) { <button type="button" role="menuitem" (click)="menu.set(null); door.attach()"><hx-icon name="pin" [size]="touch ? 24 : 18" /><span>{{ "This page" | tr }}</span></button> }
        @if (touch) { <button type="button" role="menuitem" (click)="choose(camera)"><hx-icon name="camera" [size]="touch ? 24 : 18" /><span>{{ "Camera" | tr }}</span></button> }
        <button type="button" role="menuitem" (click)="choose(photo)"><hx-icon name="image" [size]="touch ? 24 : 18" /><span>{{ "Photos" | tr }}</span></button>
        <button type="button" role="menuitem" (click)="choose(any)"><hx-icon name="file" [size]="touch ? 24 : 18" /><span>{{ "File" | tr }}@if (!touch) { <small>{{ "PDF, documents, audio" | tr }}</small> }</span></button>
      </div>
      @if (!touch) { <p class="tip">{{ "You can also drag them here or paste them." | tr }}</p> }
    </hx-popover>`,
  styles: [`
    :host { display: block; }
    .bar { position: relative; background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--border-strong); border-radius: 24px; box-shadow: var(--shadow-2);
           padding: 13px 9px 8px 17px; transition: border-color var(--dur-fast); }
    .bar:focus-within, .bar.drop { border-color: var(--accent); } .bar.off { opacity: .7; }
    textarea { display: block; width: 100%; border: 0; outline: 0; padding: 0 8px 0 0; resize: none; background: transparent; font: inherit; font-size: 16px; line-height: 1.5;
               min-height: 24px; max-height: 240px; field-sizing: content; color: var(--text); }
    textarea::placeholder { color: var(--text-3); opacity: 1; }
    .tools { display: flex; align-items: center; gap: 5px; margin: 8px 0 0 -9px; }
    .tools.under { position: absolute; inset: auto 9px 8px; opacity: 0; pointer-events: none; }
    .rec { gap: 9px; } .grow { flex: 1; }
    .ib { width: 38px; height: 38px; border-radius: 50%; display: grid; place-items: center; color: var(--text-2); flex: none; transition: background var(--dur-fast); }
    .ib:hover:not(:disabled) { background: var(--surface-2); color: var(--text); } .ib:disabled { opacity: .45; }
    .ib.line { border: 1px solid var(--border-strong); } .ib.go, .ib.go:hover:not(:disabled) { background: var(--accent); color: var(--accent-contrast); }
    @media (pointer: coarse) { .ib { width: var(--tap); height: var(--tap); } }
    .ib.hot { color: var(--accent); } .ib.red { background: var(--danger); color: #fff; }
    .mic { touch-action: none; user-select: none; -webkit-user-select: none; }
    .live { min-height: 48px; max-height: 168px; overflow-y: auto; padding-right: 8px; font-size: 16px; line-height: 1.5; color: var(--text); overflow-wrap: anywhere; }
    .live span { color: var(--text-3); } .live .bad { color: var(--danger); }
    .time { font-size: 13.5px; font-variant-numeric: tabular-nums; color: var(--text-2); white-space: nowrap; }
    .tidied { display: flex; align-items: center; flex-wrap: wrap; gap: 5px; margin-top: 7px; font-size: 13px; color: var(--text-3); } .tidied hx-icon { color: var(--accent); }
    .tidied button { color: var(--text-2); text-decoration: underline; text-underline-offset: 2px; min-height: 28px; }
    .pg { margin: 0 0 10px -6px; }
    .files { list-style: none; margin: 0 0 10px; padding: 0; display: flex; gap: 8px; overflow-x: auto; }
    .files li { position: relative; flex: none; display: flex; align-items: center; gap: 9px; height: 60px; padding: 0 34px 0 11px; border-radius: var(--radius-lg); background: var(--surface-2); font-size: 13px; max-width: 220px; }
    .files li.pic { padding: 0; } .files img { height: 60px; min-width: 60px; max-width: 110px; object-fit: cover; border-radius: inherit; display: block; }
    .files span { min-width: 0; } .files b { display: block; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .files small { color: var(--text-3); }
    .files hx-icon { color: var(--accent); } .files button hx-icon { color: inherit; }
    .files button { min-height: 0; position: absolute; top: 4px; right: 4px; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; background: color-mix(in srgb, var(--bg) 78%, transparent); color: var(--text); }
    .files button::after { content: ''; position: absolute; inset: -8px; }
    .waiting { list-style: none; margin: 0 0 6px; padding: 0; display: flex; flex-direction: column; gap: 4px; }
    .waiting li { display: flex; align-items: center; gap: 6px; padding: 4px 6px 4px 10px; border-radius: var(--radius-sm); background: var(--surface-2); color: var(--text-2); font-size: 13px; }
    .wt { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); }
    .hint { font-size: 12px; color: var(--text-3); margin: 0 0 6px 4px; }
    .here { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; gap: 9px; border-radius: inherit; background: color-mix(in srgb, var(--accent) 16%, var(--surface-float, var(--surface))); color: var(--text); font-weight: 600; pointer-events: none; }
    .menu { display: flex; flex-direction: column; gap: 2px; padding: 6px; }
    .menu button { display: flex; align-items: center; gap: 11px; min-height: 44px; padding: 8px 11px; border-radius: var(--radius-md); text-align: left; font-size: 14.5px; }
    .menu button:hover { background: var(--surface-2); } .menu hx-icon { color: var(--accent); } .menu small { display: block; font-size: 12px; color: var(--text-3); }
    .menu.tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; padding: 10px; }
    .menu.tiles button { flex-direction: column; justify-content: center; gap: 8px; min-height: 88px; background: var(--surface-2); text-align: center; }
    .tip { margin: 0; padding: 2px 17px 11px; font-size: 12px; color: var(--text-3); }
    @media (max-width: 720px) { .bar { padding: 12px 7px 7px 14px; } .tools { margin-left: -8px; gap: 2px; } .rec { gap: 7px; } }
  `],
})
export class WriteBarComponent implements OnDestroy {
  readonly hint = input('');
  /** The conversation of a page and what the assistant is told about it; empty = the conversation of the chat. */
  readonly session = input('');
  readonly context = input('');
  /** What he is looking at goes along, attached, until he takes it off (the chat opened by the assistant's button). */
  readonly page = input(false);
  /** No connection: what is written waits. */
  readonly off = input(false);
  readonly text = model('');
  readonly mode = model('auto');
  /** Something left the bar (the home opens the small chat). */
  readonly sent = output<void>();

  readonly chat = inject(ChatService);
  readonly live = inject(LiveVoiceService);
  readonly door = inject(ChatDoorService);
  private mine = inject(SessionService);
  private about(): string | undefined { return this.context() || (this.page() ? this.door.packet() : '') || undefined; }
  private voice = inject(VoiceService);
  private ta = viewChild<ElementRef<HTMLTextAreaElement>>('ta');
  private cmds = viewChild<ChatCommandsComponent>('cmds');
  private livebox = viewChild<ElementRef<HTMLElement>>('live');

  readonly files = signal<Waiting[]>([]);
  readonly menu = signal<DOMRect | null>(null);
  readonly dropping = signal(false);
  /** Fingers: the camera is offered and the choices are big. */
  readonly touch = matchMedia('(pointer: coarse)').matches;

  // ── «/» ─────────────────────────────────────────────────────────────────
  /** Esc closed the list for the text in the bar (it opens again when a new «/» is typed). */
  readonly slashClosed = signal(false);
  readonly slash = computed(() => {
    const t = this.text();
    return t.startsWith('/') && !t.includes('\n') && !this.slashClosed() ? t.slice(1) : null;
  });

  // ── dictation ───────────────────────────────────────────────────────────
  readonly dict = new Dictation(this.voice, inject(HttpClient));
  private heard = computed(() => this.dict.partial().split(/\s+/).filter(Boolean));
  /** The last words may still change while he speaks. */
  readonly firm = computed(() => { const w = this.heard(); return (this.dict.state() === 'tidy' ? w : w.slice(0, -2)).join(' '); });
  readonly loose = computed(() => this.dict.state() === 'tidy' ? '' : this.heard().slice(-2).join(' '));
  /** The last dictation the assistant put in order, and where it is in the text. */
  readonly told = signal('');
  readonly tidied = signal<(Dictated & { before: string; after: string }) | null>(null);
  readonly mineBack = signal(false);
  private at: number | null = null;

  // ── voice message (the microphone held) ─────────────────────────────────
  readonly micLabel = tr('Microphone: tap to dictate, hold for a voice message');
  readonly note = new MicRecorder();
  readonly recording = signal(false);
  readonly letGo = signal(false);
  readonly noteSeconds = signal(0);
  private noteTimer: number | undefined;
  private holdTimer: number | undefined;
  private held = false;
  /** Released before the microphone had started: null = still held. */
  private released: boolean | null = null;
  private fromX = 0;

  constructor() {
    effect(() => { this.text(); queueMicrotask(() => this.grow()); });
    effect(() => { this.dict.partial(); const el = this.livebox()?.nativeElement; if (el) queueMicrotask(() => { el.scrollTop = el.scrollHeight; }); });
    effect(() => { this.session(); untracked(() => this.tidied.set(null)); });
  }

  ngOnDestroy(): void {
    this.dict.cancel();
    if (this.recording()) void this.endNote(true);
    for (const f of this.files()) if (f.url) URL.revokeObjectURL(f.url);
  }

  focus(): void { this.ta()?.nativeElement.focus(); }
  clock(s: number): string { const v = Math.max(0, Math.floor(s)); return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, '0')}`; }
  private where(): string { return this.session() || this.mine.sessionId() || ''; }

  typed(v: string): void {
    this.text.set(v);
    if (!v.startsWith('/')) this.slashClosed.set(false);
    const t = this.tidied();
    if (t && !v.includes(this.mineBack() ? t.said : t.text)) this.tidied.set(null);     // edited: there is nothing to swap any more
  }

  /** Browsers without field-sizing. */
  private grow(): void {
    const el = this.ta()?.nativeElement;
    if (!el || CSS.supports('field-sizing', 'content')) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 240) + 'px';
  }

  onKey(e: KeyboardEvent): void {
    const list = this.cmds();
    if (list && this.slash() !== null && list.key(e)) { e.preventDefault(); return; }
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); this.send(); }
  }

  commandDone(r: { title: string; html: string }): void {
    this.chat.addSystemReply('/' + r.title, r.html);
    this.clear();
    this.sent.emit();
    queueMicrotask(() => this.focus());
  }

  private clear(): void { this.text.set(''); this.slashClosed.set(false); this.tidied.set(null); }

  send(): void {
    const t = this.text().trim(), files = this.files();
    if (this.chat.isStreaming()) {
      if (files.length) { this.tell(tr('The files go when this answer ends: press Send again then.')); return; }
      if (t) { this.chat.queue(t, this.about()); this.clear(); }
      return;
    }
    if (!t && !files.length) return;
    if (files.length) {
      this.files.set([]);                               // the pictures stay alive: the message shows them
      void this.chat.sendDocuments(files.map(f => f.file), t, this.where(), this.mode(), this.about());
    } else void this.chat.sendMessage(t, this.where(), this.mode(), 'generic', this.about());
    this.clear();
    this.sent.emit();
  }

  /** Stop: what was waiting goes back in the bar, nothing is sent on its own. */
  stop(): void {
    this.chat.cancelStream();
    const back = this.chat.waiting().map(w => w.text);
    this.chat.waiting.set([]);
    if (back.length) this.text.update(t => [t.trim(), ...back].filter(Boolean).join('\n'));
  }
  sendWaiting(id: string): void {
    const t = this.chat.unqueue(id);
    if (t && !this.chat.isStreaming()) void this.chat.sendMessage(t, this.where(), this.mode(), 'generic', this.about());
  }
  editWaiting(id: string): void {
    const t = this.chat.unqueue(id);
    if (!t) return;
    this.text.update(now => [now.trim(), t].filter(Boolean).join('\n'));
    queueMicrotask(() => this.focus());
  }

  // ── files ───────────────────────────────────────────────────────────────
  attach(button: HTMLElement): void { this.menu.update(m => m ? null : button.getBoundingClientRect()); }
  choose(field: HTMLInputElement): void { this.menu.set(null); field.click(); }
  picked(e: Event): void {
    const field = e.target as HTMLInputElement, files = [...(field.files ?? [])];
    field.value = '';
    this.add(files);
  }
  add(files: File[]): void {
    const { ready, refused } = prepare(files);
    if (ready.length) this.files.update(f => [...f, ...ready]);
    if (refused.length) this.tell(refused.join(' '));
    queueMicrotask(() => { if (!this.touch) this.focus(); });
  }
  drop1(id: string): void {
    const f = this.files().find(x => x.id === id);
    if (f?.url) URL.revokeObjectURL(f.url);
    this.files.update(l => l.filter(x => x.id !== id));
  }
  paste(e: ClipboardEvent): void {
    const files = filesOf(e.clipboardData);
    if (!files.length || e.clipboardData?.getData('text/plain')) return;    // a copied cell or paragraph brings its picture too
    e.preventDefault();
    this.add(files);
  }
  private dropTimer: number | undefined;
  /** «Leave» comes at every element crossed: the drag is over when this stops being called. */
  over(e: DragEvent): void {
    if (!hasFiles(e.dataTransfer)) return;
    e.preventDefault();
    this.dropping.set(true);
    window.clearTimeout(this.dropTimer);
    this.dropTimer = window.setTimeout(() => this.dropping.set(false), 250);
  }
  drop(e: DragEvent): void {
    this.dropping.set(false);
    const files = filesOf(e.dataTransfer);
    if (!files.length) return;
    e.preventDefault();
    e.stopPropagation();
    this.add(files);
  }

  // ── dictation ───────────────────────────────────────────────────────────
  async dictate(): Promise<void> {
    if (this.chat.isStreaming() || this.dict.busy) return;
    const el = this.ta()?.nativeElement;
    this.at = el && document.activeElement === el ? el.selectionStart : null;             // where the words go
    this.voice.stop();
    if (!(await this.dict.start())) this.tell(tr('The browser does not give me the microphone'));
  }

  async endDictation(send: boolean): Promise<void> {
    let d: Dictated | null = null;
    try { d = await this.dict.finish(this.session()); }
    catch { this.tell(tr('Dictation not available now')); return; }
    if (!d) { this.tell(tr('I heard nothing')); return; }
    const all = this.text(), at = this.at ?? all.length, before = all.slice(0, at), after = all.slice(at);
    const glue = { before: before && !/\s$/.test(before) ? before + ' ' : before, after: after && !/^\s/.test(after) ? ' ' + after : after };
    this.text.set(glue.before + d.text + glue.after);
    this.mineBack.set(false);
    this.tidied.set(d.changed ? { ...d, ...glue } : null);
    if (send) { this.send(); return; }
    setTimeout(() => {
      const el = this.ta()?.nativeElement, end = (glue.before + d.text).length;
      if (el) { el.focus(); el.setSelectionRange(end, end); }
    });
  }

  /** Said inside the bar, where he is looking: a toast would cover it. */
  private tell(text: string): void { this.told.set(text); setTimeout(() => this.told.update(v => v === text ? '' : v), 5000); }

  swap(t: Dictated & { before: string; after: string }): void {
    const now = this.mineBack() ? t.said : t.text, next = this.mineBack() ? t.text : t.said;
    this.text.update(v => v.replace(now, () => next));
    this.mineBack.update(v => !v);
  }

  // ── microphone: a tap dictates, holding it records a voice message (release = send, slide left = cancel) ──────────
  micDown(e: PointerEvent): void {
    if (this.recording() || this.chat.isStreaming() || this.dict.busy) return;
    e.preventDefault();
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
    this.fromX = e.clientX;
    this.letGo.set(false);
    this.held = false;
    this.holdTimer = window.setTimeout(() => { this.held = true; void this.startNote(); }, 350);
  }
  micMove(e: PointerEvent): void { if (this.recording()) this.letGo.set(this.fromX - e.clientX > 80); }
  micUp(): void {
    window.clearTimeout(this.holdTimer);
    if (!this.held) { void this.dictate(); return; }
    this.held = false;
    if (this.recording()) void this.endNote(this.letGo()); else this.released = this.letGo();
  }
  micCancel(): void {
    window.clearTimeout(this.holdTimer);
    if (!this.held) return;
    this.held = false;
    if (this.recording()) void this.endNote(true); else this.released = true;
  }
  private async startNote(): Promise<void> {
    this.released = null;
    try { await this.note.start(); } catch { this.tell(tr('The browser does not give me the microphone')); return; }
    this.voice.stop();
    this.recording.set(true);
    this.noteSeconds.set(0);
    const from = performance.now();
    this.noteTimer = window.setInterval(() => this.noteSeconds.set((performance.now() - from) / 1000), 250);
    if (this.released !== null) void this.endNote(this.released);
  }
  private async endNote(cancel: boolean): Promise<void> {
    window.clearInterval(this.noteTimer);
    this.recording.set(false);
    this.letGo.set(false);
    const out = await this.note.stop(cancel);
    if (!out) return;
    void this.chat.sendVoice(out.blob, this.note.mime, out.seconds, this.where(), this.mode(), this.about());
    this.sent.emit();
  }

  talk(): void {
    if (this.live.on) { this.live.stop(); return; }
    this.voice.stop();
    void this.live.start(this.mode()).then(() => { if (this.live.error()) this.tell(this.live.error()); });
  }
}
