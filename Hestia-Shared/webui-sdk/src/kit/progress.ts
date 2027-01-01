import { LitElement, css, html, nothing } from 'lit';
import { locale, tr } from '../i18n';
import { kitStyles, tokens } from '../styles';
import { hostOf } from './basics';

/** A size as people read it, in one way everywhere: «840 kB», «63 MB», «3.1 GB». */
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

interface Job { running: boolean; step: string; done: number; total: number; started_at: string | null; finished_at: string | null; result: string; error: string; next_at: string | null }

/**
 * `<hxk-job path="/api/ui/cycle" name="…">`: a job that takes a while (`hestia_common/long_job.py`). While it runs: what it does and how
 * far it is, read every two seconds; then when it was, how it ended or why it did not, and when it is done again. `again()` after
 * the button that starts it (put inside, it shows while the job is not running); it fires `finished` (detail = the job) so the page reads its data.
 */
export class HxkJob extends LitElement {
  static properties = { path: {}, name: {}, hint: {}, job: { state: true } };
  declare path: string; declare name: string; declare hint: string; declare job: Job | null;
  constructor() { super(); this.path = ''; this.name = ''; this.hint = ''; this.job = null; }
  private clock?: ReturnType<typeof setTimeout>;
  private waited = 0;
  static styles = [tokens, kitStyles, css`
    :host { display: block; } :host([hidden]) { display: none; }
    .j { display: flex; gap: 10px; align-items: flex-start; padding: 10px 12px; border-radius: var(--radius-md); background: var(--surface-2); font-size: 13.5px; color: var(--text-2); }
    .j.bad { background: color-mix(in srgb, var(--danger) 12%, transparent); color: var(--text-1); } .t { flex: 1; min-width: 0; overflow-wrap: anywhere; } .t small { display: block; color: var(--text-3); font-size: 12.5px; margin-top: 2px; }
    .bar { display: block; height: 4px; border-radius: 99px; background: var(--surface-3); overflow: hidden; margin-top: 7px; } .bar span { display: block; height: 100%; background: var(--accent); transition: width .3s; }
    .spin { animation: spin 1s linear infinite; } @keyframes spin { to { transform: rotate(360deg); } }
    @media (prefers-reduced-motion: reduce) { .spin { animation: none; } }`];

  connectedCallback() { super.connectedCallback(); void this.read(); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.clock); }

  /** Called by the page after it started the job: from now on it is looked at. */
  async again(): Promise<void> { this.waited = 3; await this.read(); }

  private async read(): Promise<void> {
    clearTimeout(this.clock);
    const host = hostOf(this), was = !!this.job?.running || this.waited > 0;
    if (!host || !this.path) return;
    const r = await host.api<Job>('GET', this.path, { optional: true });
    if (r.ok && r.data) this.job = r.data;
    if (!this.isConnected) return;
    if (this.job?.running) this.waited = 0;
    else if (this.waited > 0) this.waited--;
    if (this.job?.running || this.waited > 0) this.clock = setTimeout(() => void this.read(), 2000);
    else if (was && r.ok) this.dispatchEvent(new CustomEvent('finished', { detail: this.job, bubbles: true, composed: true }));
  }

  private when(iso: string): string {
    const d = new Date(iso), today = d.toDateString() === new Date().toDateString(), time = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
    return today ? tr('today at {0}', time) : `${d.toLocaleDateString(locale(), { day: 'numeric', month: 'short' })}, ${time}`;
  }

  render() {
    const j = this.job;
    if (!j || (!j.running && !j.finished_at)) return nothing;
    if (j.running) return html`<div class="j" role="status"><hxk-icon class="spin" name="refresh" size="17"></hxk-icon>
      <div class="t">${j.step || tr('Starting…')}${j.total ? html`<small>${tr('{0} of {1}', j.done, j.total)}</small><span class="bar"><span style="width:${Math.min(100, 100 * j.done / j.total)}%"></span></span>` : nothing}</div></div>`;
    const next = j.next_at ? tr('I try again {0}.', this.when(j.next_at)) : this.hint;
    return html`<div class="j ${j.error ? 'bad' : ''}" role=${j.error ? 'alert' : 'status'}><hxk-icon name=${j.error ? 'alert' : 'check'} size="17"></hxk-icon>
      <div class="t">${this.name ? `${this.name}: ` : ''}${j.error || j.result || tr('Done')}<small>${[tr('Last time {0}.', this.when(j.finished_at!)), next].filter(Boolean).join(' ')}</small></div><slot></slot></div>`;
  }
}
