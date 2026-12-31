import { ChangeDetectionStrategy, Component, computed, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { UI, ToastService } from '../../ui';
import { tr, TrPipe } from '../../core/i18n';
import { AuthService } from '../../services/auth.service';
import { DevicesService, DevicesState, WaitingDevice, deviceError } from '../../services/devices.service';

/** A device that asks to enter: its number, which one it is, yes or no. The same in «Devices and access» and in the
 *  window that opens on every page (`DeviceRequestsComponent`). */
@Component({
  selector: 'app-device-request',
  imports: [TrPipe, FormsModule, ...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @let r = w();
    <div class="top"><hx-icon [name]="r.kind === 'phone' ? 'phone' : r.kind === 'tablet' ? 'tablet' : 'laptop'" [size]="22" tone="warning" /><div class="main"><b>{{ r.name || ('New device' | tr) }}</b>
      <span class="sub">{{ r.home ? ('It asks to enter, at home' | tr) : ('It asks to enter, from outside home' | tr) }}</span></div></div>
    <p>{{ "Do you see the same number on that device?" | tr }}</p>
    <div class="number">{{ r.number }}</div>
    <form (ngSubmit)="approve()">
      @if (r.can_be.length) {
        <label class="which"><span>{{ "Which device is it?" | tr }}</span>
          <select class="hx-input" name="same" [ngModel]="same()" (ngModelChange)="picked.set($event)">
            <option value="">{{ "A new one" | tr }}</option>
            @for (d of r.can_be; track d.id) { <option [value]="d.id">{{ d.blocked ? ('{0} (blocked: it can enter again)' | tr: d.name) : d.name }}</option> }
          </select></label>
      }
      @if (needsCode()) { <p class="sub">{{ "Then it asks for the code of your authenticator app: write it there." | tr }}</p> }
      @if (error()) { <p class="bad" role="alert">{{ error() }}</p> }
      <div class="acts"><button hx-btn variant="danger" type="button" [disabled]="busy()" (click)="refuse()">{{ "No, refuse" | tr }}</button>
        <button hx-btn variant="primary" icon="check" type="submit" [loading]="busy()">{{ "Yes, it is mine" | tr }}</button></div>
    </form>`,
  styles: [`
    :host { display: block; padding: 14px; } .top { display: flex; align-items: center; gap: 12px; } .main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
    b { font-weight: 600; font-size: 14.5px; } .sub { font-size: 13px; color: var(--text-3); } p { text-align: center; color: var(--text-2); margin: 10px 0 0; }
    .number { font: 700 44px/1.2 var(--font-mono); letter-spacing: 8px; text-align: center; }
    .which { display: flex; gap: 10px; align-items: center; justify-content: center; flex-wrap: wrap; padding-top: 6px; font-size: 13.5px; color: var(--text-2); } .which .hx-input { width: auto; max-width: 100%; }
    .acts { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; justify-content: flex-end; } .bad { color: var(--danger); font-size: 13px; }
  `],
})
export class DeviceRequestComponent {
  w = input.required<WaitingDevice>();
  state = input.required<DevicesState>();
  /** Answered here: the list has to be read again. */
  answered = output<void>();
  private api = inject(DevicesService);
  private auth = inject(AuthService);
  private toasts = inject(ToastService);
  picked = signal<string | null>(null);
  busy = signal(false);
  error = signal('');
  /** What the owner picked; before that the device it says it was, or at home the one with its same name. */
  same = computed(() => {
    const w = this.w(), was = w.can_be.find(d => d.id === w.was) ?? (w.home ? w.can_be.find(d => d.name === w.name) : undefined);
    return this.picked() ?? was?.id ?? '';
  });
  needsCode = computed(() => this.state().authenticator && (this.w().needs_code || !!this.w().can_be.find(d => d.id === this.same())?.blocked));

  private async run(what: () => Promise<unknown>, done: string) {
    this.busy.set(true);
    this.error.set('');
    try { await what(); this.toasts.success(done); this.answered.emit(); }
    catch (e: any) { this.error.set(deviceError(e)); if (e?.status === 404) this.answered.emit(); }
    finally { this.busy.set(false); }
  }
  approve() {
    return this.run(async () => {
      // The first approval closes the house: this device enters first, or it would find itself outside.
      if (!this.state().closed) this.auth.recognised((await this.api.post<{ token: string }>('first', this.api.here())).token);
      await this.api.post(`waiting/${this.w().id}/approve`, { same: this.same() });
    }, tr('Approved: it can enter.'));
  }
  refuse() { return this.run(() => this.api.post(`waiting/${this.w().id}/refuse`), tr('Refused.')); }
}
