import { ChangeDetectionStrategy, Component, ElementRef, OnDestroy, computed, effect, inject, input, signal, untracked, viewChild } from '@angular/core';
import { IconComponent, SpinnerComponent } from '../../ui';
import { PluginsService } from './plugins.service';
import { TrPipe } from '../../core/i18n';
import { NotNowComponent } from './not-now.component';
import { PageFacts } from './page-facts';

/**
 * Mounts one plugin custom element (page or widget): loads the module bundle, creates `<element>`, sets
 * `el.host` (SDK host API) and `el.ctx`. Module offline / bundle missing → a quiet state, never an error page.
 */
@Component({
  selector: 'hx-plugin-outlet',
  imports: [TrPipe, IconComponent, SpinnerComponent, NotNowComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @switch (state()) {
      @case ('loading') { <div class="st"><hx-spinner [size]="18" /></div> }
      @case ('missing') { <hx-not-now [keeps]="keeps()" (again)="mount(true)" /> }
    }
    @if (state() === 'ready' && facts.nothing()) {
      <div class="st"><hx-icon name="offline" [size]="20" /><b>{{ "You are offline" | tr }}</b><span>{{ "I have no copy of this here yet: I take it as soon as you are connected." | tr }}</span>
        <button class="retry" (click)="again()">{{ "Try again" | tr }}</button></div>
    }
    <div #slot class="slot" [hidden]="state() !== 'ready' || facts.nothing()"></div>`,
  styles: [`
    :host { display: flex; flex-direction: column; min-height: 0; flex: 1; }
    .slot { display: flex; flex-direction: column; flex: 1; min-height: 0; }
    .slot[hidden] { display: none; }
    .slot > * { flex: 1; min-height: 0; }
    .st { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; color: var(--text-3);
          font-size: 13px; text-align: center; padding: 16px; min-height: 80px; }
    .st b { color: var(--text); font-size: 15px; }
    .retry { color: var(--accent); font-weight: 500; font-size: 12.5px; }
  `],
})
export class PluginOutletComponent implements OnDestroy {
  private plugins = inject(PluginsService);
  module = input.required<string>();
  element = input.required<string>();
  ctx = input<object>({});

  readonly state = signal<'loading' | 'ready' | 'missing'>('loading');
  readonly keeps = computed(() => !!this.plugins.bundles().get(this.module())?.offline);
  private slot = viewChild.required<ElementRef<HTMLElement>>('slot');
  private el: (HTMLElement & { host?: object; ctx?: object }) | null = null;
  private mounted = '';
  /** What the element could read: a page without network says of when its data is, and never that there is none. */
  readonly facts = new PageFacts();
  private params = '';

  constructor() {
    effect(() => {
      const key = `${this.module()}|${this.element()}`;
      this.plugins.bundles();                      // re-run when the catalog (versions, online) changes
      untracked(() => { if (key !== this.mounted || this.state() !== 'ready') void this.mount(); });
    });
    effect(() => {
      const ctx = this.ctx();
      untracked(() => {
        const params = JSON.stringify((ctx as { params?: object }).params ?? {});
        if (params !== this.params) { this.params = params; this.facts.clear(); }
        if (this.el) this.el.ctx = ctx;
      });
    });
  }

  async mount(force = false): Promise<void> {
    const module = this.module(), element = this.element();
    if (!this.plugins.catalog()) { this.state.set('loading'); return; }
    if (!customElements.get(element)) {
      if (this.state() !== 'missing') this.state.set('loading');            // a module that is off opens too, with what this device kept of it
      if (force) await this.plugins.refreshCatalog(true);
      const ok = await this.plugins.loadBundle(module);
      if (module !== this.module() || element !== this.element()) return;   // another page was opened meanwhile: it draws itself
      if (!ok || !customElements.get(element)) {
        this.state.set('missing');
        return;
      }
    }
    if (this.mounted === `${module}|${element}` && this.el) { this.state.set('ready'); return; }
    this.slot().nativeElement.replaceChildren();
    const el = document.createElement(element) as HTMLElement & { host?: object; ctx?: object };
    this.facts.clear();
    el.host = this.plugins.host(module, this.facts);
    el.ctx = this.ctx();
    this.slot().nativeElement.appendChild(el);
    this.el = el;
    this.mounted = `${module}|${element}`;
    this.state.set('ready');
  }

  again(): void { (this.el?.host as { readAgain?: () => void } | undefined)?.readAgain?.(); }

  ngOnDestroy(): void { this.el?.remove(); this.el = null; }
}
