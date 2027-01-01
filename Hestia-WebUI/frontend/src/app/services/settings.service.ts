import { Injectable, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { SessionSettings } from '../models/chat.models';
import { tr } from '../core/i18n';
import { OwnerPrefsService } from '../core/prefs/owner-prefs.service';

/** How much an answer shows of what the assistant did (docs/work/2027-01-01-usable-chat): the same on every device. */
export type ThinkingDisplay = 'simple' | 'steps' | 'full';
export const THINKING_DISPLAY_OPTIONS: { value: ThinkingDisplay; label: string; title: string }[] = [
  { value: 'simple', label: tr('level::Simple'), title: tr('One line above the answer, to open when you want') },
  { value: 'steps', label: tr('level::Steps'), title: tr('The list of what it did, each step to open') },
  { value: 'full', label: tr('level::Everything'), title: tr('Every step open: what was asked, what came back, the reasoning') },
];

@Injectable({ providedIn: 'root' })
export class SettingsService {
  private http = inject(HttpClient);
  private prefs = inject(OwnerPrefsService);
  private apiBase = '/api/webui/settings';

  /** Read at least once: until then the instructions shown are not the saved ones, and must not be written over them. */
  readonly loaded = signal(false);
  private read = signal<SessionSettings>({ tone: 'warm', customPrompt: '', thinkingDisplay: 'simple' });
  readonly settings = computed<SessionSettings>(() => {
    const v = this.prefs.get('thinking')['display'];
    return THINKING_DISPLAY_OPTIONS.some(o => o.value === v) ? { ...this.read(), thinkingDisplay: v as ThinkingDisplay } : this.read();
  });

  private keep(s: SessionSettings): void { this.loaded.set(true); this.read.set(s); }

  async load(): Promise<void> {
    try {
      const resp = await firstValueFrom(
        this.http.get<{ settings: SessionSettings }>(this.apiBase)
      );
      this.keep(resp.settings);
    } catch {
      // Not reachable (often: still starting): what is known stays, and it is asked again
      if (!this.loaded()) setTimeout(() => void this.load(), 10_000);
    }
  }

  async update(partial: Partial<SessionSettings>): Promise<void> {
    if (partial.thinkingDisplay) this.prefs.set('thinking', { display: partial.thinkingDisplay });
    const resp = await firstValueFrom(
      this.http.put<{ settings: SessionSettings | null }>(this.apiBase, partial)
    );
    if (resp.settings) this.keep(resp.settings);
    else this.read.set({ ...this.read(), ...partial });   // saved, but it could not be read again
  }

  async reset(): Promise<void> {
    this.prefs.set('thinking', { display: 'simple' });
    const resp = await firstValueFrom(
      this.http.post<{ settings: SessionSettings | null }>(`${this.apiBase}/reset`, {})
    );
    this.read.set(resp.settings ?? { tone: 'warm', customPrompt: '', thinkingDisplay: 'simple' });
  }
}
