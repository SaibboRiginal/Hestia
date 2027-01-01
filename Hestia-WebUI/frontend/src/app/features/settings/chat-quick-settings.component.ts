import { ChangeDetectionStrategy, Component, inject, output, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SettingLinkComponent, SpinnerComponent, ToastService } from '../../ui';
import { CentralSettingsApi, SettingItem, apiError } from './central-settings.api';
import { SettingControlComponent } from './setting-control.component';
import { tr, TrPipe } from '../../core/i18n';

const KEYS = ['oracle.chat.tone', 'oracle.chat.instructions'];

/**
 * <hx-chat-quick-settings /> — in the side panel of the chat: personal settings for THIS conversation
 * (Themis scope session). Defaults stay in Settings → Personal; "As default" drops
 * the override so the conversation follows the defaults again.
 */
@Component({
  selector: 'hx-chat-quick-settings',
  imports: [TrPipe, RouterLink, SettingLinkComponent, SpinnerComponent, SettingControlComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
      <div class="pop">
        @if (loading()) { <div class="c"><hx-spinner [size]="16" /></div> }
        @for (it of items(); track it.key) {
          <div class="row">
            <div class="lbl">
              <span>{{ it.label }}</span>
              @if (it.source === 'session') {
                <button class="def" (click)="followDefault(it)">{{ "As default" | tr }}</button>
              } @else { <hx-setting-link [key]="it.key"  [label]="'default' | tr"  [title]="'Change the default' | tr" (go)="left.emit()" /> }
            </div>
            <hx-setting-control [item]="it" (commit)="set(it, $event)" />
          </div>
        }
        <a class="more" routerLink="/settings" (click)="left.emit()">{{ "Defaults and other settings…" | tr }}</a>
      </div>
`,
  styles: [`
    .pop { display: flex; flex-direction: column; gap: 12px; }
    .c { display: flex; justify-content: center; }
    .row { display: flex; flex-direction: column; gap: 6px; }
    .lbl { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; color: var(--text-2); }
    .src { font-size: 11.5px; color: var(--text-3); }
    .def { font-size: 12px; color: var(--accent); }
    .more { font-size: 12.5px; color: var(--accent); text-decoration: none; }
  `],
})
export class ChatQuickSettingsComponent {
  private api = inject(CentralSettingsApi);
  private toast = inject(ToastService);
  /** Gone to another page (the settings). */
  readonly left = output<void>();
  readonly items = signal<SettingItem[]>([]);
  readonly loading = signal(false);

  constructor() { void this.load(); }

  private async load() {
    this.loading.set(true);
    try {
      const page = await this.api.items('oracle');
      this.items.set(KEYS.map(k => page.items.find(i => i.key === k)).filter((i): i is SettingItem => !!i));
    } catch (e) {
      this.toast.error(apiError(e, tr('Settings not reachable')));
    } finally {
      this.loading.set(false);
    }
  }

  async set(it: SettingItem, value: unknown) {
    try {
      await this.api.set(it.key, value, 'session');
      await this.load();
      this.toast.success(tr("{0}: applies to this conversation", it.label));
    } catch (e) { this.toast.error(apiError(e, tr('Saving failed'))); }
  }

  async followDefault(it: SettingItem) {
    try { await this.api.reset(it.key, 'session'); await this.load(); }
    catch (e) { this.toast.error(apiError(e)); }
  }
}
