import { ChangeDetectionStrategy, Component, HostListener, inject, viewChild } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { toSignal } from '@angular/core/rxjs-interop';
import { map } from 'rxjs';
import { UI } from '../../ui';
import { TrPipe } from '../../core/i18n';
import { ConnectionsComponent } from './connections.component';

/**
 * «Connections» — every account, device and program at home that Hestia links, from every module, with the same
 * card (Marko 2026-11-19: one way to link, like plugins; `.env` only for secrets). Replaces
 * Hecate's «Devices» page. `?open=<module>.<id>` opens one card (Ctrl+K, a setting's «Edit in Connections»).
 */
@Component({
  selector: 'app-connections-page',
  imports: [TrPipe, RouterLink, ...UI, ConnectionsComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <hx-page-header [title]="'Connections' | tr" [subtitle]="'Accounts, devices and programs at home that {assistant} uses: link them and test them here' | tr" />
    <div class="body"><div class="wrap">
      <nav class="first"><a hx-btn variant="primary" icon="host" routerLink="/computers/link">{{ "Link a computer" | tr }}</a><a hx-btn variant="primary" icon="phone" routerLink="/connection">{{ "Put {assistant} on the phone" | tr }}</a></nav>
      <hx-connections [open]="open()" [start]="start()" [back]="back()" (started)="begun()" /></div></div>`,
  styles: [`
    :host { display: flex; flex-direction: column; min-height: 0; flex: 1; }
    .body { padding: 6px var(--page-pad, 20px) var(--foot-inset, 24px); overflow: auto; }
    .wrap { max-width: 760px; } .first { display: flex; flex-wrap: wrap; gap: 10px; margin: 4px 0 14px; }
  `],
})
export class ConnectionsPageComponent {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private list = viewChild(ConnectionsComponent);
  readonly open = toSignal(this.route.queryParamMap.pipe(map(q => q.get('open') ?? '')), { initialValue: '' });

  /** `&start=1` (the button of a notice): the sign-in of that card begins at once, one time. */
  readonly start = toSignal(this.route.queryParamMap.pipe(map(q => q.has('start'))), { initialValue: false });

  /** `&back=…`: the owner comes back from the provider's page (phone-app/google.js), with its answer. */
  readonly back = toSignal(this.route.queryParamMap.pipe(map(q => q.get('back') ?? '')), { initialValue: '' });

  /** Out of the address, or going back to this page would begin it again. */
  begun(): void { void this.router.navigate([], { queryParams: { start: null, back: null }, queryParamsHandling: 'merge', replaceUrl: true }); }

  @HostListener('document:visibilitychange')
  onVisible(): void { if (document.visibilityState === 'visible') this.list()?.reload(); }
}
