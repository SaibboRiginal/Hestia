import { locale, tr } from '@hestia/webui-sdk';
/** Small formatting helpers shared by the Oracle page and widget. */
export const API = '/api/ui';

export const ROUTES: Record<string, { label: string; tone: string }> = {
  quick: { label: tr('quick'), tone: 'neutral' },
  quick_chat: { label: tr('conversation'), tone: 'info' },
  agent: { label: tr('agent'), tone: 'accent' },
};

export function num(n: number | null | undefined): string {
  const v = Number(n || 0);
  return Math.abs(v) >= 10000 ? new Intl.NumberFormat(locale(), { notation: 'compact', maximumFractionDigits: 1 }).format(v)
    : new Intl.NumberFormat(locale()).format(Math.round(v));
}

export function cost(usd: number | null | undefined): string {
  const v = Number(usd || 0);
  if (!v) return '0 $';
  const d = v < 0.01 ? 4 : 2;
  return `${v.toLocaleString(locale(), { minimumFractionDigits: d, maximumFractionDigits: d })} $`;
}

export function ms(n: number | null | undefined): string {
  const v = Number(n || 0);
  if (v < 1000) return `${Math.round(v)} ms`;
  if (v < 59950) return `${(v / 1000).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })} s`;
  const s = Math.round(v / 1000);
  return `${Math.floor(s / 60)} min ${s % 60} s`;
}

/** Epoch seconds → "14:03" today, "12 ott 14:03" otherwise. */
export function when(ts: number | null | undefined): string {
  if (!ts) return '–';
  const d = new Date(ts * 1000);
  const today = new Date().toDateString() === d.toDateString();
  return today ? d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleString(locale(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

export function ago(seconds: number | null | undefined): string {
  if (seconds == null) return tr('no chat since the last start');
  if (seconds < 60) return tr('just now');
  if (seconds < 3600) return tr('{0} min ago', Math.floor(seconds / 60));
  if (seconds < 86400) return tr('{0} h ago', Math.floor(seconds / 3600));
  return tr("{0} days ago", Math.floor(seconds / 86400));
}

export function dayLabel(iso: string): string {
  const d = new Date(iso + 'T12:00:00');
  return d.toLocaleDateString(locale(), { day: 'numeric', month: 'numeric' });
}
