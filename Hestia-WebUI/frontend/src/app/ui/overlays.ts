/** Overlays: modal, popover, dropdown menu, toast host + service, confirm/choice dialog. */
import {
  ChangeDetectionStrategy, Component, ElementRef, HostListener, Injectable, computed, effect,
  inject, input, output, signal, viewChild,
} from '@angular/core';
import { IconComponent } from './icon.component';
import { ButtonComponent, ButtonVariant } from './button.component';
import { tr, TrPipe } from '../core/i18n';
import { beside } from './beside';

// ── Modal ──────────────────────────────────────────────────────────────────

/**
 * <hx-modal [open]="show()" title="New event" size="md" (closed)="show.set(false)">
 *   body…
 *   <ng-container footer> <button hx-btn>…</button> </ng-container>
 * </hx-modal>
 * Always over everything else. ESC and backdrop click emit (closed). Sizes: sm 400 · md 560 · lg 760 · xl 960.
 */
@Component({
  selector: 'hx-modal',
  imports: [TrPipe, ButtonComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (open()) {
      <dialog class="backdrop hx-fade-in" #top [attr.aria-label]="title()" (mousedown)="onBackdrop($event)" (cancel)="onCancel($event)">
        <div class="dlg hx-glass" [attr.data-size]="size()" #dlg tabindex="-1">
          @if (title()) {
            <header>
              <h2>{{ title() }}</h2>
              <button hx-btn variant="ghost" size="sm" icon="x" iconOnly  [attr.aria-label]="'Close' | tr" (click)="closed.emit()"></button>
            </header>
          }
          <div class="body"><ng-content /></div>
          <footer><ng-content select="[footer]" /></footer>
        </div>
      </dialog>
    }`,
  styles: [`
    /* A native dialog: it stands over the windows of the pages (hxk-dialog) too, which are in the browser's top layer. */
    .backdrop { position: fixed; inset: 0; width: 100%; height: 100%; max-width: none; max-height: none; margin: 0; border: 0; background: var(--overlay); color: var(--text); place-items: center; padding: 16px; }
    .backdrop[open] { display: grid; } .backdrop::backdrop { background: none; }
    .dlg { background: var(--surface-float, var(--surface)); border: 1px solid var(--border); border-radius: var(--radius-xl); box-shadow: var(--shadow-3);
           width: 100%; max-height: calc(100vh - 32px); display: flex; flex-direction: column; outline: none; }
    .dlg[data-size=sm] { max-width: 400px; } .dlg[data-size=md] { max-width: 560px; }
    .dlg[data-size=lg] { max-width: 760px; } .dlg[data-size=xl] { max-width: 960px; }
    header { display: flex; align-items: center; gap: 8px; padding: 16px 18px 6px 22px; }
    h2 { flex: 1; font-family: var(--font-serif); font-weight: 500; font-size: 19px; }
    .body { padding: 10px 22px 6px; overflow: auto; }
    footer { display: flex; justify-content: flex-end; gap: 8px; padding: 12px 18px 16px; }
    footer:empty { display: none; }
  `],
})
export class ModalComponent {
  open = input(false);
  title = input('');
  size = input<'sm' | 'md' | 'lg' | 'xl'>('md');
  dismissable = input(true);
  closed = output<void>();
  private dlg = viewChild<ElementRef<HTMLElement>>('dlg');
  private top = viewChild<ElementRef<HTMLDialogElement>>('top');

  constructor() {
    effect(() => {
      const d = this.top()?.nativeElement;
      if (d && !d.open) { d.showModal(); this.dlg()?.nativeElement.focus(); }
    });
  }

  /** ESC: the browser asks only the window on top. */
  onCancel(e: Event) {
    if (e.target !== e.currentTarget) return;
    e.preventDefault();
    if (this.dismissable()) this.closed.emit();
  }

  onBackdrop(e: MouseEvent) {
    if (this.dismissable() && e.target === e.currentTarget) this.closed.emit();
  }
}

// ── Popover ────────────────────────────────────────────────────────────────

export type Anchor = DOMRect | { x: number; y: number; width?: number; height?: number } | null;

/** Puts the box in the browser's top layer: no block around it can move it (a blurred one would) or cut it. */
function onTop(el: HTMLElement | undefined): void { if (el && !el.matches(':popover-open')) el.showPopover(); }

/**
 * Floating panel beside its button (an element's getBoundingClientRect()).
 * <hx-popover [open]="!!sel()" [anchor]="selRect()" (closed)="sel.set(null)" [width]="340">…</hx-popover>
 * Under the button or above it, never outside the window; closes on ESC / outside click / window resize.
 */
@Component({
  selector: 'hx-popover',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [],
  template: `
    @if (open() && anchor()) {
      <div class="pop hx-fade-in" #pop popover="manual" [style.left.px]="pos().x" [style.top.px]="pos().y" [style.width.px]="wide()"
           [style.max-height.px]="pos().maxHeight" (mousedown)="$event.stopPropagation()">
        <ng-content />
      </div>
    }`,
  styles: [`
    .pop { position: fixed; inset: auto; margin: 0; padding: 0; color: var(--text); background: var(--surface-float, var(--surface)); border: 1px solid var(--border);
           border-radius: var(--radius-lg); box-shadow: var(--shadow-3); overflow: auto;
           backdrop-filter: var(--glass, none); -webkit-backdrop-filter: var(--glass, none); }
  `],
})
export class PopoverComponent {
  open = input(false);
  anchor = input<Anchor>(null);
  width = input(320);
  closed = output<void>();
  private pop = viewChild<ElementRef<HTMLElement>>('pop');
  private measured = signal(240);

  readonly wide = computed(() => { this.anchor(); return Math.min(this.width(), window.innerWidth - 16); });
  readonly pos = computed(() => {
    const a = this.anchor();
    return a ? beside(a, this.wide(), this.measured()) : { x: 0, y: 0, maxHeight: 0 };
  });

  constructor() {
    effect(done => {
      const el = this.pop()?.nativeElement;
      if (!el) return;
      onTop(el);
      // What is inside may arrive later (a list being loaded): the place follows its real height.
      const seen = new ResizeObserver(() => this.measured.set(el.scrollHeight + 2));
      seen.observe(el);
      for (const c of el.children) seen.observe(c);
      done(() => seen.disconnect());
    });
  }

  @HostListener('document:mousedown')
  @HostListener('window:resize')
  onOutside() { if (this.open()) this.closed.emit(); }

  @HostListener('document:keydown.escape')
  onEsc() { if (this.open()) this.closed.emit(); }
}

// ── Dropdown menu ──────────────────────────────────────────────────────────

export interface MenuItem { id: string; label: string; icon?: string; danger?: boolean; disabled?: boolean; divider?: boolean; }

/**
 * <hx-menu [items]="items" (select)="onPick($event)">
 *   <button hx-btn variant="ghost" icon="more" iconOnly trigger></button>
 * </hx-menu>
 */
@Component({
  selector: 'hx-menu',
  imports: [IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <span class="trg" (mousedown)="wasOpen = openState()" (click)="toggle($event)"><ng-content select="[trigger]" /></span>
    @if (openState()) {
      <div class="menu hx-fade-in" #box popover="manual" role="menu" [style.left.px]="pos().x" [style.top.px]="pos().y" [style.max-height.px]="pos().maxHeight"
           (mousedown)="$event.stopPropagation()">
        @for (it of items(); track it.id) {
          @if (it.divider) { <div class="div"></div> }
          @else {
            <button type="button" role="menuitem" [disabled]="it.disabled" [class.danger]="it.danger" (click)="pick(it)">
              @if (it.icon) { <hx-icon [name]="it.icon" [size]="16" /> }
              <span>{{ it.label }}</span>
            </button>
          }
        }
      </div>
    }`,
  styles: [`
    :host { position: relative; display: inline-flex; }
    .trg { display: inline-flex; }
    .menu { position: fixed; inset: auto; margin: 0; min-width: 190px; max-width: calc(100vw - 16px); overflow: auto; padding: 5px; color: var(--text);
            background: var(--surface-float, var(--surface)); border: 1px solid var(--border); border-radius: var(--radius-md); box-shadow: var(--shadow-2);
            backdrop-filter: var(--glass, none); -webkit-backdrop-filter: var(--glass, none); }
    button { width: 100%; display: flex; align-items: center; gap: 9px; padding: 7px 9px; border-radius: var(--radius-sm);
             font-size: 13.5px; color: var(--text); text-align: left; }
    button:hover:not(:disabled) { background: var(--surface-2); }
    button:disabled { opacity: .45; cursor: default; }
    button.danger { color: var(--danger); }
    .div { height: 1px; background: var(--border); margin: 4px 2px; }
  `],
})
export class MenuComponent {
  items = input<MenuItem[]>([]);
  align = input<'left' | 'right'>('right');
  up = input(false);
  select = output<string>();
  openState = signal(false);
  private host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
  private box = viewChild<ElementRef<HTMLElement>>('box');
  readonly pos = signal({ x: 0, y: 0, maxHeight: 400 });

  constructor() {
    effect(() => {
      const el = this.box()?.nativeElement;
      if (!el) return;
      onTop(el);
      this.pos.set(beside(this.host.getBoundingClientRect(), el.offsetWidth, el.scrollHeight + 2, this.align(), this.up()));
    });
  }

  /** Open when the press started (the press itself closes every menu): a click on its own button closes it. */
  wasOpen = false;
  toggle(e: MouseEvent) { e.stopPropagation(); this.openState.set(e.detail ? !this.wasOpen : !this.openState()); this.wasOpen = false; }
  pick(it: MenuItem) { this.openState.set(false); this.select.emit(it.id); }

  @HostListener('document:mousedown')
  @HostListener('window:resize')
  @HostListener('document:keydown.escape')
  close() { this.openState.set(false); }
}

// ── Toasts ─────────────────────────────────────────────────────────────────

export interface Toast { id: number; text: string; tone: 'info' | 'success' | 'danger' | 'warning'; action?: { label: string; run: () => void }; }

/** inject(ToastService).show('Saved', 'success') — rendered by <hx-toast-host> (once, in the root of the app). */
@Injectable({ providedIn: 'root' })
export class ToastService {
  readonly toasts = signal<Toast[]>([]);
  private seq = 0;

  show(text: string, tone: Toast['tone'] = 'info', action?: Toast['action'], ms = 4500): void {
    const id = ++this.seq;
    this.toasts.update(t => [...t.filter(x => x.text !== text), { id, text, tone, action }].slice(-3));   // the same words twice = the last one
    setTimeout(() => this.dismiss(id), ms);
  }
  success(text: string) { this.show(text, 'success'); }
  error(text: string) { this.show(text, 'danger', undefined, 7000); }
  dismiss(id: number) { this.toasts.update(t => t.filter(x => x.id !== id)); }
}

@Component({
  selector: 'hx-toast-host',
  imports: [TrPipe, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @for (t of svc.toasts(); track t.id) {
      <div class="toast hx-fade-in" [attr.data-tone]="t.tone" role="status">
        <hx-icon [name]="t.tone === 'success' ? 'check' : t.tone === 'danger' ? 'alert' : 'info'" [size]="16" />
        <span class="txt">{{ t.text }}</span>
        @if (t.action) { <button class="act" (click)="t.action.run(); svc.dismiss(t.id)">{{ t.action.label }}</button> }
        <button class="x" (click)="svc.dismiss(t.id)"  [attr.aria-label]="'Close' | tr"><hx-icon name="x" [size]="14" /></button>
      </div>
    }`,
  styles: [`
    :host { position: fixed; inset: auto auto 18px 50%; transform: translateX(-50%); z-index: 1100; margin: 0; padding: 0; border: 0; background: none; overflow: visible; flex-direction: column; gap: 8px; align-items: center; pointer-events: none; }
    :host(:popover-open) { display: flex; }
    .toast { pointer-events: auto; display: flex; align-items: center; gap: 9px; min-width: 260px; max-width: min(520px, calc(100vw - 32px));
             padding: 9px 10px 9px 13px; border-radius: var(--radius-md); background: var(--text); color: var(--bg); box-shadow: var(--shadow-3); font-size: 13.5px; }
    .toast[data-tone=success] hx-icon { color: var(--success); }
    .toast[data-tone=danger] hx-icon { color: var(--danger); }
    .toast[data-tone=warning] hx-icon { color: var(--warning); }
    .txt { flex: 1; }
    .act { color: inherit; text-decoration: underline; text-underline-offset: 3px; font-weight: 600; font-size: 13px; padding: 2px 6px; }
    .x { color: inherit; opacity: .6; display: inline-flex; padding: 2px; }
    @media (max-width: 860px) { :host { bottom: calc(66px + env(safe-area-inset-bottom)); } }   /* above the tab bar */
  `],
})
export class ToastHostComponent {
  svc = inject(ToastService);
  constructor() {
    const el = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
    el.popover = 'manual';                                   // top layer: a word said while a window is open is read over it
    effect(() => {
      const any = this.svc.toasts().length > 0;
      if (el.matches(':popover-open')) el.hidePopover();
      if (any) el.showPopover();
    });
  }
}

// ── Confirm / choice dialog ────────────────────────────────────────────────

export interface ChoiceOption<T = string> { value: T; label: string; variant?: ButtonVariant; }
interface ChoiceRequest { title: string; message: string; options: ChoiceOption<unknown>[]; resolve: (v: unknown) => void; }

/**
 * const ok = await inject(DialogService).confirm('Cancel the rule?', 'It will not run any more.');
 * const which = await dialogs.choose('Move…', '', [{value:'one',label:'Only this one'},{value:'all',label:'The whole series'}]);
 * Resolves null on cancel. Rendered by <hx-dialog-host> (once, in the root of the app).
 */
@Injectable({ providedIn: 'root' })
export class DialogService {
  readonly current = signal<ChoiceRequest | null>(null);

  choose<T>(title: string, message: string, options: ChoiceOption<T>[]): Promise<T | null> {
    this.settle(null);                                // one question at a time: the one before counts as not answered
    return new Promise(resolve => this.current.set({ title, message, options, resolve: resolve as (v: unknown) => void }));
  }

  async confirm(title: string, message = '', confirmLabel = tr('Confirm'), danger = false): Promise<boolean> {
    const r = await this.choose(title, message, [
      { value: 'no', label: tr('Cancel'), variant: 'ghost' },
      { value: 'yes', label: confirmLabel, variant: danger ? 'danger' : 'primary' },
    ]);
    return r === 'yes';
  }

  settle(value: unknown) {
    const c = this.current();
    this.current.set(null);
    c?.resolve(value);
  }
}

@Component({
  selector: 'hx-dialog-host',
  imports: [ModalComponent, ButtonComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (svc.current(); as c) {
      <hx-modal [open]="true" [title]="c.title" size="sm" (closed)="svc.settle(null)">
        @if (c.message) { <p class="msg">{{ c.message }}</p> }
        <ng-container footer>
          @for (o of c.options; track $index) {
            <button hx-btn [variant]="o.variant || 'secondary'" (click)="svc.settle(o.value)">{{ o.label }}</button>
          }
        </ng-container>
      </hx-modal>
    }`,
  styles: [`.msg { color: var(--text-2); font-size: 14px; padding-bottom: 6px; }`],
})
export class DialogHostComponent { svc = inject(DialogService); }
