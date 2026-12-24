/** Minimal RRULE helpers for the editor: parse ↔ simple form model, human description, BYDAY shift. */
import { WEEKDAYS, WEEKDAY_LABELS } from './date';
import { locale, tr } from '@hestia/webui-sdk';

export type Freq = 'none' | 'MINUTELY' | 'HOURLY' | 'DAILY' | 'WEEKLY' | 'MONTHLY' | 'YEARLY' | 'custom';

export interface RepeatModel {
  freq: Freq;
  interval: number;
  byday: string[];      // WEEKLY
  until: string;        // yyyy-mm-dd or ''
  count: number | null;
  raw: string;          // custom RRULE
}

export function emptyRepeat(): RepeatModel {
  return { freq: 'none', interval: 1, byday: [], until: '', count: null, raw: '' };
}

export function parseRRule(rule?: string | null): RepeatModel {
  const m = emptyRepeat();
  if (!rule) return m;
  const body = rule.replace(/^RRULE:/i, '');
  const parts: Record<string, string> = {};
  for (const kv of body.split(';')) {
    const [k, v] = kv.split('=');
    if (k && v) parts[k.toUpperCase()] = v;
  }
  const known = new Set(['FREQ', 'INTERVAL', 'BYDAY', 'UNTIL', 'COUNT']);
  const freq = (parts['FREQ'] || '').toUpperCase();
  if (!['MINUTELY', 'HOURLY', 'DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'].includes(freq)
      || Object.keys(parts).some(k => !known.has(k))
      // «the first Monday of the month», «every working day»: the form has no place for them and would lose them
      || (parts['BYDAY'] && (freq !== 'WEEKLY' || parts['BYDAY'].split(',').some(d => !(WEEKDAYS as readonly string[]).includes(d))))) {
    return { ...m, freq: 'custom', raw: body };
  }
  m.freq = freq as Freq;
  m.interval = Math.max(1, parseInt(parts['INTERVAL'] || '1', 10) || 1);
  m.byday = parts['BYDAY'] ? parts['BYDAY'].split(',').filter(d => (WEEKDAYS as readonly string[]).includes(d)) : [];
  m.count = parts['COUNT'] ? parseInt(parts['COUNT'], 10) : null;
  if (parts['UNTIL']) {
    const u = parts['UNTIL'];
    m.until = `${u.slice(0, 4)}-${u.slice(4, 6)}-${u.slice(6, 8)}`;
  }
  m.raw = body;
  return m;
}

export function buildRRule(m: RepeatModel): string | null {
  if (m.freq === 'none') return null;
  if (m.freq === 'custom') return m.raw.trim().replace(/^RRULE:/i, '') || null;
  const parts = [`FREQ=${m.freq}`];
  if (m.interval > 1) parts.push(`INTERVAL=${m.interval}`);
  if (m.freq === 'WEEKLY' && m.byday.length) parts.push(`BYDAY=${[...m.byday].sort((a, b) => WEEKDAYS.indexOf(a as never) - WEEKDAYS.indexOf(b as never)).join(',')}`);
  if (m.count) parts.push(`COUNT=${m.count}`);
  else if (m.until) parts.push(`UNTIL=${m.until.replace(/-/g, '')}T235959`);
  return parts.join(';');
}

const UNIT: Record<string, [string, string]> = {
  MINUTELY: ['minute', 'minutes'], HOURLY: ['hour', 'hours'], DAILY: ['day', 'days'],
  WEEKLY: ['week', 'weeks'], MONTHLY: ['f::month', 'months'], YEARLY: ['year', 'years'],
};

export function describeRRule(rule?: string | null): string {
  if (!rule) return tr('Doesn\'t repeat');
  const m = parseRRule(rule);
  if (m.freq === 'custom') return describeCustom(m.raw);
  const [one, many] = (UNIT[m.freq] ?? ['', '']).map(u => u && tr(u));
  let s = m.interval === 1 ? tr("Every {0}", one) : tr("Every {0} {1}", m.interval, many);
  if (m.freq === 'DAILY' && m.interval === 1) s = tr('Every day');
  if (m.freq === 'WEEKLY' && m.byday.length) s += `: ${m.byday.map(d => WEEKDAY_LABELS[d]).join(', ')}`;
  if (m.count) s += tr(', {0} times', m.count);
  else if (m.until) s += tr(", until {0}", new Date(`${m.until}T12:00:00`).toLocaleDateString(locale()));
  return s;
}

/** A rule the editor cannot build (BYMONTHDAY, BYHOUR…) still said in words, never as raw RRULE text
 * (2026-11-28 page review: «Rule: FREQ=MONTHLY;BYMONTHDAY=1» on the standard activities page). */
function describeCustom(raw: string): string {
  const parts: Record<string, string> = {};
  for (const kv of raw.split(';')) { const [k, v] = kv.split('='); if (k && v) parts[k.toUpperCase()] = v; }
  const freq = (parts['FREQ'] || '').toUpperCase();
  const interval = Math.max(1, parseInt(parts['INTERVAL'] || '1', 10) || 1);
  const [one, many] = (UNIT[freq] ?? ['', '']).map(u => u && tr(u));
  if (!one) return tr('Repeats with its own rule');
  let s = freq === 'DAILY' && interval === 1 ? tr('Every day') : interval === 1 ? tr('Every {0}', one) : tr('Every {0} {1}', interval, many);
  const days = (parts['BYDAY'] || '').split(',').filter(d => (WEEKDAYS as readonly string[]).includes(d));
  if (days.length) s += `: ${days.map(d => WEEKDAY_LABELS[d]).join(', ')}`;
  if (parts['BYMONTHDAY']) s += tr(', on day {0}', parts['BYMONTHDAY'].split(',').join(', '));
  // BYHOUR/BYMINUTE: the caller already says the time of the entry («at 23:00»), never twice.
  return s;
}

/** When a rule happens on its first day: one that names its hour («BYHOUR=8») ignores the time of its start. */
export function firstTime(startAt: string, rule?: string | null): Date {
  const d = new Date(startAt), hour = /BYHOUR=(\d+)(?:;|$)/i.exec(rule ?? ''), minute = /BYMINUTE=(\d+)(?:;|$)/i.exec(rule ?? '');
  if (hour) d.setHours(+hour[1], minute ? +minute[1] : d.getMinutes(), 0, 0);
  return d;
}

/** Moving a whole weekly series by N days must also move its BYDAY list. */
export function shiftByDay(rule: string | null | undefined, days: number, monthDay = 0): string | null | undefined {
  if (!rule || !days) return rule;
  if (monthDay) rule = rule.replace(/BYMONTHDAY=\d+(?=;|$)/i, `BYMONTHDAY=${monthDay}`);
  if (days % 7 === 0) return rule;
  return rule.replace(/BYDAY=([A-Z,]+)/i, (_, list: string) => {
    const shifted = list.split(',').map(d => {
      const i = WEEKDAYS.indexOf(d.toUpperCase() as never);
      return i < 0 ? d : WEEKDAYS[((i + days) % 7 + 7) % 7];
    });
    return `BYDAY=${shifted.join(',')}`;
  });
}
