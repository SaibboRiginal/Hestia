/**
 * Psyche («Mood») WebUI plugin (contract: docs/work/2026-10-17-client-plugins/SPEC.md §4). Pages, widget and quick action declared in
 * Hestia-Psyche/app/main.py.
 */
import { HestiaElement, css, definePlugin, html, nothing, tr } from '@hestia/webui-sdk';
import { PsycheDiary } from './diary';
import { PsycheMood } from './today';
import { PsycheTrend } from './trend';
import { LEVELS, call, dayName, face, level, moodStyles } from './util';

export class PsycheWidget extends HestiaElement {
  static properties = { ...HestiaElement.properties, data: { state: true } };
  declare data: any;
  static styles = [...HestiaElement.styles, moodStyles, css`:host { display: block; height: 100%; } .face { min-height: 48px; padding: 4px 0; } .week { display: flex; gap: 6px; }`];
  constructor() { super(); this.data = undefined; }
  connectedCallback() { super.connectedCallback(); this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load()); }
  async load() { const r = await call(this.host, 'GET', '/history?days=7'); this.data = r.ok ? r.data : null; }
  private async tap(mood: number) {
    const r = await call(this.host, 'POST', '/tap', { mood });
    if (!r.ok) return;
    this.host.event?.('mood_logged', { score: mood }); this.load();
    this.host.toast(tr('Written'), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'DELETE', `/${r.data.id}`); this.load(); } });
  }
  render() {
    if (this.data === undefined) return html`<hxk-state kind="loading"></hxk-state>`;
    if (this.data === null) return html`<hxk-state kind="offline" @retry=${() => this.load()}></hxk-state>`;
    const days = this.data.days || [], last = days[days.length - 1], today = last?.date === this.data.to ? last : null;
    return html`<div class="col" style="gap:10px">
      ${today ? html`<div class="row">${face(today.mood, 26)}<span>${tr('Today: {0}.', today.mood_word)}</span></div>`
        : html`<div class="faces">${LEVELS.map(l => html`<button class="face m${l.v}" title=${l.label} aria-label=${l.label} @click=${() => this.tap(l.v)}>${face(l.v, 24)}</button>`)}</div>`}
      ${this.ctx?.size !== 's' && days.length > 1 ? html`<div class="week">${days.map((d: any) => html`<span title=${`${dayName(d.date)}: ${level(d.mood).label}`}>${face(d.mood, 20)}</span>`)}</div>` : nothing}
    </div>`;
  }
}

definePlugin({ 'psyche-mood': PsycheMood, 'psyche-trend': PsycheTrend, 'psyche-diary': PsycheDiary, 'psyche-widget': PsycheWidget });
