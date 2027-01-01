/**
 * <athena-noticed> — «What I noticed» (docs/work/2026-12-22-pages-redesign §3.4): in sentences, never numbers to decipher:
 * the observations of the last two weeks, what moves together across the areas, what is worth a look now.
 * Reads GET /api/athena/signals (the same as the technical page «Signals»).
 */
import { HestiaElement, html, css, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { API, AREA_ICON, AREA_TONE, SEVERITY, ago, area } from './util';

export class AthenaNoticed extends HestiaElement {
  static properties = { ...HestiaElement.properties, data: { state: true }, error: { state: true }, open: { state: true } };
  declare data: any; declare error: string; declare open: string;

  static styles = [...HestiaElement.styles, talkStyles, css`
    .obs { display: flex; flex-direction: column; gap: 12px; } .o { display: flex; gap: 14px; padding: 16px 18px; } .o > div { flex: 1; min-width: 0; }
    .ic { width: 34px; height: 34px; flex: none; border-radius: 11px; display: grid; place-items: center; color: var(--c); background: color-mix(in srgb, var(--c) 16%, transparent); }
    .t { font-size: 15.5px; line-height: 1.45; overflow-wrap: anywhere; } .s { color: var(--text-3); font-size: 13px; margin-top: 3px; } .acts { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .why { margin-top: 6px; color: var(--text-2); font-size: 14px; }
    h2 { font-size: 16.5px; margin: 8px 0 0; }
    hx-board .card { padding: 16px 18px; } hx-board h2 { margin: 0 0 8px; }
    .l { display: flex; align-items: flex-start; gap: 10px; padding: 8px 0; font-size: 14.5px; line-height: 1.4; } .l > span:last-of-type { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .l .ic { width: 28px; height: 28px; border-radius: 9px; }
  `];

  constructor() { super(); this.data = null; this.error = ''; this.open = ''; }
  connectedCallback() { super.connectedCallback(); void this.load(); for (const e of ['refresh', 'visible'] as const) this.onHost(e, () => void this.load()); }
  private async load() {
    const r = await this.host.api('GET', `${API}/signals`, { query: { limit: 60, weeks: 12 } });
    if (!r.ok) { this.error = r.error || tr('Not available'); return; }
    this.error = ''; this.data = r.data;
  }

  private icon(d?: string) { const k = d && AREA_ICON[d] ? d : 'general'; return html`<span class="ic" style="--c:${AREA_TONE[k]}"><hxk-icon name=${k === 'general' ? 'eye' : AREA_ICON[k]} size="17"></hxk-icon></span>`; }

  /** A link between two weekly numbers, said in words. */
  private together(l: any) {
    const a = l.a_label, b = l.b_label;
    return l.lag ? (l.r > 0 ? tr('When «{0}» goes up, the week after «{1}» goes up too.', a, b) : tr('When «{0}» goes up, the week after «{1}» goes down.', a, b))
      : (l.r > 0 ? tr('«{0}» and «{1}» go up and down together.', a, b) : tr('When «{0}» goes up, «{1}» goes down.', a, b));
  }

  render() {
    if (this.error && !this.data) return html`<div class="page"><hxk-state kind="offline" text=${this.error} @retry=${() => this.load()}></hxk-state></div>`;
    if (!this.data) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    const obs: any[] = this.data.observations || [], links: any[] = this.data.links || [], now: any[] = (this.data.signals || []).slice(0, 8);
    const n = obs.length;
    return html`<div class="page">
      <hxk-hero kicker=${tr('What I noticed')} heading=${n ? (n === 1 ? tr('In these two weeks I noticed one thing.') : tr('In these two weeks I noticed {0} things.', n)) : tr("I haven't noticed anything special yet.")}
        sub=${n ? tr('Tell me which ones we should do something about.') : tr('I look at your weeks: when I see a habit or a change, I write it here.')}></hxk-hero>
      ${n ? html`<div class="obs">${obs.map(o => html`<section class="card o">${this.icon(o.domain)}<div>
          <div class="t">${o.text}</div><div class="s">${area(o.domain) ? `${area(o.domain)} · ` : ''}${ago(o.at)}</div>
          ${this.open === o.id ? html`<div class="why">${o.reasoning}</div>` : nothing}
          <div class="acts"><hxk-button size="sm" variant="primary" @click=${() => this.host.say?.(tr('You noticed this about me: «{0}». What can we do about it?', o.text))}>${tr("Let's talk about it")}</hxk-button>
            ${o.reasoning ? html`<hxk-button size="sm" variant="ghost" @click=${() => (this.open = this.open === o.id ? '' : o.id)}>${tr('Why?')}</hxk-button>` : nothing}</div></div></section>`)}</div>` : nothing}
      <hx-board key="athena/noticed" arrange>
        ${now.length ? html`<section class="card" data-block="now" data-name=${tr('Worth a look')} data-cells="6 1"><h2>${tr('Worth a look')}</h2>${now.map(s => html`<div class="l">${this.icon(s.domain)}<span>${s.text}${s.severity !== 'info' ? html` <hxk-badge tone=${(SEVERITY[s.severity] || SEVERITY.info).tone}>${(SEVERITY[s.severity] || SEVERITY.info).label}</hxk-badge>` : nothing}</span>
          ${s.page ? html`<hxk-button size="sm" variant="ghost" @click=${() => this.host.navigate(s.page, {}, s.module)}>${tr('Open')}</hxk-button>` : nothing}</div>`)}</section>` : nothing}
        ${links.length ? html`<section class="card" data-block="links" data-name=${tr('Things that go together')} data-cells="6 1"><h2>${tr('Things that go together')}</h2>${links.slice(0, 6).map(l => html`<div class="l">${this.icon()}<span>${this.together(l)}</span></div>`)}</section>` : nothing}
      </hx-board>
      <hxk-say placeholder=${tr('What have you noticed about how I sleep?')} .hints=${{ page: 'what I noticed' }}></hxk-say></div>`;
  }
}
