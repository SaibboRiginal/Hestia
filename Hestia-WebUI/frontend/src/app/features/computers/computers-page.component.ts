import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { UI, DialogService, ToastService } from '../../ui';
import { TunnelState, setupError } from '../setup/setup.api';
import { Device, DevicesService } from '../../services/devices.service';
import { currentLanguage, tr, TrPipe } from '../../core/i18n';
import { ComputerNode, ComputersState, HERE, homeName, jobsOf, stateOf } from './computers';

/**
 * «Computers and phones» (docs/work/2027-01-01-everything-from-the-page §3.3): who helps the assistant and where she is
 * opened, each group with what it is for and its button. Browser → WebUI → Hub → Hephaestus /api/setup/machines*
 * (→ Hub /api/nodes, Oracle /api/llm/setup/machine); the devices are the WebUI's own.
 */
@Component({
  selector: 'app-computers-page',
  imports: [TrPipe, RouterLink, ...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <hx-page-header [title]="'Computers and phones' | tr" [subtitle]="lives()" />
    <div class="body">
      @if (error()) {
        <hx-empty icon="offline" [title]="'I can\\'t read the computers' | tr">{{ error() }}</hx-empty>
      } @else if (!state()) {
        <div class="center"><hx-spinner /></div>
      } @else {
        <div class="two">
          <section class="hx-card group">
            <span class="mark"><hx-icon name="laptop" [size]="22" tone="info" /></span>
            <h2>{{ "Who helps {assistant}" | tr }}</h2>
            <p>{{ "A computer of yours reads for her the sites that do not answer her, and can lend its graphics card for voice and models." | tr }}</p>
            <ul>
              @for (n of state()!.nodes; track n.id) {
                <li>
                  <hx-icon name="laptop" [size]="19" [tone]="n.online ? 'success' : 'muted'" />
                  <div class="main"><b>{{ n.name }}</b><span>{{ about(n) }}</span></div>
                  <hx-badge [tone]="at(n) === 'on' ? 'success' : at(n) === 'starting' ? 'info' : 'neutral'">{{ at(n) === 'on' ? ('f::On' | tr) : at(n) === 'starting' ? ('Starting' | tr) : ('Off' | tr) }}</hx-badge>
                  <div class="acts">
                    @if (state()!.brain_on === n.address) {
                      <button hx-btn size="sm" variant="ghost" icon="brain" [loading]="busy() === 'brain:'" (click)="brain('', '')">{{ "Bring the models back here" | tr }}</button>
                    } @else if (hasCard(n)) {
                      <button hx-btn size="sm" variant="ghost" icon="brain" [loading]="busy() === 'brain:' + n.address" (click)="brain(n.address, n.name)">{{ "Use its graphics card" | tr }}</button>
                    }
                    <button hx-btn size="sm" variant="ghost" icon="x" [loading]="busy() === 'revoke:' + n.id" (click)="revoke(n)">{{ "Unlink" | tr }}</button>
                  </div>
                </li>
              } @empty { <li class="none">{{ "Nobody yet: {assistant} does everything by herself." | tr }}</li> }
            </ul>
            <a hx-btn variant="primary" size="lg" block icon="link" routerLink="/computers/link">{{ "Link a computer" | tr }}</a>
          </section>

          <section class="hx-card group">
            <span class="mark open"><hx-icon name="phone" [size]="22" tone="accent" /></span>
            <h2>{{ "Where you open {assistant}" | tr }}</h2>
            <p>{{ "On phone and tablet she is an app: it opens also without network." | tr }}</p>
            <ul>
              @for (d of opened(); track d.id) {
                <li>
                  <hx-icon [name]="d.kind === 'computer' ? 'laptop' : 'phone'" [size]="19" [tone]="d.online ? 'success' : 'muted'" />
                  <div class="main"><b>{{ d.name }}</b><span>{{ when(d) }}</span></div>
                  @if (d.online) { <hx-badge tone="success">{{ "Open now" | tr }}</hx-badge> }
                </li>
              }
              <li>
                <hx-icon name="cloud" [size]="19" [tone]="tunnel()?.on ? 'success' : 'muted'" />
                <div class="main"><b>{{ "From outside home" | tr }}</b>
                  <span>@if (tunnel()?.on && tunnel()!.url) { <a [href]="tunnel()!.url" target="_blank" rel="noopener">{{ tunnel()!.url }}</a> {{ "· always asks for access; changes at every restart" | tr }}
                  } @else if (tunnel()?.on) { {{ "The address appears shortly." | tr }}
                  } @else { {{ "A secure address (Cloudflare, free) to open {assistant} from your phone when you are out." | tr }} }</span></div>
                <button hx-btn size="sm" variant="ghost" [icon]="tunnel()?.on ? 'x' : 'cloud'" [loading]="busy() === 'tunnel'" (click)="switchTunnel(!tunnel()?.on)">{{ tunnel()?.on ? ('Turn off' | tr) : ('Turn on' | tr) }}</button>
              </li>
            </ul>
            <a class="more" routerLink="/devices">{{ "Who can enter, and how" | tr }}</a>
            <a hx-btn variant="primary" size="lg" block icon="phone" routerLink="/connection">{{ "Put {assistant} on the phone" | tr }}</a>
          </section>
        </div>
      }
    </div>`,
  styles: [`
    :host { display: flex; flex-direction: column; flex: 1; min-height: 0; }
    .body { flex: 1; overflow: auto; padding: 18px 24px var(--foot-inset, 32px); }
    .center { display: grid; place-items: center; padding: 40px; }
    .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(360px, 100%), 1fr)); gap: 16px; max-width: 1080px; }
    .group { padding: 20px; display: flex; flex-direction: column; gap: 10px; min-width: 0; }
    .mark { width: 44px; height: 44px; border-radius: var(--radius-md); display: grid; place-items: center; background: var(--info-soft); } .open { background: var(--accent-soft); }
    h2 { font-size: 18px; font-weight: 600; } .group > p { color: var(--text-2); font-size: 13.5px; text-wrap: pretty; }
    ul { list-style: none; margin: 4px 0; padding: 0; display: flex; flex-direction: column; flex: 1; }
    li { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; padding: 11px 0; border-top: 1px solid var(--border); } li:first-child { border-top: 0; }
    .main { flex: 1; min-width: 150px; display: flex; flex-direction: column; gap: 2px; } b { font-weight: 600; font-size: 14px; overflow-wrap: anywhere; } .main span, .none { font-size: 12.5px; color: var(--text-3); overflow-wrap: anywhere; }
    .acts { width: 100%; display: flex; gap: 4px; flex-wrap: wrap; padding-left: 22px; } .main a, .more { color: var(--accent); font-size: 13px; }
    @media (max-width: 720px) { .body { padding: 14px 12px var(--foot-inset, 28px); } }
  `],
})
export class ComputersPageComponent {
  private http = inject(HttpClient);
  private devices = inject(DevicesService);
  private dialogs = inject(DialogService);
  private toasts = inject(ToastService);
  state = signal<ComputersState | null>(null);
  error = signal('');
  busy = signal('');
  tunnel = signal<TunnelState | null>(null);
  opened = signal<Device[]>([]);
  private me = signal('');
  private here = localStorage.getItem(HERE) || '';
  lives = computed(() => this.state() ? homeName(this.state()!.this.hardware) : '');

  constructor() {
    void this.load();
    const timer = setInterval(() => { if (!document.hidden) void this.load(); }, 10_000);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  async load() {
    try {
      const s = await firstValueFrom(this.http.get<ComputersState>('/api/webui/setup/machines'));
      this.state.set({ ...s, nodes: s.nodes || [] });
      this.error.set('');
      this.http.get<TunnelState>('/api/webui/setup/tunnel').subscribe({ next: t => this.tunnel.set(t), error: () => undefined });
      const d = await this.devices.state();
      this.me.set(d.me);
      this.opened.set(d.devices.filter(x => !x.blocked).sort((a, b) => Number(b.online) - Number(a.online)).slice(0, 6));
    } catch (e: any) {
      if (!this.state()) this.error.set(setupError(e));
    }
  }

  readonly at = stateOf;
  hasCard(n: ComputerNode): boolean { return n.modules.some(m => m.online && m.name !== 'atlas'); }

  about(n: ComputerNode): string {
    const line = this.at(n) === 'starting' ? tr('Just linked: it is switching on') : this.at(n) === 'off' ? tr('When it is on again it helps by itself') : jobsOf(n);
    const card = this.state()?.brain_on === n.address ? `${line} · ${tr('its graphics card runs the models')}` : line;
    return n.id === this.here ? `${tr('You are using it')} · ${card}` : card;
  }

  when(d: Device): string {
    if (d.id === this.me()) return tr('You are using it');
    const last = d.visits[0];
    if (!last) return d.client;
    const at = new Date(last.until || last.at).toLocaleString(currentLanguage(), { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
    return `${last.home ? tr('at home') : tr('from outside')} · ${d.online ? tr('now') : at}`;
  }

  async brain(address: string, name: string) {
    this.busy.set('brain:' + address);
    try {
      const r = await firstValueFrom(this.http.post<{ detail?: string }>('/api/webui/setup/machines/brain', { address, name }));
      this.toasts.success(r.detail || tr('Done.'));
    } catch (e: any) {
      this.toasts.error(setupError(e));
    } finally {
      this.busy.set('');
    }
    await this.load();
  }

  async switchTunnel(on: boolean) {
    if (on && !await this.dialogs.confirm(tr('Open {assistant} from outside home?'),
      tr('{assistant} will have an address on the internet. From there it always asks for access; you can turn it off whenever you want.'), tr('Turn on'))) return;
    this.busy.set('tunnel');
    try {
      const t = await firstValueFrom(this.http.post<TunnelState>('/api/webui/setup/tunnel', { on }));
      this.tunnel.set(t);
      if (t.detail) this.toasts.success(t.detail);
    } catch (e: any) {
      this.toasts.error(setupError(e));
    } finally {
      this.busy.set('');
    }
  }

  async revoke(n: ComputerNode) {
    const using = this.state()?.brain_on === n.address;
    const text = using
      ? tr('Its models stop: {assistant} uses the others. To link it again a new code is needed.')
      : tr('It stops working for {assistant}. To link it again a new code is needed.');
    if (!await this.dialogs.confirm(tr("Unlink {0}?", n.name), text, tr('Unlink'), true)) return;
    this.busy.set('revoke:' + n.id);
    try {
      if (using) await firstValueFrom(this.http.post('/api/webui/setup/machines/brain', { address: '', name: '' }));
      await firstValueFrom(this.http.post('/api/webui/setup/machines/revoke', { id: n.id }));
      this.toasts.success(tr("{0} is unlinked.", n.name));
    } catch (e: any) {
      this.toasts.error(setupError(e));
    } finally {
      this.busy.set('');
    }
    await this.load();
  }
}
