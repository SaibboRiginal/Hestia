import { LitElement, css, html, nothing } from 'lit';
import { tokens } from '../styles';
import { locale, tr } from '../i18n';

/** One limit that can be set on a service. `used` null = not known yet; `max` = what the service itself allows. */
export type ServiceLimit = { id: string; unit: 'percent' | 'requests' | 'dollars' | 'minutes' | 'characters'; label: string;
  used: number | null; max: number | null; limit: number | null; resets_at: string };

/** «at 14:05» today, «on 19/11 at 09:00» another day. */
export function atTime(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const time = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? tr('at {0}', time)
    : tr('on {0} at {1}', d.toLocaleDateString(locale(), { day: '2-digit', month: '2-digit' }), time);
}

/**
 * <hxk-limits> — how far a connected service may be used: one row per limit with what is used now, the same for every
 * kind of service (models, listening, voice). Dossier docs/work/2026-12-31-service-limits.
 *
 * Property: `windows` (ServiceLimit[]). Event: `limit-change` (detail = {id: number | null}, null = no limit).
 */
export class HxkLimits extends LitElement {
  static properties = { windows: { attribute: false } };
  declare windows: ServiceLimit[];

  constructor() { super(); this.windows = []; }

  static styles = [tokens, css`
    :host { display: flex; flex-direction: column; gap: 14px; }
    .lim { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 12px; align-items: center; } .lim b { font-size: 14.5px; font-weight: 600; }
    .lim label { display: inline-flex; align-items: center; gap: 6px; font-size: 13.5px; color: var(--text-2); }
    .lim input { font: inherit; width: 84px; box-sizing: border-box; appearance: textfield; padding: 6px 10px; border-radius: 10px; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); text-align: right; }
    .lim input::-webkit-inner-spin-button { appearance: none; margin: 0; }
    .lim input:focus-visible { outline: 3px solid var(--focus-ring); }
    .bar { grid-column: 1 / -1; position: relative; height: 7px; border-radius: 99px; background: var(--surface-3, var(--surface-2)); }
    .bar i { display: block; height: 100%; border-radius: 99px; background: var(--accent); }
    .bar u { position: absolute; top: -3px; width: 2px; height: 13px; background: var(--text); }
    .lim span { grid-column: 1 / -1; font-size: 13px; color: var(--text-3); }
  `];

  private used(w: ServiceLimit): string {
    if (w.used === null) return w.unit === 'minutes' || w.unit === 'characters' ? tr('Not known now.') : tr('Known after the first answer.');
    const n = (v: number, digits = 0) => v.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
    const what = w.unit === 'percent' ? tr('{0}% used', n(w.used)) : w.unit === 'dollars' ? tr('$ {0} so far', n(w.used, 2))
      : w.max ? tr('{0} of {1}', n(w.used), n(w.max)) : tr('{0} so far', n(w.used));
    return w.resets_at ? tr('{0}, starts again {1}', what, atTime(w.resets_at)) : what;
  }

  private change(w: ServiceLimit, e: Event) {
    const text = (e.target as HTMLInputElement).value.trim().replace(',', '.');
    this.dispatchEvent(new CustomEvent('limit-change', { detail: { [w.id]: text ? Number(text) : null }, bubbles: true, composed: true }));
  }

  render() {
    return this.windows.map(w => {
      const top = w.max || Math.max(w.limit || 0, w.used || 0) || 1, part = (v: number) => `${Math.min(100, 100 * v / top)}%`;
      return html`<div class="lim"><b>${w.label}</b>
        <label>${w.unit === 'dollars' ? tr('up to $') : tr('up to')}<input type="number" min="0" max=${w.unit === 'percent' ? 100 : nothing} step=${w.unit === 'dollars' ? 'any' : 1} inputmode="decimal"
          aria-label=${tr('Limit: {0}', w.label)} placeholder=${tr('none')} .value=${w.limit === null ? '' : String(w.limit)} @change=${(e: Event) => this.change(w, e)}>${w.unit === 'percent' ? '%' : nothing}</label>
        ${w.max || w.limit ? html`<div class="bar"><i style="width:${part(w.used || 0)}"></i>${w.limit ? html`<u style="left:calc(${part(w.limit)} - 1px)"></u>` : nothing}</div>` : nothing}
        <span>${this.used(w)}</span></div>`;
    });
  }
}
