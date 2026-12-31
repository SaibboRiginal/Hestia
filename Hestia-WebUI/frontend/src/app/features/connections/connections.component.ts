import { ChangeDetectionStrategy, Component, ElementRef, OnDestroy, computed, effect, inject, input, output, signal, untracked, viewChild } from '@angular/core';
import { SpinnerComponent } from '../../ui';
import { NotNowComponent } from '../plugins/not-now.component';
import { PluginsService } from '../plugins/plugins.service';
import { ConnectionService } from '../../services/connection.service';
import { TrPipe } from '../../core/i18n';

type ConnectionsElement = HTMLElement & { sources?: unknown[]; place?: string; open?: string; start?: boolean; back?: string; load?: () => Promise<void> };

/**
 * <hx-connections> — every external service of every module (catalog type «connection», hestia_common.connections)
 * drawn by ONE kit element, `<hxk-connections>` of the plugin SDK, with each module's own host (its API through the
 * WebUI proxy). Used by the «Connections» page and by the guided setup («Your services», `place="setup"`).
 * Dossier docs/work/2026-11-19-unified-connections.
 */
@Component({
  selector: 'hx-connections',
  imports: [TrPipe, SpinnerComponent, NotNowComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (!connection.online()) { <hx-not-now (again)="connection.look()" /> } @else { @switch (state()) {
      @case ('loading') { <div class="st"><hx-spinner [size]="18" /></div> }
      @case ('error') { <hx-not-now (again)="mount()" /> }
      @case ('empty') { <div class="st"><span>{{ "No service to link yet." | tr }}</span></div> }
    } }
    <div #slot [hidden]="state() !== 'ready' || !connection.online()"></div>`,
  styles: [`
    :host { display: block; }
    .st { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; color: var(--text-3);
          font-size: 13px; text-align: center; padding: 16px; min-height: 80px; }
  `],
})
export class ConnectionsComponent implements OnDestroy {
  private plugins = inject(PluginsService);
  readonly connection = inject(ConnectionService);
  /** «setup»: only the services offered in the guided setup. */
  place = input<string>('');
  /** `<module>.<id>` of the card to open. */
  open = input<string>('');

  /** Begin the sign-in of the open card at once. */
  start = input(false);
  /** What the provider's sign-in page answered, for the open card. */
  back = input('');
  /** `start` or `back` was handed over: out of the address. */
  started = output<void>();

  readonly state = signal<'loading' | 'ready' | 'error' | 'empty'>('loading');
  private slot = viewChild.required<ElementRef<HTMLElement>>('slot');
  private el: ConnectionsElement | null = null;
  private readonly modules = computed(() => {
    const seen = new Map<string, string>();
    for (const c of this.plugins.connections()) if (!seen.has(c.module)) seen.set(c.module, c.source);
    return [...seen.entries()];
  }, { equal: (a, b) => JSON.stringify(a) === JSON.stringify(b) });   // the catalog comes back every minute: the same list is no news

  constructor() {
    effect(() => {
      const mods = this.modules();
      const place = this.place(), open = this.open();
      this.start(); this.back();
      untracked(() => void this.mount(mods, place, open));
    });
  }

  async mount(mods = this.modules(), place = this.place(), open = this.open()): Promise<void> {
    if (!this.plugins.catalog()) { this.state.set('loading'); return; }
    if (!mods.length) { this.state.set('empty'); return; }
    if (!customElements.get('hxk-connections') && !(await this.plugins.loadSdk())) { this.state.set('error'); return; }
    if (!this.el) {
      this.el = document.createElement('hxk-connections') as ConnectionsElement;
      this.slot().nativeElement.appendChild(this.el);
    }
    this.el.place = place;
    if (open) this.el.open = open;
    if (open && this.back()) { this.el.back = this.back(); this.started.emit(); }
    else if (open && this.start()) { this.el.start = true; this.started.emit(); }
    this.el.sources = mods.map(([module, path]) => ({ module, path, host: this.plugins.host(module) }));
    this.state.set('ready');
    if (open) setTimeout(() => this.el?.shadowRoot?.getElementById(open)?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 400);
  }

  /** Re-read every module (the page calls it when it comes back in view). */
  reload(): void { void this.el?.load?.(); }

  ngOnDestroy(): void { this.el?.remove(); this.el = null; }
}
