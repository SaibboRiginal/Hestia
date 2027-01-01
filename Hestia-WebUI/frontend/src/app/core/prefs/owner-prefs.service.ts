import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';

/** The look of Hestia chosen by the owner: one setting each, all under `webui.look.` (SPEC 2026-12-24-day-in-one-tap §3.1). */
export type LookKey = 'theme' | 'style' | 'characters' | 'thinking' | 'notices' | 'home' | 'boards';
type Value = Record<string, any>;

export const LOOK_PREFIX = 'webui.look.';
const KEYS: LookKey[] = ['theme', 'style', 'characters', 'thinking', 'notices', 'home', 'boards'];
const COPY = 'hestia_look_copy';

interface Copy { values: Partial<Record<LookKey, Value>>; waiting: LookKey[]; read: boolean; }

function json(key: string): any { try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch { return null; } }
function text(key: string): string { try { return localStorage.getItem(key) || ''; } catch { return ''; } }

/** What this browser kept before the look followed the owner (until 2026-12-24). */
function before(): Partial<Record<LookKey, Value>> {
  const out: Partial<Record<LookKey, Value>> = {};
  if (text('hestia_theme')) out.theme = { id: text('hestia_theme') };
  if (typeof json('hestia_look')?.style === 'string') out.style = json('hestia_look');
  const size = Number(text('hx.characters.size')), pace = text('hx.characters.pace');
  const place = json('hx.assistant.place');
  if (size || pace || place) out.characters = { ...(size ? { size } : {}), ...(pace ? { pace } : {}), ...(place ? { place: { [window.innerWidth <= 860 ? 'phone' : 'wide']: place } } : {}) };
  if (text('hestia_thinking_display')) out.thinking = { display: text('hestia_thinking_display') };
  const notices = json('hestia_notice_prefs'), toast = json('hestia_notification_prefs')?.toast;
  if (notices || toast) out.notices = { ...(notices ?? {}), ...(toast ? { toast } : {}) };
  return out;
}

/**
 * The owner's look follows them on every device: kept by Hestia, one copy in this browser to draw at once and when Hestia
 * cannot be reached. A choice made meanwhile waits here and is sent at the next reading. `{}` = never chosen.
 */
@Injectable({ providedIn: 'root' })
export class OwnerPrefsService {
  private http = inject(HttpClient);
  private copy: Copy;
  private readonly values = signal<Partial<Record<LookKey, Value>>>({});
  private sending = false;

  constructor() {
    const kept = json(COPY) as Copy | null;
    this.copy = kept?.values ? { values: kept.values, waiting: kept.waiting ?? [], read: !!kept.read } : { values: before(), waiting: [], read: false };
    this.values.set(this.copy.values);
    window.addEventListener('online', () => void this.send());
    window.addEventListener('storage', e => {                              // another tab of this browser
      const other = e.key === COPY ? json(COPY) as Copy | null : null;
      if (other?.values) { this.copy = other; this.values.set(other.values); }
    });
  }

  /** What was chosen (a signal read); `{}` = nothing yet. */
  get(key: LookKey): Value { return this.values()[key] ?? {}; }

  set(key: LookKey, value: Value): void {
    this.put(key, value);
    if (!this.copy.waiting.includes(key)) this.copy.waiting.push(key);
    this.keep();
    void this.send();
  }
  /** Changes some fields and leaves the others. */
  patch(key: LookKey, part: Value): void { this.set(key, { ...this.get(key), ...part }); }

  /** The settings of this client as Hestia keeps them: a choice still waiting here wins until it is sent. */
  take(items: { key: string; value: unknown }[]): void {
    const found = items.filter(i => i.key.startsWith(LOOK_PREFIX));
    if (!found.length) return;                                              // an older Hestia: the copy stays the truth
    for (const key of KEYS) {
      const value = found.find(i => i.key === LOOK_PREFIX + key)?.value as Value | undefined;
      if (this.copy.waiting.includes(key)) continue;
      const chosen = !!value && typeof value === 'object' && Object.keys(value).length > 0;
      if (chosen) this.put(key, value!);
      else if (!this.copy.read && Object.keys(this.copy.values[key] ?? {}).length) this.copy.waiting.push(key);   // chosen here before: moved up, once
      else if (this.copy.read) this.put(key, {});
    }
    this.copy.read = true;
    this.keep();
    void this.send();
  }

  private put(key: LookKey, value: Value): void {
    if (JSON.stringify(this.copy.values[key] ?? {}) === JSON.stringify(value)) return;
    this.copy.values = { ...this.copy.values, [key]: value };
    this.values.set(this.copy.values);
  }
  private keep(): void { try { localStorage.setItem(COPY, JSON.stringify(this.copy)); } catch { /* private mode: for this visit only */ } }

  private async send(): Promise<void> {
    if (this.sending || !text('hestia_token') && text('hestia_local') !== '1') return;
    this.sending = true;
    try {
      while (this.copy.waiting.length) {
        const key = this.copy.waiting[0], value = this.copy.values[key] ?? {};
        try {
          await firstValueFrom(this.http.put(`/api/webui/central-settings/key/${LOOK_PREFIX}${key}`, { value, scope: 'client' }));
        } catch (e: any) {
          if (!(e?.status >= 400 && e.status < 500)) return;               // not reachable: at the next reading
          console.warn(`event=look_not_saved key=${key} status=${e.status}`);
        }
        if (this.copy.values[key] === value || JSON.stringify(this.copy.values[key] ?? {}) === JSON.stringify(value)) this.copy.waiting = this.copy.waiting.filter(k => k !== key);
        this.keep();
      }
    } finally { this.sending = false; }
  }
}
