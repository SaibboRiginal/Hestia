import { locale, tr } from './i18n';

/** Sizes and downloads told in one way on every page. The pages of the modules have the same in the kit
 *  (`webui-sdk/src/kit/progress.ts`): a change goes in both. */

/** «840 kB», «63 MB», «3.1 GB». */
export function bytes(n?: number | null): string {
  if (n === null || n === undefined || !isFinite(n)) return '–';
  const say = (v: number, unit: string) => `${v.toLocaleString(locale(), { maximumFractionDigits: v < 10 ? 1 : 0 })} ${unit}`;
  const v = Math.abs(n);
  return v >= 999.5e6 ? say(n / 1e9, 'GB') : v >= 999.5e3 ? say(n / 1e6, 'MB') : v >= 1000 ? say(n / 1e3, 'kB') : say(n, 'B');
}

export interface DownloadState { state: string; size?: number; done?: number; speed?: number; eta_s?: number | null; error?: string; stalled?: boolean; trouble?: string }

/** One download in a line: «42% · 120 MB of 290 MB · 3.1 MB/s · 2 min left»; why it stands still; «Done · 290 MB». */
export function downloadLine(d: DownloadState): string {
  const { size = 0, done = 0 } = d;
  if (d.state === 'done') return [tr('Done'), size ? bytes(size) : ''].filter(Boolean).join(' · ');
  if (d.state === 'error') return d.error || tr('The download stopped.');
  const got = size ? tr('{0} of {1}', bytes(done), bytes(size)) : done ? bytes(done) : '';
  if (d.state === 'queued') return tr('It starts after the ones before it.');
  if (d.state === 'paused') return [tr('Paused'), got].filter(Boolean).join(' · ');
  if (d.trouble) return [tr('{0} I start again by myself.', d.trouble), got].filter(Boolean).join(' · ');
  if (d.stalled) return [tr('Stopped: nothing has been arriving for a while.'), got].filter(Boolean).join(' · ');
  if (size && done >= size) return tr('Arrived, I check that it is whole.');
  const left = !d.eta_s ? '' : d.eta_s < 60 ? tr('less than a minute') : tr('{0} min left', Math.round(d.eta_s / 60));
  return [size ? `${Math.floor(100 * done / size)}%` : '', got || tr('Starting…'), d.speed ? `${bytes(d.speed)}/s` : '', left].filter(Boolean).join(' · ');
}

/** It can be started again by hand. */
export function canRetry(d: DownloadState): boolean { return d.state === 'error' || (!!d.stalled && !d.trouble); }
