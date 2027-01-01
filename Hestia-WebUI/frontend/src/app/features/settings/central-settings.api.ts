import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { tr, followLanguage, followIdentity, LANGUAGE_KEY } from '../../core/i18n';
import { whyNot } from '../../core/why';

/** Central settings (Themis) as seen by the WebUI: `/api/webui/central-settings/*` → Hub → Themis. */

export type SettingType = 'enum' | 'bool' | 'int' | 'float' | 'string' | 'text' | 'model' | 'time' | 'duration' | 'list' | 'object';
export type SettingStatus = 'ok' | 'restart_required' | 'offline';

export interface SettingOption { value: unknown; label: string; }

export interface SettingItem {
  key: string;
  module: string;
  label: string;
  type: SettingType;
  default: unknown;
  value: unknown;
  group: string;
  help?: string;
  options?: SettingOption[];
  options_source?: string;
  min?: number;
  max?: number;
  unit?: string;
  /** The declared unit, untranslated (s, min, h, hours, days…): durations are shown in the most readable unit. */
  unit_id?: string;
  /** Words at the two ends of a float slider (low, high). */
  ends?: string[];
  apply: 'live' | 'restart';
  scope: 'system' | 'user';
  oracle: 'propose' | 'read' | 'none';
  advanced: boolean;
  /** A knob for whoever develops or debugs Hestia: only in System › Technical settings. */
  technical?: boolean;
  order: number;
  depends_on?: { key: string; equals?: unknown; not_equals?: unknown };
  row?: string;
  column?: string;
  /** Dedicated editor (llm_providers | llm_chains | llm_usecases → Oracle · Brain · Models; places → inline Places editor). */
  editor?: string;
  /** stored | default (system) · profile | client | session | default (user) */
  source: string;
  status?: SettingStatus;
  updated_by?: string | null;
  updated_at?: string | null;
}

export interface PresetGroup {
  module: string;
  group: string;
  active: string;                 // preset id, or "custom"
  presets: { id: string; label: string; help?: string; values: Record<string, unknown> }[];
}

export interface SettingsPage { revision: string; items: SettingItem[]; presets: PresetGroup[]; }

export interface ModuleInfo {
  module: string;
  definitions: number;
  groups?: string[];
  health?: string;                // healthy | degraded | unhealthy | unknown | unregistered …
  version?: string | null;
  service_type?: string | null;
  topology_tags?: string[];
  pending_proposals?: number;
}

export interface ModulesPage { revision: string; modules: ModuleInfo[]; other_services: ModuleInfo[]; }

export interface HistoryRow {
  key: string;
  old_value: unknown;
  new_value: unknown;
  actor?: string | null;
  reason?: string | null;
  created_at?: string | null;
}

export interface Proposal {
  proposal_id: string;
  key: string;
  value: unknown;
  reason?: string;
  proposer: string;
  label?: string;              // setting label (added by Themis)
  status: string;
  created_at?: string;
  expires_at?: string;
}

/** A choice that lives in this browser (theme, style…), offered to the model next to the central settings. */
export interface LocalChoice { key: string; label: string; help?: string; value: unknown; options: SettingOption[]; }
/** What the assistant understood of «ask for it in words». */
export interface Wish { kind: 'change' | 'agenda' | 'none'; changes?: { key: string; label: string; before: unknown; value: unknown }[]; }

/** Italian message from a Themis error ({detail}), for toasts. */
export function apiError(e: unknown, fallback = tr('Operation failed')): string {
  return whyNot(e, fallback);
}

@Injectable({ providedIn: 'root' })
export class CentralSettingsApi {
  private http = inject(HttpClient);
  private base = '/api/webui/central-settings';

  private get<T>(path: string, query: Record<string, string | null | undefined> = {}) {
    let params = new HttpParams();
    for (const [k, v] of Object.entries(query)) if (v) params = params.set(k, v);
    return firstValueFrom(this.http.get<T>(`${this.base}/${path}`, { params }));
  }
  private k(key: string) { return `key/${encodeURIComponent(key)}`; }

  revision() { return this.get<{ revision: string }>('revision'); }
  modules() { return this.get<ModulesPage>('modules'); }
  items(module?: string | null, q?: string | null) { return this.get<SettingsPage>('items', { module, q }); }
  async options(key: string): Promise<SettingOption[]> {
    return (await this.get<{ options: SettingOption[] }>(`${this.k(key)}/options`))?.options ?? [];
  }
  async history(key: string): Promise<HistoryRow[]> {
    return (await this.get<{ history: HistoryRow[] }>(`${this.k(key)}/history`))?.history ?? [];
  }
  async proposals(): Promise<Proposal[]> {
    return (await this.get<{ proposals: Proposal[] }>('proposals'))?.proposals ?? [];
  }

  /** `scope` for personal settings: profile (default) · client · session (this conversation, or the
   *  one of a page with `sessionId`). */
  async set(key: string, value: unknown, scope?: 'profile' | 'client' | 'session', sessionId?: string) {
    const out = await firstValueFrom(this.http.put<{ value: unknown; revision: string }>(`${this.base}/${this.k(key)}`,
      scope ? { value, scope, ...(sessionId ? { session_id: sessionId } : {}) } : { value }));
    if (key === LANGUAGE_KEY) followLanguage(out?.value ?? value);
    followIdentity(key, out?.value ?? value);
    return out;
  }
  async reset(key: string, scope?: 'profile' | 'client' | 'session', sessionId?: string) {
    const out = await firstValueFrom(this.http.delete<{ value: unknown; revision: string }>(`${this.base}/${this.k(key)}`,
      scope ? { params: { scope, ...(sessionId ? { session_id: sessionId } : {}) } } : {}));
    if (key === LANGUAGE_KEY) followLanguage(out?.value);
    followIdentity(key, out?.value);
    return out;
  }
  async undo(key: string) {
    const out = await firstValueFrom(this.http.post<{ value: unknown; revision: string }>(`${this.base}/${this.k(key)}/undo`, {}));
    if (key === LANGUAGE_KEY) followLanguage(out?.value);
    followIdentity(key, out?.value);
    return out;
  }
  /** The owner's words → what would change (nothing is saved); `local` = choices that live in this browser. */
  understand(text: string, local: LocalChoice[]) {
    return firstValueFrom(this.http.post<Wish>(`${this.base}/understand`, { text, local }));
  }
  applyPreset(module: string, presetId: string) {
    return firstValueFrom(this.http.post<{ applied: Record<string, unknown> }>(
      `${this.base}/presets/${encodeURIComponent(module)}/${encodeURIComponent(presetId)}/apply`, {}));
  }
  decide(id: string, approve: boolean) {
    return firstValueFrom(this.http.post<{ status: string }>(
      `${this.base}/proposals/${encodeURIComponent(id)}/${approve ? 'approve' : 'reject'}`, {}));
  }
}
