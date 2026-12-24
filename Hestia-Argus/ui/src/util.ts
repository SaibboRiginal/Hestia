import { css, locale, tr } from '@hestia/webui-sdk';

export const API = '/api/argus';

export const STATUS: Record<string, [string, string]> = {
  up: ['success', 'ok'], degraded: ['warning', tr('degraded')], down: ['danger', tr('down')],
};

export function statusOf(s?: string | null): [string, string] {
  return (s && STATUS[s]) || ['neutral', s || tr('no data')];
}

/** epoch seconds → "12 s fa" / "5 min fa" / date. */
export function ago(epoch?: number | null): string {
  if (!epoch) return '–';
  const s = Math.max(0, Math.round(Date.now() / 1000 - epoch));
  if (s < 60) return tr('{0} s ago', s);
  if (s < 3600) return tr('{0} min ago', Math.round(s / 60));
  if (s < 86400) return tr('{0} h ago', Math.round(s / 3600));
  return when(epoch);
}

export function when(epoch?: number | null): string {
  if (!epoch) return '–';
  return new Date(epoch * 1000).toLocaleString(locale(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export function duration(sec?: number | null): string {
  if (sec == null) return '–';
  if (sec < 59.5) return `${Math.round(sec)} s`;
  const min = Math.round(sec / 60);      // rounded once: 1 h 59 min 40 s is «2 h», never «1 h 60 min»
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

export const stripStyles = css`
  .strip { display: flex; gap: 1px; height: 14px; border-radius: var(--radius-xs, 3px); overflow: hidden; }
  .strip span { flex: 1; min-width: 1px; background: var(--surface-3); }
  .strip .u { background: var(--success); } .strip .w { background: var(--warning); } .strip .d { background: var(--danger); }
  .tnum { font-variant-numeric: tabular-nums; }
`;
