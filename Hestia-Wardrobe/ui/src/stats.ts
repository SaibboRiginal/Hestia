/**
 * <wardrobe-stats> — composition (category, colour, season, style), value, forgotten pieces, gaps; usage numbers only
 * as hints because «Worn» is occasional (SPEC §4.3), with the optional goal on top.
 */
import { css, html, nothing, plural, tr } from '@hestia/webui-sdk';
import { API, WardrobeElement, img, money, relDays, wardrobeStyles, branded } from './util';

export class WardrobeStats extends WardrobeElement {
  static properties = { ...WardrobeElement.properties, s: { state: true } };
  declare s: any;
  static styles = [...WardrobeElement.styles, wardrobeStyles, css`
    .bars { display: flex; flex-direction: column; gap: 6px; }
    .b { display: grid; grid-template-columns: 120px 1fr 34px; gap: 8px; align-items: center; font-size: 13px; }
    .b .tr { height: 10px; border-radius: 6px; background: var(--surface-3); overflow: hidden; }
    .b .fl { height: 100%; border-radius: 6px; background: var(--accent); }
    .b .n { text-align: right; color: var(--text-2); font-variant-numeric: tabular-nums; }
  `];
  constructor() { super(); this.s = undefined; }
  protected async load() {
    const r = await this.host.api('GET', `${API}/stats`);
    this.s = r.ok ? r.data : this.s ?? null;
  }
  private bars(rows: any[], color = false) {
    const max = Math.max(1, ...rows.map(r => r.count));
    return html`<div class="bars">${rows.filter(r => r.count).map(r => html`<div class="b"><span class="truncate">${r.label}</span>
      <span class="tr"><span class="fl" style="display:block;width:${(r.count / max) * 100}%;${color && r.hex ? `background:${r.hex}` : ''}"></span></span>
      <span class="n">${r.count}</span></div>`)}</div>`;
  }
  render() {
    const s = this.s, g = this.m?.goal;
    if (s === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (s === null) return html`<div class="page"><hxk-state kind="error" text=${tr("Statistics not available now.")}></hxk-state></div>`;
    const t = s.totals, u = s.usage;
    return html`<div class="page">
      <hxk-page-head heading=${tr("Statistics")}>
        <hxk-button variant="ghost" icon="sparkle" @click=${() => this.host.assistant({ label: tr('Wardrobe'), prompt: tr('Look at my wardrobe: what am I missing and what could I give away?') })}>${tr("Ask for an opinion")}</hxk-button></hxk-page-head>
      <hxk-stat .items=${s.kpi.items}></hxk-stat>
      ${g ? html`<div class="card between"><div><h3>${tr("«Worn» goal")}</h3><div class="big">${g.done}<span class="muted" style="font-size:15px"> / ${g.times}</span></div>
          <div class="small muted">${g.hint}${g.met ? html` · <hxk-icon name="check" size=${12} tone="success"></hxk-icon> ${tr("done")}` : g.behind ? tr(' · a bit behind') : ''}</div></div>
          <hxk-button icon="check" @click=${() => this.host.navigate('outfit')}>${tr("Note an outfit")}</hxk-button></div>` : nothing}
      <hx-board key="wardrobe/stats" arrange>
        <div class="card col" data-block="category" data-name=${tr("By category")} data-cells="4 1"><h3>${tr("By category")}</h3>${this.bars(s.by_category)}</div>
        <div class="card col" data-block="colours" data-name=${tr("Main colours")} data-cells="4 1"><h3>${tr("Main colours")}</h3>${this.bars(s.by_color, true)}</div>
        <div class="card col" data-block="seasons" data-name=${tr("Seasons")} data-cells="4 1"><h3>${tr("Seasons")}</h3>${this.bars(s.by_season)}<span class="small muted">${tr("An item can fit more seasons.")}</span></div>
        ${s.by_style.length ? html`<div class="card col" data-block="style" data-name=${tr("Style")} data-cells="4 1"><h3>${tr("Style")}</h3>${this.bars(s.by_style.map((x: any) => ({ ...x, label: this.m?.vocabularies?.style?.find(v => v.key === x.key)?.label || x.label })))}</div>` : nothing}
      ${s.gaps.length ? html`<div class="card col" data-block="missing" data-name=${tr("What's missing")} data-cells="4 1"><h3>${tr("What's missing")}</h3>${s.gaps.map((x: string) => html`<div class="row"><hxk-icon name="pin" size="14"></hxk-icon>${x}</div>`)}</div>` : nothing}
      <div class="card col" data-block="forgotten" data-name=${tr("Forgotten")} data-cells="4 1"><div class="between"><h3>${tr("Forgotten")}</h3><span class="small muted">${plural(s.forgotten.length, 'garment', 'garments')}</span></div>
        ${s.forgotten.length ? html`<div class="list">${s.forgotten.slice(0, 30).map((f: any) => html`<div class="li" @click=${() => this.host.navigate('items/' + f.id)}>
            <span class="thumb">${img(this.host, f.photo, f.name)}</span><span class="grow truncate">${branded(f)}</span>
            <span class="small muted">${f.last_worn ? relDays(f.last_worn) : tr('never recorded')}</span></div>`)}</div>`
          : html`<div class="empty">${tr("Nothing forgotten.")}</div>`}</div>
      <div class="card col" data-block="usage" data-name=${tr("Usage (approximate)")} data-cells="12 1"><h3>${tr("Usage (approximate)")}</h3>
        ${!u.has_marks ? html`<div class="empty">${tr("Mark «Worn» only when you want: with a few marks here appear the most used items and the cost per use.")}</div>` : html`
          ${u.per_month.values.some((v: number) => v) ? html`<hxk-chart type="bar" .labels=${u.per_month.labels.map((l: string) => l.slice(5) + '/' + l.slice(2, 4))} .series=${[{ name: tr('Marks'), values: u.per_month.values }]} height="140"></hxk-chart>` : nothing}
          <div class="grid" style="--min:260px">
            <div class="col"><span class="small muted">${tr("Most worn")}</span>${u.most_worn.map((p: any) => html`<div class="li" @click=${() => this.host.navigate('items/' + p.id)}><span class="grow truncate">${branded(p)}</span><span class="small muted">${p.wears}×</span></div>`)}</div>
            ${u.cost_per_wear.length ? html`<div class="col"><span class="small muted">${tr("Cost per use")}</span>${u.cost_per_wear.map((p: any) => html`<div class="li" @click=${() => this.host.navigate('items/' + p.id)}>
              <span class="grow truncate">${branded(p)}</span><span class="small muted">${money(p.cost_per_wear, t.currency)} · ${p.wears}×</span></div>`)}</div>` : nothing}
          </div>
          <span class="small muted">${plural(u.never_marked, 'garment', 'garments')} ${tr("never recorded: normal if you don't record every day.")}</span>`}
      </div>
      </hx-board>
      <div class="row small muted"><span>${t.wishlist ? `${tr('{0} wished', t.wishlist)} · ` : ''}${t.marks} ${tr("records in total")}</span><span class="grow"></span>
        <button class="link" @click=${async () => { const r = await this.host.api('GET', `${API}/export`); if (r.ok) { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([r.data.text], { type: 'application/json' })); a.download = r.data.filename; a.click(); } }}>${tr("Export JSON")}</button></div>
    </div>`;
  }
}
