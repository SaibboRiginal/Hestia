import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, NgZone, computed, effect, inject, signal, untracked, viewChild } from '@angular/core';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { IconComponent, ToastService } from '../../ui';
import { assistantName, tr, TrPipe } from '../../core/i18n';
import { OwnerPrefsService } from '../../core/prefs/owner-prefs.service';
import { AppearanceService } from '../../services/appearance.service';
import { ChatService } from '../../services/chat.service';
import { LiveVoiceService } from '../../services/live-voice.service';
import { MascotService, Moment, PACE_CHOICES, StageOrder } from '../../services/mascot.service';
import { NotificationsService } from '../../services/notifications.service';
import { PresenceService } from '../../services/presence.service';
import { VoiceService } from '../../services/voice.service';
import { AssistantAct, AssistantBrain, Doing, waitingSpot } from './assistant-brain';
import { Body } from './body';
import { REACH } from './path';
import { Mark, PetAct, PetBrain, Senses } from './pet-brain';
import { Character, PAGE, Sprite } from './sprite';
import { Together } from './together';
import { EffectsService } from '../effects/effects.service';
import { World, deepActive, deepHit } from './world';

/** Changes of direction in one hand: from here on it was shaken. */
const SHAKEN = 5;
/** Away at least this long = a return worth a little scene (minutes). */
const AWAY = 10;
/** A narrow screen keeps its own place for the assistant: beside the bar of a phone is not beside a wide page. */
const screenKind = () => (window.innerWidth <= 860 ? 'phone' : 'wide');
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
/** What a click is for when it lands on one of these; anywhere else it is a call to the pet. */
const PRESSED = 'button, a, input, select, textarea, label, summary, video, canvas, [role], [contenteditable], [tabindex], hx-characters';
interface Sign { id: number; kind: Mark; icon: string; text: string; dx: number; wait: number }
/** The signs over a head: hearts, notes and stars come in a few, one after the other. */
const SIGNS: Record<Mark, { icon?: string; text?: string; at: number[] }> = {
  heart: { icon: 'heart', at: [-9, 8, 0] }, note: { icon: 'music', at: [-7, 9] }, dizzy: { icon: 'sparkle', at: [-14, 0, 14] }, puff: { icon: 'wind', at: [6] },
  surprise: { text: '!', at: [0] }, question: { text: '?', at: [0] },
};
const PET_ACTS: PetAct[] = ['go', 'sit', 'sleep', 'play', 'chase', 'look', 'cheer'];

interface Grab { who: 'assistant' | 'pet'; id: number; dx: number; dy: number; x0: number; y0: number; moved: boolean; held: boolean; way: number; turns: number; trail: { x: number; y: number; t: number }[] }

/**
 * <hx-characters> — the assistant made visible and a pet, on every page (docs/work/2026-12-22-mascot-game). The pet uses
 * the blocks of the page like a platform game (`world`, `path`, `body`) with a head of its own (`pet-brain`); the
 * assistant floats where the owner puts it, shows what it is doing and judges the pet (`assistant-brain`). No model
 * here: an order of the assistant (`MascotService.order`) only says who, what and where. One loop outside Angular:
 * stopped while the tab is hidden, at most 60 steps a second while somebody moves, a few while they rest or sleep. Click
 * on the assistant = mini chat, hold = «Talk»; right click (on touch: hold the pet) = pace, hide, change. Click, stroke,
 * tease, shake the pet or leave it in the assistant's arms (`together`): each has its own answer.
 */
