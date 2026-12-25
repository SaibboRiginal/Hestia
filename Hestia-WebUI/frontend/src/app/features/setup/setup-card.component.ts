import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { UI } from '../../ui';
import { SetupApi, SetupState } from './setup.api';
import { TrPipe, tr } from '../../core/i18n';

const LABELS: Record<string, string> = { brain: tr('models'), voice: tr('voice'), telegram: 'Telegram', backup: tr('backup'), external_ais: tr('external accounts') };

/** Card «To finish» of Today and Home: the guided setup not ended, or what it left for later (no nag, it stays until done). */
@Component({
  selector: 'hx-setup-card',
  imports: [TrPipe, ...UI, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (state() && (open().length || !state()!.completed)) {
      <a class="card hx-card" routerLink="/setup">
        <hx-icon name="sparkle" [size]="18" tone="accent" />
        <span class="t"><b>{{ (state()!.completed ? "To finish" : "Finish the initial setup") | tr }}</b>@if (open().length) {<small>{{ open().join(' · ') }}</small>}</span>
        <hx-icon name="chevron-right" [size]="16" tone="muted" />
      </a>
    }`,
  styles: [`
    .card { display: flex; align-items: center; gap: 12px; padding: 12px 14px; margin: 0 0 14px; color: var(--text); text-decoration: none; }
    .t { flex: 1; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
    b { font-weight: 600; font-size: 14px; }
    small { color: var(--text-3); font-size: 13px; }
  `],
})
export class SetupCardComponent {
  readonly state = signal<SetupState | null>(null);
  open = computed(() => {
    const s = this.state();
    if (!s) return [];
    const left = s.later.filter(k => k !== 'external_ais' && !(k === 'telegram' && s.telegram.linked) && !(k === 'backup' && s.backup.passphrase));
    if (!s.completed && !s.brain.recipe && !left.includes('brain')) left.unshift('brain');
    // Left half way without «Later»: what is still to do is said all the same.
    if (!s.completed) {
      if (!s.telegram.linked && !left.includes('telegram')) left.push('telegram');
      if (!s.backup.passphrase && !left.includes('backup')) left.push('backup');
    }
    return left.map(k => LABELS[k] || k);
  });

  constructor() {
    inject(SetupApi).state().then(s => this.state.set(s)).catch(() => undefined);
  }
}
