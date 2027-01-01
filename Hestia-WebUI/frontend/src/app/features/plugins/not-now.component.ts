import { ChangeDetectionStrategy, Component, DestroyRef, effect, inject, input, output, untracked } from '@angular/core';
import { ConnectionService } from '../../services/connection.service';
import { IconComponent } from '../../ui';
import { TrPipe } from '../../core/i18n';

/**
 * <hx-not-now> — a part of a module that cannot be drawn now, with the reason (docs/work/2026-12-31-faults-of-1-2-0):
 * without network whether this device will have a copy; with it, the part is off. It asks again by itself (`again`)
 * when the network is back and every 15 s, so nobody has to keep pressing.
 */
@Component({
  selector: 'hx-not-now',
  imports: [TrPipe, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (!connection.online()) {
      <hx-icon name="offline" [size]="20" /><b>{{ "You are offline" | tr }}</b>
      @if (keeps()) { <span>{{ "I have no copy of this here yet: I take it as soon as you are connected." | tr }}</span> }
      @else { <span>{{ "This page needs the network: nothing of it stays on this device." | tr }}</span> }
    } @else {
      <hx-icon name="alert" [size]="20" /><span>{{ "This part of {assistant} is starting, or it stopped." | tr }} {{ "I keep trying by myself." | tr }}</span>
    }
    <button (click)="again.emit()">{{ "Try again" | tr }}</button>`,
  styles: [`
    :host { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; color: var(--text-3);
            font-size: 13px; text-align: center; padding: 16px; min-height: 80px; }
    b { color: var(--text); font-size: 15px; }
    button { color: var(--accent); font-weight: 500; font-size: 12.5px; }
  `],
})
export class NotNowComponent {
  readonly connection = inject(ConnectionService);
  /** The module lets a device keep something of its pages. */
  keeps = input(false);
  readonly again = output<void>();

  constructor() {
    let was = this.connection.online();
    effect(() => {
      const online = this.connection.online();
      untracked(() => { if (online && !was) this.again.emit(); was = online; });
    });
    const t = setInterval(() => { if (this.connection.online() && !document.hidden) this.again.emit(); }, 15_000);
    inject(DestroyRef).onDestroy(() => clearInterval(t));
  }
}