@Component({
  selector: 'hx-characters',
  imports: [IconComponent, RouterLink, TrPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (look.pet()) {
      <div class="c front" #pet>
        <canvas #petCanvas aria-hidden="true"></canvas>
        <div class="hit pet" (pointerdown)="down('pet', $event)" (pointermove)="move($event)" (pointerup)="up($event)" (pointercancel)="drop()" (contextmenu)="openMenu('pet', $event)"></div>
        @for (m of petSigns(); track m.id) { <span class="sign" [class]="m.kind" aria-hidden="true" [style.--dx.px]="m.dx" [style.animation-delay.ms]="m.wait">@if (m.icon) { <hx-icon [name]="m.icon" [size]="15" /> } @else { {{ m.text }} }</span> }
        <span class="zz" #petZ aria-hidden="true">z<small>z</small></span>
      </div>
    }
    @if (look.assistant()) {
      <div class="c" #assistant [class.left]="side() === 'left'" [class.high]="high()">
        <canvas #assistantCanvas aria-hidden="true"></canvas>
        <button class="hit" (keydown.enter)="tap()" (keydown.space)="tap(); $event.preventDefault()"
                (pointerdown)="down('assistant', $event)" (pointermove)="move($event)" (pointerup)="up($event)" (pointercancel)="drop()" (contextmenu)="openMenu('assistant', $event)">{{ name }}</button>
        @for (m of herSigns(); track m.id) { <span class="sign" [class]="m.kind" aria-hidden="true" [style.--dx.px]="m.dx" [style.animation-delay.ms]="m.wait">@if (m.icon) { <hx-icon [name]="m.icon" [size]="15" /> } @else { {{ m.text }} }</span> }
        @if (doing() === 'listen') { <span class="ring" aria-hidden="true"></span> }
        @if (doing() === 'think') { <span class="dots" aria-hidden="true"><i></i><i></i><i></i></span> }
        @if (doing() === 'sleep') { <span class="zz on" aria-hidden="true">z<small>z</small></span> }
        @if (mascot.reaction(); as r) {
          @if (r.text) {
            <div class="say hx-fade-in" role="status">
              <span>{{ r.text }}</span>
              @if (r.action; as act) { <button (click)="mascot.run(act)">{{ act.label }}</button> }
              <button class="x" (click)="mascot.dismiss()" [attr.aria-label]="'Close' | tr">×</button>
            </div>
          }
        }
      </div>
    }
    @if (menu(); as m) {
      <div class="hx-ctx-scrim" (click)="menu.set(null)" (contextmenu)="menu.set(null); $event.preventDefault()"></div>
      <div class="hx-ctx hx-fade-in" role="menu" [style.left.px]="m.x" [style.top.px]="m.top" [style.bottom.px]="m.bottom" (keydown.escape)="menu.set(null)">
        @if (m.who === 'pet') {
          @for (p of paces; track p.value) {
            <button type="button" role="menuitemradio" [attr.aria-checked]="mascot.pace() === p.value" (click)="mascot.setPace(p.value); menu.set(null)">
              <hx-icon [name]="mascot.pace() === p.value ? 'check' : p.icon" [size]="16" />{{ p.label }}</button>
          }
        }
        <button type="button" role="menuitem" class="next" routerLink="/p/aphrodite/look" (click)="menu.set(null)"><hx-icon name="palette" [size]="16" />{{ "Change the character" | tr }}</button>
        <button type="button" role="menuitem" (click)="hide(m.who)"><hx-icon name="eye-off" [size]="16" />{{ "Hide" | tr }}</button>
      </div>
    }`,
  styles: [`
    :host { position: fixed; inset: 0 auto auto 0; width: 0; height: 0; z-index: 690; }
    .c { position: fixed; left: 0; top: 0; width: 0; height: 0; will-change: transform; visibility: hidden; }
    .c.on { visibility: visible; transition: opacity .16s ease; }
    .c.away { opacity: 0; }
    .front { z-index: 1; }                                     /* in her arms it is in front of her */
    .sign { position: absolute; left: calc(var(--dx, 0px) - 8px); top: calc(var(--head, -60px) - 20px); width: 16px; text-align: center; font: 800 17px/1 var(--font-sans, sans-serif); color: var(--text-2);
            pointer-events: none; opacity: 0; filter: drop-shadow(0 0 1.5px var(--bg)) drop-shadow(0 0 1.5px var(--bg)); animation: hx-sign 1.3s ease-out both; }
    .sign.heart { color: #e0445c; } .sign.heart hx-icon { --icon-fill: currentColor; } .sign.surprise { color: var(--warning); } .sign.dizzy { color: var(--warning); }
    @keyframes hx-sign { 0% { opacity: 0; transform: translateY(8px) scale(.5); } 25% { opacity: 1; transform: translateY(0) scale(1.1); } 70% { opacity: 1; } 100% { opacity: 0; transform: translateY(-18px) scale(.95); } }
    canvas { position: absolute; image-rendering: pixelated; pointer-events: none; filter: drop-shadow(0 2px 2px rgba(0,0,0,.18)); }
    /* Only the body takes the pointer, not the empty corners of the frame. */
    .hit { position: absolute; padding: 0; border: 0; background: none; cursor: grab; touch-action: none; user-select: none; -webkit-user-select: none; border-radius: 40%;
           font-size: 0; color: transparent; }                      /* its name is for who listens to the page: a tooltip would cover its face */
    .hit:active { cursor: grabbing; }
    .hit:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
    .zz { position: absolute; font: 700 13px var(--font-sans, sans-serif); color: var(--text-3); opacity: 0; left: var(--zx, 16px); top: var(--zy, -60px); }
    .zz small { font-size: 10px; margin-left: 1px; }
    .zz.on { animation: hx-zz 2.6s ease-in-out infinite; }
    @keyframes hx-zz { 0% { opacity: 0; transform: translate(0, 4px); } 40% { opacity: 1; } 100% { opacity: 0; transform: translate(6px, -8px); } }
    .dots { position: absolute; left: var(--zx, 20px); top: var(--zy, -60px); display: flex; gap: 3px; padding: 5px 7px; border-radius: 10px;
            background: linear-gradient(var(--surface), var(--surface)), var(--bg); border: 1px solid var(--border); }
    .dots i { width: 5px; height: 5px; border-radius: 50%; background: var(--text-2); animation: hx-think 1.2s infinite; }
    .dots i:nth-child(2) { animation-delay: .2s; } .dots i:nth-child(3) { animation-delay: .4s; }
    @keyframes hx-think { 0%, 60%, 100% { opacity: .3; transform: translateY(0); } 30% { opacity: 1; transform: translateY(-3px); } }
    .ring { position: absolute; left: -44px; top: -50px; width: 88px; height: 88px; border-radius: 50%; border: 2px solid var(--accent); pointer-events: none; animation: hx-ring 1.4s ease-out infinite; }
    @keyframes hx-ring { from { opacity: .7; transform: scale(.9); } to { opacity: 0; transform: scale(1.25); } }
    .say { position: absolute; bottom: 14px; right: var(--say, 50px); width: max-content; max-width: min(260px, calc(100vw - 130px)); display: flex; flex-direction: column; gap: 6px;
           padding: 9px 30px 9px 12px; border-radius: 14px 14px 4px 14px; background: linear-gradient(var(--surface), var(--surface)), var(--bg);
           border: 1px solid var(--border); box-shadow: var(--shadow-2); font-size: 13.5px; color: var(--text); }
    .left .say { right: auto; left: var(--say, 50px); border-radius: 14px 14px 14px 4px; }
    .high .say { bottom: auto; top: 8px; right: -24px; border-radius: 14px 4px 14px 14px; } .high.left .say { right: auto; left: -24px; border-radius: 4px 14px 14px 14px; }
    .say button { align-self: flex-start; font-size: 13px; color: var(--accent); padding: 0; background: none; border: 0; cursor: pointer; }
    .say button:hover { text-decoration: underline; }
    .say .x { position: absolute; top: 4px; right: 8px; color: var(--text-3); font-size: 16px; line-height: 1; }
    .next:not(:first-child) { border-top: 1px solid var(--border); border-radius: 0; margin-top: 4px; padding-top: 9px; }
    :host-context([data-motion=none]) .sign { opacity: 1; }
    :host-context([data-motion=none]) *, :host-context([data-motion=none]) .zz { animation: none !important; }
    @media (prefers-reduced-motion: reduce) { * { animation: none !important; } .sign { opacity: 1; } }
  `],
})
export class CharactersComponent {
  readonly look = inject(AppearanceService);
  readonly mascot = inject(MascotService);
  private prefs = inject(OwnerPrefsService);
  private chat = inject(ChatService);
  private live = inject(LiveVoiceService);
  private voice = inject(VoiceService);
  private presence = inject(PresenceService);
  private notices = inject(NotificationsService);
  private router = inject(Router);
  private toasts = inject(ToastService);
  private zone = inject(NgZone);
  readonly name = assistantName();

  private petBox = viewChild<ElementRef<HTMLElement>>('pet');
  private petCanvas = viewChild<ElementRef<HTMLCanvasElement>>('petCanvas');
  private petZ = viewChild<ElementRef<HTMLElement>>('petZ');
  private herBox = viewChild<ElementRef<HTMLElement>>('assistant');
  private herCanvas = viewChild<ElementRef<HTMLCanvasElement>>('assistantCanvas');

  readonly menu = signal<{ who: Character['role']; x: number; top: number | null; bottom: number | null } | null>(null);
  readonly paces = PACE_CHOICES;
  readonly side = signal<'left' | 'right'>('right');
  /** At the top of the page (her seat next to the sentence): the balloon goes under her, or it would cover the sentence. */
  readonly high = signal(false);
  readonly doing = computed<Doing>(() => {
    const live = this.live.state();
    if (live === 'listening' || live === 'hearing') return 'listen';
    if (live === 'speaking' || this.voice.playing()) return 'talk';
    if (live === 'thinking') return 'think';
    if (this.chat.isStreaming()) {
      const id = this.chat.currentStreamingId();
      return (id ? this.chat.messages().find(x => x.id === id) : undefined)?.content ? 'talk' : 'think';
    }
    return this.presence.tone() === 'sleep' ? 'sleep' : 'idle';
  });

  readonly petSigns = signal<Sign[]>([]);
  readonly herSigns = signal<Sign[]>([]);
  private signs = 0;

  private fx = inject(EffectsService);
  private world = new World();
  private body = new Body();
  private brain = new PetBrain(this.body);
  private her = new AssistantBrain();
  private together = new Together(this.brain, this.her);
  private petSprite = new Sprite();
  private herSprite = new Sprite();
  private grab: Grab | null = null;
  private holdTimer: ReturnType<typeof setTimeout> | undefined;
  private cursor: { x: number; y: number; at: number } | null = null;
  private last = 0;
  private scanAt = 0;
  private scrolledAt = -9;
  private resizedAt = -9;
  private resizing = false;
  /** A reading of the page not finished yet. */
  private reading: Generator<void> | null = null;
  private wantScan = true;
  private pageAt = 0;
  private inputAt = performance.now() / 1000;
  private typedAt = -99;
  private frameId = 0;
  private timerId: ReturnType<typeof setTimeout> | undefined;
  private stopped = false;
  private placed = false;
  private badge = -1;
  private readonly slow = matchMedia('(prefers-reduced-motion: reduce)');

  constructor() {
    effect(() => { const c = this.look.pet(); if (c) this.petSprite.load(c, this.look.sheetUrl(c)); this.wantScan = true; });
    effect(() => {
      const c = this.look.assistant();
      if (c) this.herSprite.load(c, this.look.sheetUrl(c));
      this.mascot.present.set(!!c);                    // on screen = the one door to the assistant
    });
    effect(() => { document.documentElement.style.setProperty('--assistant-seat', this.look.assistant() ? 'block' : 'none'); });
    effect(() => { document.documentElement.dataset['mascotSide'] = this.side(); });
    effect(() => {
      const r = this.mascot.reaction();
      if (!r) return;
      const t = this.now();
      this.her.play({ cheer: 'happy', proud: 'happy', comfort: 'comfort', nudge: 'point' }[r.kind], r.action ? 8 : 4, t);
      if ((r.kind === 'cheer' || r.kind === 'proud') && this.body.on && !this.brain.task?.order) this.brain.order('cheer', t);
    });
    effect(() => {
      const n = this.notices.badge();
      untracked(() => { if (this.badge >= 0 && n > this.badge) this.brain.notice(this.world.find('notifications'), 1, this.now()); this.badge = n; });
    });
    this.mascot.stage = o => this.order(o);
    this.mascot.scene = () => ({ who: [...(this.look.assistant() ? ['assistant' as const] : []), ...(this.look.pet() ? ['pet' as const] : [])], places: this.world.labels() });
    this.mascot.moment = m => void this.littleScene(m);
    this.zone.runOutsideAngular(() => this.start());
    inject(DestroyRef).onDestroy(() => this.end());
  }

  // ── the loop ──────────────────────────────────────────────────────────────
  private readonly abort = new AbortController();

  private start(): void {
    const on = (t: EventTarget, name: string, fn: (e: any) => void, capture = false) => t.addEventListener(name, fn, { passive: true, capture, signal: this.abort.signal });
    on(window, 'pointermove', (e: PointerEvent) => { this.cursor = { x: e.clientX, y: e.clientY, at: this.now() }; this.here(); }, true);
    on(window, 'keydown', () => { this.typedAt = this.now(); this.here(); }, true);
    on(window, 'pointerdown', () => this.here(), true);
    on(window, 'scroll', () => { this.scrolledAt = this.now(); }, true);
    on(window, 'resize', () => { this.resizedAt = this.now(); this.reading = null; if (!this.resizing) { this.resizing = true; this.wake(); } });
    on(window, 'click', (e: MouseEvent) => this.used(e), true);
    on(document, 'visibilitychange', () => { if (!document.hidden) this.wake(); });
    new MutationObserverUntil(document.body, () => { this.wantScan = true; }, this.abort.signal);
    const sub = this.router.events.subscribe(e => { if (e instanceof NavigationEnd) { this.pageAt = this.now(); this.wantScan = true; this.brain.boredom = Math.min(1, this.brain.boredom + .1); } });
    this.abort.signal.addEventListener('abort', () => sub.unsubscribe());
    this.wake();
  }

  private end(): void {
    this.stopped = true;
    this.abort.abort();
    cancelAnimationFrame(this.frameId);
    clearTimeout(this.timerId);
    clearTimeout(this.unseen);
    this.mascot.present.set(false);
    this.mascot.stage = null;
    this.mascot.scene = null;
    this.mascot.moment = null;
  }

  private now(): number { return performance.now() / 1000; }

  /** Always outside Angular: started from a tap or a drag the loop would draw the whole site again at every frame, for ever. */
  private wake(): void {
    this.zone.runOutsideAngular(() => {
      cancelAnimationFrame(this.frameId);
      clearTimeout(this.timerId);
      this.last = this.now();
      this.frameId = requestAnimationFrame(() => this.frame());
    });
  }

  /** The owner does something: after a while away it is a return. */
  private here(): void {
    const now = this.now(), away = (now - this.inputAt) / 60;
    this.inputAt = now;
    if (away >= AWAY) this.mascot.moment?.({ why: 'back', away_minutes: Math.round(away) });
  }

  /** The assistant decides what the two do now (few times a day); meanwhile and otherwise they live on by themselves. */
  private async littleScene(m: Moment): Promise<void> {
    if (this.still || document.hidden) return;
    this.her.play('wave', 2.4, this.now());
    const stage = this.mascot.scene?.();
    if (stage?.who.length) this.mascot.perform(await this.look.direct(stage, m, document.title));
  }

  private get still(): boolean { return this.slow.matches || document.documentElement.dataset['motion'] === 'none'; }

  private frame(): void {
    if (this.stopped || document.hidden) return;                       // visibilitychange starts it again
    const now = this.now(), dt = Math.min(.2, now - this.last);
    if (dt < 1 / 75) { this.frameId = requestAnimationFrame(() => this.frame()); return; }       // a 144 Hz screen: 60-70 steps are enough
    this.last = now;
    const pet = this.look.pet(), her = this.look.assistant();
    if (pet || her) {
      this.readPage(now);
      this.moveAll(dt, now);
      if (!this.still) this.play(dt, now);
      this.drawAll(now);
    }
    // Nobody goes anywhere: only the picture changes, some steps a second are enough; fewer while they sleep.
    const wait = !pet && !her ? 1000 : this.grab || this.resizing || now - this.scrolledAt < .3 ? 0 : this.still ? 200
      : this.her.flying || (pet && this.body.moving) ? 0 : pet && this.brain.task?.act === 'sleep' && now - this.inputAt > 2 && this.doing() !== 'talk' ? 200 : this.handNear(now) ? 25 : 80;
    if (wait && !this.reading) this.timerId = setTimeout(() => { this.frameId = requestAnimationFrame(() => this.frame()); }, wait);
    else this.frameId = requestAnimationFrame(() => this.frame());
  }

  /** The pointer moves next to one of the two: strokes and games are seen only with more steps. */
  private handNear(now: number): boolean {
    const c = this.cursor;
    return !!c && now - c.at < .4 && Math.min(Math.hypot(c.x - this.body.x, c.y - this.body.y), Math.hypot(c.x - this.her.x, c.y - this.her.y)) < 240;
  }

  /** Reads the blocks again when something changed (never more than twice a second), follows them while scrolling. */
  private readPage(now: number): void {
    if (this.resizing) {
      // While the window changes only what is known moves; it is read again, and everybody told, when it stops.
      if (now - this.resizedAt < .2) { this.world.resize(); this.her.home = this.homeNow(); }
      else { this.resizing = false; this.goHome(true); this.scanAt = -9; }
    } else if (now - this.scrolledAt < .15) { this.reading = null; this.world.follow(); this.rideSeat(); }
    else if (this.reading) this.readSome(now);
    else if ((this.wantScan && now - this.scanAt > (this.body.moving ? .5 : 1.5)) || now - this.scanAt > 5 || this.scrolledAt > this.scanAt) {
      this.wantScan = false;
      this.scanAt = now;
      this.reading = this.world.read(PAGE.pet.tall * this.unit * .9);
      this.readSome(now);
    }
    if (this.body.on) {
      const old = this.body.on, p = this.world.byId(old.id);
      if (!p) this.body.on = null;                                     // its block went away: it falls
      else {
        if (now - this.scrolledAt < .5 || this.resizing) this.body.x += p.x1 - (this.rideX ?? p.x1);
        this.body.on = p; this.body.y = p.y;
        if (this.resizing) this.body.x = clamp(this.body.x, p.x1, p.x2);
        if (this.body.x < p.x1 - 6 || this.body.x > p.x2 + 6) this.body.on = null;
      }
    }
    this.rideX = this.body.on?.x1 ?? null;
  }
  private rideX: number | null = null;

  /** A few milliseconds of reading a frame: the page never waits for it. The very first one goes to the end. */
  private readSome(now: number): void {
    const until = performance.now() + (this.world.platforms.length ? 3 : 1000);
    while (!this.reading!.next().done) if (performance.now() > until) return;
    this.reading = null;
    this.stepAside();
    if (now - this.pageAt > 2.5 && this.world.fresh.length && this.world.fresh.length <= 3) this.brain.notice(this.world.fresh[0], .6, now);
  }

  /** Never on top of something to press or to read: it waits right next to it and goes back home when the place is free. */
  private stepAside(): void {
    if (!this.herSprite.char || this.her.held) return;
    const { w, h } = PAGE.assistant.hit, u = this.unit, { x, y } = this.her.home;
    const seat = this.seat();
    const left = this.onSeat && !seat, taken = seat && !this.onSeat;
    this.onSeat = seat;
    if (seat) { this.her.aside = seat; this.homeFree = 0; if (taken) this.moveUnseen(); return; }
    const far = this.her.aside, spot = waitingSpot({ x, y }, left ? null : this.her.aside, w * u, h * u, [...this.world.controls, ...this.world.texts], { left: 4, right: this.world.width - 4, top: 4, bottom: window.innerHeight }, this.homeFree, this.now());
    this.her.aside = spot.aside;
    this.homeFree = spot.freeAt;
    if (left || far !== spot.aside) this.moveUnseen();
  }

  /** From home to the seat of a page and back: she fades and is there. Flying across the window at every page and every
   *  scroll was too much (Marko 2026-12-24); she flies only for an errand, or a few steps aside. */
  private moveUnseen(): void {
    const to = () => this.her.aside ?? this.her.home, box = this.herBox()?.nativeElement;
    if (this.her.held || this.her.flying && !this.onSeat || Math.hypot(to().x - this.her.x, to().y - this.her.y) < 200) return;
    if (this.still || !box) { this.her.appear(to().x, to().y); return; }
    box.classList.add('away');
    this.her.waits = true;
    clearTimeout(this.unseen);
    this.unseen = setTimeout(() => { this.her.waits = false; if (!this.her.held) this.her.appear(to().x, to().y); box.classList.remove('away'); this.wake(); }, 170);
  }
  private unseen: ReturnType<typeof setTimeout> | undefined;
  private homeFree = 0;
  private onSeat: { x: number; y: number } | null = null;

  /** The page scrolls under her seat: she goes along, she does not fly after it. */
  private rideSeat(): void {
    const from = this.onSeat, el = from && this.seatOf();
    if (!from || !el) return;
    const at = this.seatPoint(el.getBoundingClientRect());
    this.her.carry(at.x - from.x, at.y - from.y);
    this.onSeat = at;
  }

  /** A page keeps a seat for the assistant next to its sentence («Today»: `data-assistant-seat`; module pages: the
   *  SDK's `hxk-hero`), unless moved away from it. */
  private seat(): { x: number; y: number } | null {
    const el = this.seatOf();
    this.seatZoom = 1;
    if (!el) { this.leftSeat = false; return null; }
    const r = el.getBoundingClientRect();
    const pane = el.closest('.pane')?.getBoundingClientRect();              // a page that scrolls inside itself
    if (this.leftSeat || !r.width || r.top < (pane ? pane.top : 0) - 20 || r.bottom > (pane ? pane.bottom + 24 : window.innerHeight)) return null;
    // She fits the seat whatever figure she has: a tall one must not stand on the words or on the box under it.
    const tall = PAGE.assistant.tall * this.unit;
    this.seatZoom = Math.min(Number((el as HTMLElement).dataset['zoom']) || 1, r.height * 1.1 / tall);
    return this.seatPoint(r);
  }
  private seatOf(): Element | null {
    const own = this.mascot.seat();
    return document.querySelector('[data-assistant-seat]') ?? (own?.isConnected ? own : null);
  }
  private seatPoint(r: DOMRect): { x: number; y: number } {
    // The frame has room over her head: it is her body that stands in the middle of the seat.
    const over = (this.herSprite.char?.frame.h ?? 60) * this.scale('assistant') - PAGE.assistant.tall * this.unit * this.seatZoom;
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 - over / 2 };
  }
  private leftSeat = false;
  /** Her size on the seat: what fits it, bigger only on the page about herself (`data-zoom`). */
  private seatZoom = 1;

  private senses: Senses | null = null;

  private moveAll(dt: number, now: number): void {
    if (!this.placed) {
      this.placed = true;
      const seat = this.her.aside;                                       // the page has one: she is there from the first moment, no flight
      this.goHome(false);
      if (seat) { this.her.aside = seat; this.her.appear(seat.x, seat.y); }
      this.body.place(this.world.width * .6, Math.max(80, this.world.floor - 220));
    }
    // The same body for every pet, whoever drew it; only at the sides of the window it counts how wide it is.
    const u = this.unit, { w, h } = PAGE.pet.hit, half = Math.max(w / 2, this.petSprite.half) * u;
    REACH.margin = Math.max(10, w * .4 * u);                           // the whole body on the block, not half of it in the air
    this.world.narrowest = w * .68 * u;
    this.brain.pace = this.mascot.pace();
    this.brain.hand.size = { w: w * 1.15 * u, h: h * 1.1 * u };
    const hu = u * this.seatZoom;
    this.her.hand.size = { w: PAGE.assistant.hit.w * hu, h: PAGE.assistant.hit.h * hu };
    REACH.x1 = half; REACH.x2 = this.world.width - half;
    this.brain.bounds = { x1: half, x2: this.world.width - half, floor: this.world.floor };
    const pet = this.look.pet();
    const typing = deepActive();
    const senses = this.senses = {
      now, platforms: this.world.platforms, controls: this.world.controls, texts: this.world.texts, cursor: this.cursor, assistant: this.look.assistant() ? this.her : null,
      calm: !!typing && /^(TEXTAREA|INPUT)$/.test(typing.tagName) && now - this.inputAt < 20 || now - this.typedAt < 6, night: this.presence.tone() === 'sleep' && now - this.inputAt > 60,
    };
    if (pet) {
      if (this.still) { if (!this.body.on && !this.body.held) this.fallAtOnce(); }
      else for (let left = dt; left > 0; left -= 1 / 90) this.brain.tick(Math.min(left, 1 / 90), senses);
      for (const n of this.brain.news.splice(0)) this.together.news(n, now, this.busy);
      this.together.tick(now);
    }
    if (this.still) { const at = this.her.aside ?? this.her.home; if (!this.her.held) { this.her.x = at.x; this.her.y = at.y; } }
    else this.her.tick(Math.min(dt, .05), now, pet ? { x: this.body.x, y: this.body.y, lively: this.body.moving } : null, this.cursor);
    if (this.brain.marks.length) this.sign(this.petSigns, this.brain.marks.splice(0));
    if (this.her.marks.length) this.sign(this.herSigns, this.her.marks.splice(0));
  }

  /** They live in what falls: the pet leaves a trail, gets covered and shakes it off, jumps at a piece; she pushes it aside when
   *  she flies, and both enjoy a pointer that clears the edges. */
  private play(dt: number, now: number): void {
    const f = this.fx.falling, b = this.body, pet = !!this.look.pet(), from = this.before;
    this.before = { x: b.x, y: b.y, hx: this.her.x, hy: this.her.y, on: !!b.on };
    if (!f || !from) { this.covered = 0; return; }
    if (this.fx.cleared > 14) { this.fx.cleared = 0; if (!this.busy && !this.her.flying) this.her.play('happy', 1.4, now); }
    else this.fx.cleared *= Math.max(0, 1 - dt * 2);
    if (this.her.flying) f.hand(this.her.x, this.her.y, (this.her.x - from.hx) / dt, (this.her.y - from.hy) / dt);
    if (!pet || !b.on) { if (pet && b.held) f.hand(b.x, b.y - 20, (b.x - from.x) / dt, (b.y - from.y) / dt); return; }
    const went = b.x - from.x;
    if (!from.on) f.wipe(b.x, b.y, 24, 0, -80);                          // it lands in it
    else if (Math.abs(went) > .6) { f.wipe(b.x, b.y, 13, went / dt, 0); this.covered = Math.max(0, this.covered - dt * .5); }
    else this.covered += dt / 24;
    if (this.covered > 1) {
      this.covered = 0;
      this.brain.show('dizzy', 1.1, now);
      for (let i = 0; i < 30; i++) f.puff(b.x + (Math.random() - .5) * 44, b.y - 18 - Math.random() * 36, (Math.random() - .5) * 330, -60 - Math.random() * 150, 2.4);
      f.wipe(b.x, b.y, 34);
      if (!this.busy && !this.her.flying) this.her.play('happy', 2, now);
    } else if (!b.goal && !this.brain.task?.order && !this.senses?.calm && this.brain.anim(now) !== 'sleep' && Math.random() < dt * .05) {
      const near = f.pieces.find(p => Math.abs(p.x - b.x) < 40 && b.y - p.y > 70 && b.y - p.y < 130);
      if (near) { this.brain.hop(62, 'play', 1.2); near.vy = -160; }
    }
  }
  private before: { x: number; y: number; hx: number; hy: number; on: boolean } | null = null;
  /** How much has fallen on the pet, 0..1. */
  private covered = 0;

  /** The assistant has something to do: no time for games. */
  private get busy(): boolean { return this.doing() !== 'idle' || !!this.mascot.reaction(); }

  /** A sign over a head for a moment. */
  private sign(where: typeof this.petSigns, marks: Mark[]): void {
    const kind = marks[marks.length - 1], { icon = '', text = '', at } = SIGNS[kind];
    const mine = at.map((dx, i) => ({ id: ++this.signs, kind, icon, text, dx, wait: i * 160 }));
    this.zone.run(() => where.set(mine));
    setTimeout(() => this.zone.run(() => where.update(list => list[0]?.id === mine[0].id ? [] : list)), 1900);
  }

  /** «Reduce motion»: it is simply there, on the block below. */
  private fallAtOnce(): void {
    for (let i = 0; i < 400 && !this.body.on; i++) this.body.tick(1 / 60, this.world.platforms, this.brain.bounds);
    if (this.body.on) this.brain.order('sit', this.now());
  }

  private drawAll(now: number): void {
    const pc = this.petCanvas()?.nativeElement, pb = this.petBox()?.nativeElement;
    if (pc && pb && this.petSprite.ready) {
      const k = this.scale('pet'), c = this.petSprite.char!, anim = this.brain.anim(now);
      this.petSprite.draw(pc, anim, this.body.facing < 0, now, this.still);
      const lift = this.body.held && !this.brain.hug ? c.feet * k * .55 : 0;
      this.shape(pb, pc, c.frame.w * k, c.frame.h * k, -c.feet * k + lift, lift, PAGE.pet);
      pb.style.transform = `translate3d(${Math.round(this.body.x)}px, ${Math.round(this.body.y)}px, 0)`;
      this.petZ()?.nativeElement.classList.toggle('on', anim === 'sleep');
    }
    const hc = this.herCanvas()?.nativeElement, hb = this.herBox()?.nativeElement;
    if (hc && hb && this.herSprite.ready) {
      const k = this.scale('assistant'), c = this.herSprite.char!;
      this.herSprite.draw(hc, this.her.anim(this.doing()), this.her.facing < 0, now, this.still);
      const bob = this.still || this.her.held || c.scale < 1 ? 0 :               // a drawn one has its own breath
         Math.sin(now * 1.9) * 3;
      this.shape(hb, hc, c.frame.w * k, c.frame.h * k, -c.frame.h * k / 2, c.frame.h * k / 2, PAGE.assistant, this.unit * this.seatZoom);
      hb.style.transform = `translate3d(${Math.round(this.her.x)}px, ${Math.round(this.her.y + bob)}px, 0)`;
      const side = this.her.x < window.innerWidth / 2 ? 'left' : 'right';
      if (side !== this.side()) this.zone.run(() => this.side.set(side));
      const high = this.her.y < 220;
      if (high !== this.high()) this.zone.run(() => this.high.set(high));
    }
  }

  private shapes = new WeakMap<HTMLElement, string>();
  /** Sizes of the frame and of the part that takes the pointer; written only when they change. */
  private shape(box: HTMLElement, canvas: HTMLElement, w: number, h: number, top: number, foot: number, { tall, hit: area }: { tall: number; hit: { w: number; h: number } }, unit = this.unit): void {
    const key = `${w}:${h}:${top}`, hw = area.w * unit, hh = area.h * unit;
    if (this.shapes.get(box) === key) return;
    this.shapes.set(box, key);
    box.classList.add('on');
    Object.assign(canvas.style, { width: `${w}px`, height: `${h}px`, left: `${-w / 2}px`, top: `${top}px` });
    const hit = box.querySelector<HTMLElement>('.hit')!;
    Object.assign(hit.style, { width: `${hw}px`, height: `${hh}px`, left: `${-hw / 2}px`, top: `${foot - hh}px` });
    box.style.setProperty('--zx', `${hw * .36}px`);
    box.style.setProperty('--zy', `${foot - tall * unit - 8}px`);
    box.style.setProperty('--head', `${foot - tall * unit}px`);
    box.style.setProperty('--say', `${hw / 2 + 11}px`);
  }

  private scale(who: 'assistant' | 'pet'): number {
    return (who === 'pet' ? this.petSprite : this.herSprite).fit * this.unit * (who === 'assistant' ? this.seatZoom : 1);
  }
  /** The size chosen by the owner, smaller on the phone. */
  private get unit(): number { return this.mascot.size() * (window.innerWidth <= 860 ? .75 : 1); }

  // ── the assistant's place ─────────────────────────────────────────────────
  /** Where the owner put her, as shares of the window. */
  private kept(): { fx: number; fy: number } | null {
    const p = this.prefs.get('characters')['place']?.[screenKind()];
    return typeof p?.fx === 'number' && typeof p.fy === 'number' ? p : null;
  }
  private homeNow(): { x: number; y: number } {
    const h = this.kept(), w = window.innerWidth, v = window.innerHeight, phone = w <= 860;
    const c = this.herSprite.char, tall = (c?.frame.h ?? 60) * this.scale('assistant');
    const x = clamp((h?.fx ?? 1 - (phone ? 44 : 62) / w) * w, 26, w - 26);
    const y = clamp((h?.fy ?? 1 - (tall / 2 + (phone ? 70 : 10)) / v) * v, 40, v - 30);
    return { x, y };
  }

  private goHome(keep: boolean): void {
    const { x, y } = this.homeNow();
    if (keep && !this.still) this.her.home = { x, y }; else this.her.settle(x, y);
    this.wantScan = true;
    this.tellPlace();
  }

  private tellPlace(): void { const { x, y } = this.her.home; this.zone.run(() => this.mascot.place.set({ x, y })); }

  // ── hands: tap, hold, drag, throw ─────────────────────────────────────────
  down(who: Grab['who'], e: PointerEvent): void {
    if (e.button !== 0) return;
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
    const o = who === 'pet' ? this.body : this.her;
    this.grab = { who, id: e.pointerId, dx: o.x - e.clientX, dy: o.y - e.clientY, x0: e.clientX, y0: e.clientY, moved: false, held: false, way: 0, turns: 0, trail: [] };
    clearTimeout(this.holdTimer);
    // Hold (without moving) = «Talk», like a walkie-talkie button.
    if (who === 'assistant') this.holdTimer = setTimeout(() => { const g = this.grab; if (g && !g.moved) { g.held = true; this.talk(); } }, 550);
    if (who === 'pet' && e.pointerType === 'touch') this.holdTimer = setTimeout(() => { const g = this.grab; if (g && !g.moved) { g.held = true; this.showMenu('pet', g.x0, g.y0); } }, 550);
  }

  move(e: PointerEvent): void {
    const g = this.grab;
    if (!g || g.id !== e.pointerId || g.held) return;
    if (!g.moved) {
      if (Math.hypot(e.clientX - g.x0, e.clientY - g.y0) < 6) return;
      g.moved = true;
      clearTimeout(this.holdTimer);
      if (g.who === 'pet') { this.brain.hug = null; this.body.grab(); g.dx = 0; g.dy = 10; } else this.her.held = true;
      this.wake();
    }
    const x = clamp(e.clientX + g.dx, 10, window.innerWidth - 10), y = clamp(e.clientY + g.dy, 20, window.innerHeight - 6);
    const from = g.trail[g.trail.length - 1]?.x ?? e.clientX, way = Math.abs(e.clientX - from) > 5 ? Math.sign(e.clientX - from) : g.way;
    if (g.way && way !== g.way) g.turns++;
    g.way = way;
    g.trail.push({ x: e.clientX, y: e.clientY, t: this.now() });
    if (g.trail.length > 6) g.trail.shift();
    if (g.who === 'pet') { this.body.facing = x < this.body.x - 1 ? -1 : x > this.body.x + 1 ? 1 : this.body.facing; this.body.x = x; this.body.y = y; }
    else { this.her.x = x; this.her.y = y; }
  }

  up(e: PointerEvent): void {
    const g = this.grab;
    if (!g || g.id !== e.pointerId) return;
    clearTimeout(this.holdTimer);
    this.grab = null;
    if (g.held) return;
    if (!g.moved) { if (g.who === 'pet') { this.brain.poke(this.now()); this.clickBelow(e); } else this.tap(); this.wake(); return; }
    if (g.who === 'pet') {
      const a = g.trail[0], b = g.trail[g.trail.length - 1], t = Math.max(.016, b.t - a.t);
      const calm = this.now() - b.t > .12;                            // it stopped before letting go: put down, not thrown
      const vx = calm ? 0 : (b.x - a.x) / t, vy = calm ? 0 : (b.y - a.y) / t;
      this.body.release(vx, vy);
      if (calm && !this.still && this.look.assistant() && !this.busy && this.together.onHer) { this.together.hold(this.now()); return; }
      this.brain.thrown(Math.hypot(vx, vy), g.turns >= SHAKEN);
      return;
    }
    this.her.held = false;
    if (this.look.pet() && this.together.close && !this.body.held) this.together.cuddle(this.now()); else this.her.dropped(g.turns >= SHAKEN, this.now());
    this.leftSeat = true;                                               // dragged off its seat on «Today»: it stays where it was put
    this.her.settle(this.her.x, this.her.y);
    this.wantScan = true;
    this.prefs.patch('characters', { place: { ...this.prefs.get('characters')['place'], [screenKind()]: { fx: this.her.x / window.innerWidth, fy: this.her.y / window.innerHeight } } });
    this.tellPlace();
  }

  /** The pet was sitting on something to press: the owner's click was for that. */
  private clickBelow(e: PointerEvent): void {
    const el = deepHit(e.clientX, e.clientY)?.closest<HTMLElement>('button, a, input, select, textarea, [role=button]');
    if (!el) return;
    if (/^(TEXTAREA|SELECT)$/.test(el.tagName) || (el.tagName === 'INPUT' && !/^(checkbox|radio)$/.test((el as HTMLInputElement).type))) el.focus(); else el.click();
  }

  drop(): void {
    clearTimeout(this.holdTimer);
    const g = this.grab;
    this.grab = null;
    if (g?.who === 'pet' && this.body.held) this.body.release(0, 0);
    this.her.held = false;
  }

  /** A click: the mini chat with the current or last conversation (on the Chat page the chat is already there). */
  tap(): void {
    this.mascot.dismiss();
    const patient = this.her.tapped(this.now());
    if (this.router.url.startsWith('/chat')) { if (patient) this.her.play('wave', 2.2, this.now()); return; }
    this.zone.run(() => this.mascot.place.set({ x: this.her.x, y: this.her.y }));   // it may be on a seat, not at home
    this.mascot.chatOpen.update(v => !v);
  }

  openMenu(who: Grab['who'], e: MouseEvent): void {
    e.preventDefault();
    if (this.grab?.held) return;                                       // touch: the hold already did its thing
    this.drop();
    this.showMenu(who, e.clientX, e.clientY);
  }

  private showMenu(who: Grab['who'], x: number, y: number): void {
    const tall = who === 'pet' ? 260 : 110, floor = Math.min(this.world.floor || Infinity, window.innerHeight - 8);
    const up = y > floor / 2;                                          // low on the page it opens upwards, never under the bar of the phone
    const at = up ? Math.min(Math.max(y, tall), floor - 4) : Math.max(8, Math.min(y, floor - tall));
    // The finger that opened the menu goes up now: that click is not a choice, nor a «close».
    const mine = new AbortController();
    window.addEventListener('click', e => { if (e.detail) { e.preventDefault(); e.stopPropagation(); } }, { capture: true, signal: mine.signal });
    window.addEventListener('pointerdown', () => mine.abort(), { capture: true, once: true, signal: this.abort.signal });
    this.zone.run(() => this.menu.set({ who, x: clamp(x, 8, window.innerWidth - 220), top: up ? null : at, bottom: up ? window.innerHeight - at : null }));
  }

  /** Off the site with one click, and back with another. */
  async hide(who: Grab['who']): Promise<void> {
    const c = who === 'pet' ? this.look.pet() : this.look.assistant();
    this.menu.set(null);
    if (!c) return;
    if (!await this.look.choose(who, 'none')) { this.toasts.error(tr('Not saved: the settings do not answer, they are starting or they stopped.')); return; }
    this.toasts.show(tr('Hidden. You find it again in Settings, Personal.'), 'info', { label: tr('alt::Undo'), run: () => void this.look.choose(who, c.id) }, 9000);
  }

  private talk(): void {
    this.her.play('happy', 1.5, this.now());
    this.zone.run(() => {
      if (this.live.on) { this.live.stop(); return; }
      void this.live.start().then(() => { if (this.live.error()) this.toasts.error(this.live.error()); });
    });
  }

  /** The block the owner just used is worth a look; a click where there is nothing to press calls the pet. */
  private used(e: MouseEvent): void {
    const path = e.composedPath().filter((n): n is Element => n instanceof Element), el = path[0];
    if (!el || el.closest('hx-characters')) return;
    if (this.senses && this.look.pet() && !this.still && getSelection()?.isCollapsed !== false && !path.some(n => n.matches(PRESSED))) this.brain.call({ x: e.clientX, y: e.clientY }, this.senses);
    this.brain.notice(el.closest('button, a, .card, input') ?? el, .5, this.now());
  }

  // ── orders of the assistant ───────────────────────────────────────────────
  /** Who does what, where. False when it cannot be done here (unknown block, nobody on screen): nothing happens. */
  private order(o: StageOrder): boolean {
    const now = this.now();
    if (o.who === 'pet') {
      if (!this.look.pet() || this.body.held || !PET_ACTS.includes(o.act as PetAct)) return false;
      this.wake();
      if (o.act === 'chase' || !o.where) { this.brain.order(o.act as PetAct, now); return true; }
      const box = this.box(o.where);
      const spot = box && this.brain.near(box, this.world.platforms);
      if (!spot) return false;
      this.brain.order(o.act as PetAct, now, spot);
      return true;
    }
    if (!this.look.assistant() || this.her.held) return false;
    this.wake();
    const act = o.act as AssistantAct;
    if (!o.where) { this.her.order(act, now); return true; }
    const box = this.box(o.where);
    if (!box) return false;
    // Next to it, on the side with more room, looking at it.
    const w = (this.herSprite.char?.frame.w ?? 48) * this.scale('assistant') * .6, cx = (box.left + box.right) / 2;
    const right = window.innerWidth - box.right > box.left;
    const x = clamp(right ? Math.min(box.right, cx + 260) + w : Math.max(box.left, cx - 260) - w, 40, window.innerWidth - 40);
    this.her.order(act, now, { x, y: clamp((box.top + Math.min(box.bottom, box.top + 120)) / 2, 60, window.innerHeight - 60), face: cx });
    return true;
  }

  private box(where: string): { left: number; right: number; top: number; bottom: number } | null {
    const at = (x: number, y: number, r = 20) => ({ left: x - r, right: x + r, top: y - r, bottom: y + r });
    if (where === 'cursor') return this.cursor && at(this.cursor.x, this.cursor.y);
    if (where === 'assistant') return this.look.assistant() ? at(this.her.x, this.her.y + 40, 40) : null;
    if (where === 'pet') return this.look.pet() ? at(this.body.x, this.body.y - 20, 30) : null;
    return this.world.find(where)?.getBoundingClientRect() ?? null;
  }
}

/** A MutationObserver that ends with a signal. */
class MutationObserverUntil {
  constructor(el: Element, fn: () => void, until: AbortSignal) {
    const o = new MutationObserver(list => { if (list.some(m => !(m.target as Element).closest?.('hx-characters'))) fn(); });
    o.observe(el, { childList: true, subtree: true });
    until.addEventListener('abort', () => o.disconnect());
  }
}
