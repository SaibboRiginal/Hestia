import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { SessionSettings } from '../models/chat.models';
import { tr } from '../core/i18n';

/** How the reasoning of an answer is shown: a choice of this browser, like the notices (the backend keeps it only in
 *  memory, so it was forgotten at every restart). */
export type ThinkingDisplay = 'hidden' | 'compact' | 'detailed' | 'live';
export const THINKING_DISPLAY_OPTIONS: { value: ThinkingDisplay; label: string; title: string }[] = [
  { value: 'hidden', label: tr('Hidden'), title: tr('Only the answer') },
  { value: 'compact', label: tr('Compact'), title: tr('Closed box, one step per line') },
  { value: 'detailed', label: tr('Detailed'), title: tr('Open box with full reasoning and results') },
  { value: 'live', label: tr('Live'), title: tr('Open while it works, closes when it answers') },
];

const DISPLAY_KEY = 'hestia_thinking_display';

@Injectable({ providedIn: 'root' })
export class SettingsService {
  private http = inject(HttpClient);
  private apiBase = '/api/webui/settings';

  /** Read at least once: until then the instructions shown are not the saved ones, and must not be written over them. */
  readonly loaded = signal(false);
  settings = signal<SessionSettings>({
    tone: 'warm',
    customPrompt: '',
    thinkingDisplay: this.display() ?? 'compact'
  });

  private display(): ThinkingDisplay | null {
    try {
      const v = localStorage.getItem(DISPLAY_KEY);
      return THINKING_DISPLAY_OPTIONS.some(o => o.value === v) ? v as ThinkingDisplay : null;
    } catch { return null; }
  }
  private keep(s: SessionSettings): void { this.loaded.set(true); this.settings.set({ ...s, thinkingDisplay: this.display() ?? s.thinkingDisplay }); }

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
    if (partial.thinkingDisplay) try { localStorage.setItem(DISPLAY_KEY, partial.thinkingDisplay); } catch { /* private mode */ }
    const resp = await firstValueFrom(
      this.http.put<{ settings: SessionSettings | null }>(this.apiBase, partial)
    );
    if (resp.settings) this.keep(resp.settings);
    else this.settings.set({ ...this.settings(), ...partial });   // saved, but it could not be read again
  }

  async reset(): Promise<void> {
    try { localStorage.removeItem(DISPLAY_KEY); } catch { /* private mode */ }
    const resp = await firstValueFrom(
      this.http.post<{ settings: SessionSettings | null }>(`${this.apiBase}/reset`, {})
    );
    this.settings.set(resp.settings ?? { tone: 'warm', customPrompt: '', thinkingDisplay: 'compact' });
  }
}
