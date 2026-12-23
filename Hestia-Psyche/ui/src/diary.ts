/** <psyche-diary> — «My diary» (§3.14): every entry by month, with the owner's words; it can be opened, removed and put back. */
import { HestiaElement, css, html, locale, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { at, call, cap, dayName, face, level, moodSide, moodStyles, words } from './util';

const FROM: Record<string, string> = { chat: tr('told in chat'), telegram: tr('from Telegram'), external: tr('from another assistant'), checkin: tr('from the evening question') };

export class PsycheDiary extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, q: { state: true }, shown: { state: true } };
  declare items: any[] | null | undefined; declare q: string; declare shown: number;
  static styles = [...HestiaElement.styles, talkStyles, moodStyles, css`.day { align-items: flex-start; padding: 10px 0; } .day + .day { border-top: 1px solid var(--border); } .said { margin-top: 3px; white-space: pre-wrap; } .find { width: min(420px, 100%); } .stack { display: grid; gap: 16px; }`];
  constructor() { super(); this.items = undefined; this.q = ''; this.shown = 60; }
  connectedCallback() { super.connectedCallback(); moodSide(this.host, 'diary'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() { const r = await call(this.host, 'GET', '/history?days=366'); if (r.ok) { this.items = r.data.items; moodSide(this.host, 'diary', this.items!.length); } else this.items ??= null; }
  private async drop(e: any) {
    if (!(await call(this.host, 'DELETE', `/${e.id}`)).ok) return;
    await this.load();
    this.host.toast(tr('Removed'), 'neutral', { label: tr('Undo'), run: async () => { await call(this.host, 'POST', '', { ...e, seen: true }); await this.load(); } });
  }
  render() {
    const all = this.items;
    if (all === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (all === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const q = this.q.trim().toLocaleLowerCase(), found = all.filter(e => !q || `${words(e)} ${e.note} ${e.quote} ${level(e.mood).label}`.toLocaleLowerCase().includes(q)), items = found.slice(0, this.shown);
    const month = (e: any) => cap(at(e.date).toLocaleDateString(locale(), { month: 'long', year: 'numeric' })), n = new Set(all.map(e => e.date)).size;
    return html`<div class="page"><hxk-hero kicker=${tr('Mood')} heading=${!n ? tr('Your diary is still empty.') : n === 1 ? tr('One day written.') : tr('{0} days written.', n)} sub=${n ? tr('Press a day to open it.') : tr('Tell me how you are, or touch a face on «Today».')}></hxk-hero>
      <div class="stack">${all.length > 12 ? html`<input class="find" placeholder=${tr('Search in the diary…')} .value=${this.q} @input=${(e: any) => { this.q = e.target.value; this.shown = 60; }}>` : nothing}
        ${[...new Set(items.map(month))].map(m => html`<div class="card"><h2>${m}</h2>${items.filter(e => month(e) === m).map(e => html`<div class="day">${face(e.mood, 30)}
          <span style="cursor:pointer" @click=${() => this.host.navigate('mood', { data: e.date })}><b>${dayName(e.date)}</b><small>${[level(e.mood).label, words(e), e.energy ? tr('energy {0} out of 5', e.energy) : '', e.stress ? tr('stress {0} out of 5', e.stress) : '', FROM[e.source]].filter(Boolean).join(' · ')}</small>
            ${e.note ? html`<div class="said">${e.note}</div>` : nothing}${e.quote ? html`<div class="said muted">«${e.quote}»</div>` : nothing}</span>
          <hxk-button size="sm" variant="ghost" icon="trash" title=${tr('Remove')} @click=${() => this.drop(e)}></hxk-button></div>`)}</div>`)}
        ${q && !found.length ? html`<p class="muted">${tr('No day speaks of «{0}».', this.q)}</p>` : nothing}
        ${found.length > this.shown ? html`<div><hxk-button @click=${() => (this.shown += 60)}>${tr('Show more')}</hxk-button></div>` : nothing}</div>
      <hxk-say placeholder=${tr('When was the last time I was calm?')} .hints=${{ page: 'mood', view: 'diary' }}></hxk-say></div>`;
  }
}
