/**
 * Hera («People») WebUI plugin (contract: docs/work/2026-10-17-client-plugins/SPEC.md §4). Pages and widget declared in Hestia-Hera/app/main.py.
 */
import { HestiaElement, css, definePlugin, html, tr } from '@hestia/webui-sdk';
import { HeraDates, HeraGifts } from './lists';
import { HeraPeople, HeraPerson } from './people';
import { call, inDays, peopleStyles } from './util';
import { HeraCard, HeraGift, HeraThing } from './windows';

export class HeraSoonWidget extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true } };
  declare items: any[] | null | undefined;
  static styles = [...HestiaElement.styles, peopleStyles, css`:host { display: block; height: 100%; }`];
  constructor() { super(); this.items = undefined; }
  connectedCallback() { super.connectedCallback(); this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load()); }
  async load() { const r = await call(this.host, 'GET', '/upcoming'); this.items = r.ok ? r.data.items : null; this.markEmpty(!!this.items && !this.items.length); }
  render() {
    if (this.items === undefined) return html`<hxk-state kind="loading"></hxk-state>`;
    if (this.items === null) return html`<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state>`;
    const n = this.ctx?.size === 's' ? 1 : this.ctx?.size === 'm' ? 3 : 6;
    return html`<div class="col" style="gap:6px">
      ${this.items.length ? this.items.slice(0, n).map(s => html`<div class="small" style="display:flex;justify-content:space-between;gap:8px;cursor:pointer" @click=${() => this.host.navigate('person/' + s.person_id)}>
        <span class="truncate"><b>${s.person}</b> ${s.label.toLocaleLowerCase()}</span><span class="muted">${inDays(s.in_days)}</span></div>`)
        : html`<div class="small muted">${tr("Nothing in the next 30 days.")}</div>`}
    </div>`;
  }
}

definePlugin({ 'hera-people': HeraPeople, 'hera-person': HeraPerson, 'hera-dates': HeraDates, 'hera-gifts': HeraGifts, 'hera-soon-widget': HeraSoonWidget,
  'hera-card': HeraCard, 'hera-thing': HeraThing, 'hera-gift': HeraGift });
