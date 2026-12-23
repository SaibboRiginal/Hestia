import { assistantName, locale, tr } from '@hestia/webui-sdk';
/** Labels and helpers shared by the Athena page and widget. */
export const API = '/api/athena';

export const KINDS: Record<string, string> = {
  advisory: tr('advice'), remediation: tr('repair'), notification: tr('notice'), maintenance: tr('maintenance'),
  improvement: tr('improvement'), setting: tr('setting'), observation: tr('observation'),
};

export const OUTCOMES: Record<string, { label: string; tone: string }> = {
  emitted: { label: tr('sent to you'), tone: 'success' },
  collecting: { label: tr('collecting evidence'), tone: 'neutral' },
  forge: { label: tr('handed to Forge'), tone: 'success' },
  forge_skipped: { label: tr('Forge: skipped (limit or already proposed)'), tone: 'warning' },
  setting_proposed: { label: tr('setting proposal'), tone: 'success' },
  setting_skipped: { label: tr('setting: skipped'), tone: 'warning' },
  observed: { label: tr('in the evening recap'), tone: 'success' },
  failed: { label: tr('sending failed'), tone: 'danger' },
  discarded: { label: tr('f::discarded'), tone: 'neutral' },
};

/** Gate factors in display order (weights come from the API). */
export const FACTORS: Array<{ key: string; label: string; inverse?: boolean }> = [
  { key: 'urgency', label: tr('Urgency') },
  { key: 'usefulness', label: tr('Utilities') },
  { key: 'novelty', label: tr('News') },
  { key: 'confidence', label: tr('Confidence') },
  { key: 'interruption_cost', label: tr('Trouble'), inverse: true },
];

export function when(iso?: string | number | null): string {
  if (!iso) return '–';
  const d = typeof iso === 'number' ? new Date(iso * 1000) : new Date(iso);
  const today = new Date().toDateString() === d.toDateString();
  return today ? tr('today {0}', d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' }))
    : d.toLocaleString(locale(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export function ago(iso?: string | null): string {
  if (!iso) return '';
  const s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (s < 60) return tr('just now');
  if (s < 3600) return tr('{0} min ago', Math.floor(s / 60));
  if (s < 86400) return tr('{0} h ago', Math.floor(s / 3600));
  return tr("{0} days ago", Math.floor(s / 86400));
}

/** «12 nov» from an ISO day. */
export function day(iso?: string | null): string {
  if (!iso) return '–';
  return new Date(`${iso}T12:00:00`).toLocaleDateString(locale(), { day: 'numeric', month: 'short' });
}

/** «3 hours ago» / «2 days ago» from seconds. */
export function hours(seconds: number): string {
  const s = Math.max(0, Number(seconds) || 0);
  if (s < 3600) return tr("{0} min ago", Math.max(1, Math.round(s / 60)));
  if (s < 172800) return tr("{0} hours ago", Math.round(s / 3600));
  return tr("{0} days ago", Math.round(s / 86400));
}

export function secs(ms?: number): string {
  const v = Number(ms || 0);
  return v < 1000 ? `${v} ms` : `${(v / 1000).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })} s`;
}

export const pct = (v: number) => `${Math.round(Math.max(0, Math.min(1, Number(v) || 0)) * 100)}%`;

/** Life areas in user words (never module names). */
export const AREAS: Record<string, string> = {
  fitness: tr('Training'), selfcare: tr('Self care'), finance: tr('Expenses'), wardrobe: tr('Wardrobe'), mood: tr('Mood'), real_estate: tr('Houses'),
  people: tr('People'), food: tr('Food'), calendar: tr('Calendar'), deadlines: tr('Deadlines'), home: tr('House'), email: tr('Email'), weather: tr('Weather'),
  cognition: assistantName(),
};
/** Icon and colour of an area; one that is not here is «About you». */
export const AREA_ICON: Record<string, string> = { fitness: 'dumbbell', selfcare: 'drop', finance: 'wallet', wardrobe: 'shirt', mood: 'smile', real_estate: 'home',
  people: 'user', food: 'coffee', calendar: 'calendar', weather: 'sun', deadlines: 'clock', home: 'home', email: 'mail', general: 'heart' };
export const AREA_TONE: Record<string, string> = { fitness: '#e5533d', selfcare: '#159f8f', finance: '#22a06b', wardrobe: '#e2558f', mood: '#d9971e', real_estate: '#b8912a',
  people: '#e2558f', food: '#e8862a', calendar: '#3b6fe0', weather: '#d9971e', deadlines: '#8b5cf6', home: '#b8912a', email: '#3b6fe0', general: '#8b5cf6' };
export const area = (d?: string) => (d && AREAS[d]) || d || '';

export const SEVERITY: Record<string, { label: string; tone: string; icon: string }> = {
  high: { label: tr('important'), tone: 'danger', icon: 'alert' },
  warning: { label: tr('to watch'), tone: 'warning', icon: 'eye' },
  info: { label: tr('information'), tone: 'neutral', icon: 'info' },
};

/** «Workouts → Routines kept % (same week): they rise together, r +0.72 over 9 weeks». */
export function linkText(l: any): string {
  const when = l.lag ? tr('the week after') : tr('same week');
  const dir = l.r > 0 ? tr('they rise together') : tr('one rises, the other falls');
  return tr("{0} → {1} ({2}): {3}, r {4}{5} over {6} weeks", l.a_label, l.b_label, when, dir, l.r > 0 ? '+' : '', Number(l.r).toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }), l.weeks);
}
