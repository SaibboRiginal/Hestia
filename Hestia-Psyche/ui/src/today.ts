/**
 * <psyche-mood> — «Mood» (docs/work/2026-12-22-pages-redesign §3.14): five faces, one touch writes the day; words, causes and two lines only if
 * one feels like it. Also a day of the past (`?data=`). What the assistant wrote from chat is shown until it is read.
 */
import { HestiaElement, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { LEVELS, addDays, call, cap, dayName, face, level, moodSide, moodStyles, today, words } from './util';

export class PsycheMood extends HestiaElement {
  static properties = { ...HestiaElement.properties, day: { state: true }, data: { state: true }, opts: { state: true }, draft: { state: true }, fresh: { state: true }, writing: { state: true }, busy: { state: true } };
  declare day: string; declare data: any; declare opts: any; declare draft: any; declare fresh: boolean; declare writing: any; declare busy: boolean;
  static styles = [...HestiaElement.styles, talkStyles, moodStyles, css`.scale { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 14px; } .scale .chip { min-width: 40px; padding: 0; }`];
  constructor() { super(); this.day = today(); this.data = undefined; this.opts = { labels: [], causes: [] }; this.draft = {}; this.fresh = false; this.writing = null; this.busy = false; }
  connectedCallback() {
    super.connectedCallback();
    moodSide(this.host, 'mood');
    if (this.ctx?.query?.data) this.day = this.ctx.query.data;
    void call(this.host, 'GET', '/options').then(r => { if (r.ok) this.opts = r.data; });
    void this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load());
  }
  private async load() {
    const day = this.day, r = await call(this.host, 'GET', `/today?date=${day}`);
    if (day !== this.day) return;
    if (!r.ok) {                                                             // no network: a day never read is still to be written
      this.data ??= this.host.online ? null : { date: day, items: [], summary: null, recent: [], captured: null, entries: 0 };
      return;
    }
    this.data = r.data; moodSide(this.host, 'mood', r.data.entries);
  }
  private go(day: string) { if (day > today()) return; this.day = day; this.data = undefined; this.draft = {}; this.fresh = false; void this.load(); }
  /** What the page writes on: the last entry of the day, or a new one. */
  private get cur() { return this.fresh ? null : this.unsent ?? this.data?.items[0] ?? null; }
  /** What he wrote of this day without network, still to send. */
  private get unsent(): any {
    const w = (this.host.waiting?.() ?? []).filter((x: any) => x.method === 'POST' && x.path === '/api/mood' && x.body?.mood && x.body.date === this.day).at(-1);
    return w ? { id: '', labels: [], causes: [], ...w.body } : null;
  }
  private get now() { return this.day === today(); }
  private value(k: string) { return this.cur ? this.cur[k] : this.draft[k]; }

  // ── what one can do ─────────────────────────────────────────────────
  private async put(id: string, body: any) { const r = await call(this.host, 'PUT', `/${id}`, { ...body, seen: true }); if (r.ok) await this.load(); return r.ok; }
  private async pick(mood: number) {
    if (this.busy) return;
    const c = this.cur;
    if (c?.mood === mood) return;
    this.busy = true;
    if (c) { if (await this.put(c.id, { mood })) this.host.toast(tr('Changed'), 'success', { label: tr('Undo'), run: () => this.put(c.id, { mood: c.mood }) }); }
    else {
      const r = await call(this.host, 'POST', '', { ...this.draft, mood, source: 'webui', date: this.day });
      if (r.status === 202) { this.draft = {}; this.fresh = false; }        // no network: it waits on the device
      if (r.ok) {
        const kept = this.draft;
        this.draft = {}; this.fresh = false; this.host.event?.('mood_logged', { score: mood }); await this.load();
        this.host.toast(tr('Written'), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'DELETE', `/${r.data.id}`); this.draft = kept; await this.load(); } });
      }
    }
    this.busy = false;
  }
  private async toggle(k: 'labels' | 'causes', v: string) {
    const had: string[] = this.value(k) || [], next = had.includes(v) ? had.filter(x => x !== v) : [...had, v], c = this.cur;
    if (!c) { this.draft = { ...this.draft, [k]: next }; return; }
    this.data = { ...this.data, items: this.data.items.map((x: any) => x === c ? { ...x, [k]: next } : x) };        // at once; the answer confirms
    if (!await this.put(c.id, { [k]: next })) await this.load();
  }
  private async lines() {
    const w = this.writing, c = this.cur;
    this.writing = null;
    if (c) { if (await this.put(c.id, w)) this.host.toast(tr('Written'), 'success'); return; }
    this.draft = { ...this.draft, ...w };
    this.host.toast(tr('Now touch a face, and I write it all.'), 'info');
  }
  private async drop(e: any) {
    const r = await call(this.host, 'DELETE', `/${e.id}`);
    if (!r.ok) return;
    await this.load();
    this.host.toast(tr('Removed'), 'neutral', { label: tr('Undo'), run: async () => { await call(this.host, 'POST', '', { ...e, seen: true }); await this.load(); } });
  }

  // ── drawing ─────────────────────────────────────────────────────────
  private words(): [string, string] {
    const s = this.data.summary, light = tr('One touch is enough. The rest only if you feel like it.');
    if (!this.now) return s ? [tr('It went like this: {0}.', s.mood_word), ''] : [tr('How did it go?'), light];
    if (!s) return [new Date().getHours() >= 17 ? tr('How did today go?') : tr('How are you today?'), light];
    return [tr('Today: {0}.', s.mood_word), s.mood <= 2 ? tr('It happens. If you want to talk about it, I am here.') : words(s) ? cap(words(s)) + '.' : light];
  }
  private chips(k: 'labels' | 'causes', prefix: string) {
    const on: string[] = this.value(k) || [];
    return html`<div class="chips">${this.opts[k].map((v: string) => html`<button class="chip" aria-pressed=${on.includes(v)} @click=${() => this.toggle(k, v)}>${tr(`${prefix}::${v}`)}</button>`)}</div>`;
  }
  private scale(k: 'energy' | 'stress', name: string) {
    return html`<div class="scale"><span>${name}</span><div class="chips">${[1, 2, 3, 4, 5].map(n => html`<button class="chip" aria-pressed=${this.writing[k] === n} aria-label=${`${name} ${n}`} @click=${() => (this.writing = { ...this.writing, [k]: this.writing[k] === n ? null : n })}>${n}</button>`)}</div></div>`;
  }
  render() {
    const d = this.data;
    if (d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const c = this.cur, [heading, sub] = this.words(), told = d.captured;
    return html`<div class="page">
      <hxk-hero kicker=${this.now ? tr('Mood') : dayName(this.day)} heading=${heading} sub=${sub}><div class="row"><hxk-button variant="ghost" icon="chevron-left" title=${tr('Day before')} @click=${() => this.go(addDays(this.day, -1))}></hxk-button>
        <hxk-button variant="ghost" icon="chevron-right" title=${tr('Day after')} ?disabled=${this.now} @click=${() => this.go(addDays(this.day, 1))}></hxk-button></div></hxk-hero>
      <hx-board key="psyche/today" arrange><div class="card" data-block="how" data-name=${tr('Mood')} data-cells="7 1">
          <div class="faces">${LEVELS.map(l => html`<button class="face m${l.v}" aria-pressed=${c?.mood === l.v} @click=${() => this.pick(l.v)}>${face(l.v, 42)}${l.label}</button>`)}</div>
          <h3>${tr('You also feel…')}</h3>${this.chips('labels', 'mood')}
          <h3>${tr('Does something have to do with it?')}</h3>${this.chips('causes', 'cause')}
          ${this.value('note') ? html`<h3>${tr('Your two lines')}</h3><div style="white-space:pre-wrap;overflow-wrap:anywhere">${this.value('note')}</div>` : nothing}
          <div class="acts"><hxk-button @click=${() => (this.writing = { note: this.value('note') || '', energy: this.value('energy') ?? null, stress: this.value('stress') ?? null })}>${this.value('note') ? tr('Change the lines') : tr('I write two lines')}</hxk-button>
            ${c && this.now ? html`<hxk-button @click=${() => { this.fresh = true; this.draft = {}; }}>${tr('Now it goes differently')}</hxk-button>` : nothing}
            ${this.fresh && d.items.length ? html`<hxk-button variant="ghost" @click=${() => { this.fresh = false; this.draft = {}; }}>${tr('Leave it as it was')}</hxk-button>` : nothing}</div></div>
          ${told ? html`<div class="card" data-block="told" data-name=${tr('Mood')} data-cells="5 1"><div class="day">${face(told.mood, 30)}<span>${told.quote ? tr('{0}, in chat, you told me «{1}»: I wrote it down.', dayName(told.date), told.quote) : tr('{0}, in chat, you told me how you were: I wrote it down.', dayName(told.date))}</span></div>
            <div class="acts" style="margin-top:8px"><hxk-button @click=${() => this.put(told.id, {})}>${tr('All right')}</hxk-button><hxk-button @click=${() => this.drop(told)}>${tr('Take it away')}</hxk-button></div></div>` : nothing}
          <div class="card" data-block="days" data-name=${tr('The last days')} data-cells="5 1"><h2>${this.now ? tr('The last days') : tr('The days before')}</h2>${d.recent.length ? d.recent.map((x: any) => html`<button class="day" @click=${() => this.go(x.date)}>${face(x.mood, 30)}<span><b>${dayName(x.date)}</b><small>${words(x) || (x.said ? `«${x.said}»` : level(x.mood).label)}</small></span></button>`)
            : html`<p class="muted" style="margin:0">${tr('Nothing yet: a few days are enough to see how you are doing.')}</p>`}</div></hx-board>
      <hxk-say placeholder=${tr('Today I am in pieces, I slept badly…')} .hints=${{ page: 'mood', day: this.day }}></hxk-say>
      ${this.writing ? html`<hxk-dialog open heading=${tr('Two lines about the day')} @close=${() => (this.writing = null)}><hxk-field type="textarea" placeholder=${tr('What happened, what you want to remember')} .value=${this.writing.note} @change=${(e: any) => (this.writing = { ...this.writing, note: e.detail })}></hxk-field>
        ${this.scale('energy', tr('Energy'))}${this.scale('stress', tr('Stress'))}
        <div slot="footer" class="acts" style="margin:0"><hxk-button variant="primary" @click=${() => this.lines()}>${tr('Save')}</hxk-button></div></hxk-dialog>` : nothing}
    </div>`;
  }
}
