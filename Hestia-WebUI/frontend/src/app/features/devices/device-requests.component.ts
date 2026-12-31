import { ChangeDetectionStrategy, Component, DestroyRef, computed, effect, inject, signal, untracked } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { UI } from '../../ui';
import { TrPipe } from '../../core/i18n';
import { SignalRService } from '../../services/signalr.service';
import { DevicesService, DevicesState } from '../../services/devices.service';
import { DeviceRequestComponent } from './device-request.component';

/** On every open page: a device asks to enter, the window opens at once, answered from there. Closed with the cross, the
 *  request stays in «Devices and access» until it expires. */
@Component({
  selector: 'app-device-requests',
  imports: [TrPipe, DeviceRequestComponent, ...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <hx-modal [open]="!!first()" [title]="'A new device asks to enter' | tr" size="sm" (closed)="later()">
      @if (first(); as w) { <app-device-request [w]="w" [state]="state()!" (answered)="load()" /> }
    </hx-modal>`,
})
export class DeviceRequestsComponent {
  private api = inject(DevicesService);
  private signalR = inject(SignalRService);
  private router = inject(Router);
  state = signal<DevicesState | null>(null);
  private put = signal<string[]>([]);
  private page = signal(this.router.url);
  first = computed(() => {
    const s = this.state();
    if (!s || this.page().startsWith('/devices')) return null;      // the page has them already
    return s.waiting.find(w => !this.put().includes(w.id)) ?? null;
  });

  constructor() {
    this.signalR.devices$.pipe(takeUntilDestroyed()).subscribe(() => void this.load());
    this.router.events.pipe(takeUntilDestroyed()).subscribe(e => { if (e instanceof NavigationEnd) this.page.set(e.urlAfterRedirects); });
    // One that asked before this page was open, or while it had no line.
    effect(() => { if (this.signalR.connectionState() === 'connected') untracked(() => void this.load()); });
    const timer = setInterval(() => { if (this.first() && !document.hidden) void this.load(); }, 5000);     // expired meanwhile
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }
  async load() { try { this.state.set(await this.api.state()); } catch { /* next time */ } }
  later() { const w = this.first(); if (w) this.put.update(l => [...l, w.id]); }
}
