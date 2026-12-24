import { ChangeDetectionStrategy, Component, ElementRef, OnDestroy, effect, inject, input, output, signal, untracked, viewChild } from '@angular/core';
import { IconComponent, SpinnerComponent } from '../../ui';
import { PluginsService } from '../plugins/plugins.service';
import { TrPipe } from '../../core/i18n';

/** What the model is for: the brain (Oracle's search) or the voice (Echo's). */
export type ModelUse = 'chat' | 'embedding' | 'listen' | 'voice';
/** A program a model can be downloaded with (``url`` only when it is not a provider yet). */
export interface ModelTarget { provider: string; label: string; url?: string; }
export interface ModelPick { provider: string; model: string; }
type ModelsElement = HTMLElement & { host?: object; use?: string; targets?: ModelTarget[]; query?: string; box?: boolean; chosen?: string };

/**
 * <hx-models> — any local model, searched and downloaded where it is chosen: the kit element `<hxk-models>` of the
 * plugin SDK (the same one of Brain → Models and Voice → Engines) with its module's host, inside the guided setup.
 * Dossier docs/work/2026-12-24-any-local-model.
 */
@Component({
  selector: 'hx-models',
  imports: [TrPipe, IconComponent, SpinnerComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @switch (state()) {
      @case ('loading') { <div class="st"><hx-spinner [size]="18" /></div> }
      @case ('error') { <div class="st"><hx-icon name="alert" [size]="20" /><span>{{ "Not available at the moment" | tr }}</span>
        <button class="retry" (click)="mount()">{{ "Try again" | tr }}</button></div> }
    }
    <div #slot [hidden]="state() !== 'ready'"></div>`,
  styles: [`
    :host { display: block; }
    .st { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; color: var(--text-3);
          font-size: 13px; text-align: center; padding: 16px; min-height: 80px; }
    .retry { color: var(--accent); font-weight: 500; font-size: 12.5px; }
  `],
})
export class ModelsComponent implements OnDestroy {
  private plugins = inject(PluginsService);
  use = input<ModelUse>('chat');
  targets = input<ModelTarget[]>([]);
  /** The text of the list's own search box; ``box``: the element draws its own (no list above it). */
  query = input<string>('');
  box = input<boolean>(false);
  /** «program|model» in use. */
  chosen = input<string>('');
  picked = output<ModelPick>();
  done = output<ModelPick>();
  dropped = output<ModelPick>();

  readonly state = signal<'loading' | 'ready' | 'error'>('loading');
  private slot = viewChild.required<ElementRef<HTMLElement>>('slot');
  private el: ModelsElement | null = null;

  constructor() {
    effect(() => {
      const ready = !!this.plugins.catalog();
      untracked(() => { if (ready && !this.el) void this.mount(); });
    });
    effect(() => {
      const values = this.values();
      untracked(() => { if (this.el) Object.assign(this.el, values); });
    });
  }

  private values() {
    return { use: this.use(), targets: this.targets(), query: this.query(), box: this.box(), chosen: this.chosen() };
  }

  async mount(): Promise<void> {
    if (!customElements.get('hxk-models') && !(await this.plugins.loadSdk())) { this.state.set('error'); return; }
    if (this.el) return;
    const el = document.createElement('hxk-models') as ModelsElement;
    Object.assign(el, this.values(), { host: this.plugins.host(['listen', 'voice'].includes(this.use()) ? 'echo' : 'oracle') });
    el.addEventListener('pick', e => this.picked.emit((e as CustomEvent<ModelPick>).detail));
    el.addEventListener('done', e => this.done.emit((e as CustomEvent<ModelPick>).detail));
    el.addEventListener('dropped', e => this.dropped.emit((e as CustomEvent<ModelPick>).detail));
    this.slot().nativeElement.appendChild(el);
    this.el = el;
    this.state.set('ready');
  }

  ngOnDestroy(): void { this.el?.remove(); this.el = null; }
}
