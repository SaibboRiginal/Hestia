import { locale, tr, moduleLabel } from '@hestia/webui-sdk';
/** Assistant agenda (Chronos /api/agenda/*) types and labels used by the calendar page. Ported from the WebUI calendar. */

export type AgendaType = 'event' | 'task' | 'job' | 'window';
export type AgendaStatus = 'confirmed' | 'paused' | 'cancelled' | 'completed' | 'failed';

export interface AgendaAction {
  service: string;
  path: string;
  method?: string;
  body?: unknown;
  query?: Record<string, string>;
  timeout_seconds?: number;
}

export interface AgendaItem {
  id: number;
  key: string;
  type: AgendaType;
  owner: string;
  title: string;
  description?: string | null;
  start_at: string;
  end_at?: string | null;
  recurrence?: string | null;
  tz: string;
  status: AgendaStatus;
  action?: AgendaAction | null;
  params: Record<string, unknown>;
  skips: string[];
  overrides?: Record<string, { start: string; end?: string | null }>;
  user_modified: boolean;
  created_by: string;
  last_fired?: string | null;
  last_result?: { ok: boolean; detail: string; at: string; by?: string } | null;
  runs?: { occurrence: string; ok: boolean; detail: string; at: string; by?: string; duration_ms?: number | null }[];
  attempts: number;
  /** Linked parent item key: cancelling it cancels this one; this one failing marks it. */
  parent?: string | null;
}

/** Result of the run of one occurrence (Chronos per-occurrence run log). */
export interface OccurrenceRun { ok: boolean; detail?: string | null; at?: string | null; duration_ms?: number | null;
  /** A flexible job fired away from its nominal time: when and why (recap dossier §3.8). */
  flex?: { from: string; at: string; reason: string } | null; }

export interface AgendaOccurrence {
  item_id: number;
  key: string;
  type: AgendaType;
  owner: string;
  title: string;
  start: string;
  end: string | null;
  occurrence: string;
  skipped: boolean;
  moved?: boolean;
  status?: AgendaStatus;
  recurring?: boolean;
  created_by?: string;
  run?: OccurrenceRun | null;
}

/** How the visibility policy classifies an item (see calendar.prefs.ts). */
export type EventClass = 'manual' | 'frequent' | 'rare' | 'oneoff';

/** View model: one occurrence + its rule, ready to draw. */
export interface CalEvent {
  id: string;               // key|occurrence
  occ: AgendaOccurrence;
  item?: AgendaItem;
  start: Date;
  end: Date | null;         // null = instant (job/task/event without duration)
  color: string;
  source: string;           // layer id ('hestia' now; external calendars later)
  cls?: EventClass;
  /** Past failures of the same rule collapsed into this one (dedupe), e.g. 3 → "failed ×3". */
  failedCount?: number;
  /** Summary chip of a frequent rule on one day: every occurrence it stands for. */
  group?: CalEvent[];
}

/**
 * Calendar layers. Today only the AI agenda; external calendars (Google/Microsoft)
 * will be added as separate sources with kind 'external' and their own style.
 */
export interface CalendarSource {
  id: string;
  label: string;
  kind: 'ai' | 'external';
  enabled: boolean;
}

export type CalView = 'month' | 'week' | 'day' | 'list';

/** Weather of a day / an hour (Hecate's answer, read through Chronos `POST /api/agenda/weather`). */
export interface WxDay { date: string; min_c: number | null; max_c: number | null; condition: string; icon: string;
                         rain_prob?: number | null; rain_mm?: number | null; rain_hours?: string[]; }
export interface WxHour { time: string; temp_c: number | null; rain_prob?: number | null; condition: string; icon: string; }
export interface WxExternal { id: string; title: string; start: string; location: string; place?: string; hour?: WxHour; day?: WxDay; }
export interface CalWeather { days: Record<string, WxDay>; events: Record<string, { place?: string; hour?: WxHour; day?: WxDay }>;
                              external: WxExternal[]; }
export const NO_WEATHER: CalWeather = { days: {}, events: {}, external: [] };

export const TYPE_META: Record<AgendaType, { label: string; icon: string; hint: string }> = {
  event: { label: tr('Event'), icon: 'event', hint: tr('Informational: something a module planned') },
  task: { label: tr('Task'), icon: 'task', hint: tr('One-off action run at the given time') },
  job: { label: tr('Recurring job'), icon: 'repeat', hint: tr('Action repeated according to the rule') },
  window: { label: tr('Window'), icon: 'window', hint: tr('Period in which a module can work') },
};

export const STATUS_META: Record<AgendaStatus, { label: string; tone: 'neutral' | 'success' | 'warning' | 'danger' | 'info' }> = {
  confirmed: { label: tr('Active'), tone: 'success' },
  paused: { label: tr('Paused'), tone: 'warning' },
  cancelled: { label: tr('Cancelled'), tone: 'neutral' },
  completed: { label: tr('Completed'), tone: 'info' },
  failed: { label: tr('Failed'), tone: 'danger' },
};

/** Friendly names for module owners (fallback: capitalized owner). */
export const OWNER_LABELS: Record<string, string> = {
  user: tr('You'), hephaestus: tr('Development'), athena: tr('Thoughts'), scout: tr('House hunting'), chronos: tr('Agenda'),
  metis: tr('Improvement'), argus: tr('System health'), oracle: tr('{assistant}'), hermes: tr('Notifications'),
};

export function ownerLabel(owner: string): string {
  return OWNER_LABELS[owner] ?? moduleLabel(owner);
}

/** What a module lets the user create (registered by the module, served by Chronos /api/agenda/templates). */
export interface TemplateField { type?: string; label?: string; description?: string; enum?: string[]; default?: unknown; format?: string; in?: string; }
export interface AgendaTemplate {
  id: string;
  owner: string;
  label: string;
  description?: string;
  icon?: string;
  type: AgendaType;
  types: AgendaType[];
  fields: Record<string, TemplateField>;
  required: string[];
  title?: string;
  duration_minutes?: number;
  recurrence?: string;
}

/** Fixed colours per owner (same as the old WebUI page); others hash into the 8 calendar tokens. */
const FIXED_COLORS: Record<string, number> = { user: 1, hephaestus: 2, athena: 4, scout: 3, chronos: 6, metis: 5, argus: 7 };
export function colorFor(owner: string): string {
  const fixed = FIXED_COLORS[owner];
  if (fixed) return `var(--cal-${fixed})`;
  let h = 0;
  for (const c of owner) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return `var(--cal-${(h % 8) + 1})`;
}

/** Plain-language meaning of a window, by module (fallback: generic). */
export const WINDOW_TEXT: Record<string, string> = {
  athena: tr('The assistant thinks (memory, analyses) only in this interval, usually when you are idle. Outside the window it does not start.'),
  metis: tr('The models are trained only in this interval, so as not to slow down the PC while you use it.'),
  hephaestus: tr('Forge can use the given engine (e.g. Claude Pro) only in this interval.'),
};

export interface MoveRequest { ev: CalEvent; start: Date; end: Date | null; }
export interface SelectRequest { ev: CalEvent; rect: DOMRect; }

export function dur(ms: number): string {
  return ms < 1000 ? `${ms} ms` : ms < 60_000 ? `${(ms / 1000).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })} s` : `${Math.round(ms / 60_000)} min`;
}

/** Bubbling + composed custom event (views → page). */
export function fire(el: EventTarget, name: string, detail?: unknown): void {
  el.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true }));
}
