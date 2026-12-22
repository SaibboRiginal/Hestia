/** The owner's calendar (GET /api/agenda/calendar): types, days as «YYYY-MM-DD», the colours of the layers. */
import { locale, tr } from '@hestia/webui-sdk';

export type View = 'days' | 'week' | 'month';
export interface Thing {
  id: string; layer: string; title: string; detail: string; note: string; all_day: boolean;
  start: string | null; end: string | null; first: string; last: string; state: '' | 'past' | 'done' | 'skipped' | 'failed';
  can: ('edit' | 'move' | 'remove')[]; module: string; page: string; link: string; occurrence: string; source: string;
}
export interface Calendar {
  first: string; last: string; today: string; items: Thing[]; free: Record<string, string>;
  layers: { id: string; label: string }[]; headline: { text: string; sub: string };
}

const COLORS: Record<string, string> = {
  commitments: '#3b6fe0', reminders: '#d08a10', plan: '#e5633d', deadlines: '#8b5cc6', people: '#d64f8e', own: '#6b7480',
};
const MORE = ['#a8842a', '#159f8f', '#22a06b', '#5b5fd6'];
export function colorOf(layer: string): string {
  let h = 0;
  for (const c of layer) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return COLORS[layer] ?? MORE[h % MORE.length];
}

const pad = (n: number) => String(n).padStart(2, '0');
export const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const at = (day: string) => new Date(`${day}T12:00:00`);
export const plus = (day: string, n: number) => { const d = at(day); d.setDate(d.getDate() + n); return iso(d); };
export const monday = (day: string) => plus(day, -((at(day).getDay() + 6) % 7));
export const between = (a: string, b: string) => Math.round((at(b).getTime() - at(a).getTime()) / 86_400_000);
export const days = (first: string, n: number) => Array.from({ length: n }, (_, i) => plus(first, i));
export const month = (day: string) => day.slice(0, 7);
export const addMonths = (day: string, n: number) => { const d = at(`${month(day)}-01`); d.setMonth(d.getMonth() + n); return iso(d); };
/** Whole weeks that hold the month of `day`. */
export function monthDays(day: string): string[] {
  const first = monday(`${month(day)}-01`), end = plus(addMonths(day, 1), -1);
  return days(first, Math.ceil((between(first, end) + 1) / 7) * 7);
}

/** Wall time as the server says it: the calendar has one clock, the owner's, wherever the page is open. */
export const hhmm = (v: string | null) => (v ? v.slice(11, 16) : '');
export const mins = (v: string | null) => (v ? Number(v.slice(11, 13)) * 60 + Number(v.slice(14, 16)) : 0);
export const clock = (m: number) => `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
const say = (day: string, o: Intl.DateTimeFormatOptions) => at(day).toLocaleDateString(locale(), o);
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const weekday = (day: string, long = false) => say(day, { weekday: long ? 'long' : 'short' });
export const dayLong = (day: string) => say(day, { weekday: 'long', day: 'numeric', month: 'long' });
export const monthLong = (day: string) => cap(say(day, { month: 'long', year: 'numeric' }));
export function rangeLabel(a: string, b: string): string {
  return month(a) === month(b) ? `${Number(a.slice(8))}–${say(b, { day: 'numeric', month: 'long' })}`
    : `${say(a, { day: 'numeric', month: 'short' })} – ${say(b, { day: 'numeric', month: 'short' })}`;
}
export const relative = (day: string, today: string) =>
  day === today ? tr('today') : day === plus(today, 1) ? tr('tomorrow') : weekday(day, true);
export const onDay = (items: Thing[], day: string) => items.filter(i => i.first <= day && day <= i.last);
/** Without a time: a whole day, or something of the plan to do when it suits. */
export const whole = (i: Thing) => (i.layer === 'plan' ? tr('During the day') : tr('all day'));
export const timeOf = (i: Thing) => (i.all_day ? whole(i) : i.end && i.first === i.last ? `${hhmm(i.start)}–${hhmm(i.end)}` : hhmm(i.start));
