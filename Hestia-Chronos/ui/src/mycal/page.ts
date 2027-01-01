/**
 * <chronos-calendar> — the owner's calendar (docs/work/2026-12-22-pages-redesign §3.3): commitments, reminders, week plan,
 * deadlines, birthdays and holidays in one place. Three views, Days, Week and Month; it opens on the last one used, month
 * the first time. The small month and what to show are in the side bar. Reads and writes `/api/agenda/calendar`.
 */
import { HestiaElement, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { calStyles, segmented } from '../cal/ui';
import { API } from '../util';
import type { Seed } from './form';
import {
  type Calendar, type Thing, type View, addMonths, between, cap, clock, colorOf, dayLong, days, hhmm, iso, mins, monday, month, monthDays,
  monthLong, onDay, plus, rangeLabel, relative, timeOf, weekday, whole,
} from './model';

const HOUR = 46;
const SOON = 5;

export class ChronosCalendar extends HestiaElement {
  static properties = { ...HestiaElement.properties, view: { state: true }, day: { state: true }, data: { state: true }, error: { state: true },
    hidden_: { state: true }, open: { state: true }, form: { state: true }, busy: { state: true }, over: { state: true }, now: { state: true } };
  declare view: View; declare day: string; declare data: Calendar | null; declare error: string; declare hidden_: string[];
  declare open: { thing: Thing; rect: DOMRect } | null; declare form: Seed | null; declare busy: boolean; declare over: string; declare now: number;
  private dragged: { thing: Thing; day: string; grab: number } | null = null;
  private asked = 0;
  private timer = 0;

  static styles = [...HestiaElement.styles, calStyles, talkStyles, css`
    .nav { display: inline-flex; align-items: center; gap: 2px; }
    .seg { background: var(--surface-2); border-radius: var(--radius-lg); padding: 3px; } .seg button { padding: 7px 14px; border-radius: var(--radius-md); font-size: 14px; }
    .seg button[aria-checked=true] { font-weight: 600; }
    .panel { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-xl); min-width: 0; }
    .t { --t: color-mix(in srgb, var(--c) 74%, var(--text)); --b: color-mix(in srgb, var(--c) 15%, transparent); min-width: 0; text-align: left; }
    .t.past, .t.done { opacity: .55; } .t.skipped { opacity: .5; } .t.skipped b { text-decoration: line-through; }
    .t[draggable=true] { cursor: grab; }
    .t b { font-weight: 600; }

    /* month */
    .two { display: grid; grid-template-columns: minmax(0, 1.65fr) minmax(280px, 1fr); gap: 20px; align-items: start; }
    .mo { padding: 14px 16px 16px; }
    .mo .wd { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 6px; font-size: 12.5px; color: var(--text-3); text-align: center; padding-bottom: 8px; }
    .mo .g { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 6px; }
    .c { min-height: 92px; border-radius: var(--radius-md); background: color-mix(in srgb, var(--surface-2) 60%, transparent); padding: 5px; display: flex; flex-direction: column; gap: 3px;
         cursor: pointer; border: 1.5px solid transparent; overflow: hidden; }
    .c:hover { background: var(--surface-2); } .c.sel { border-color: color-mix(in srgb, var(--accent) 55%, transparent); } .c.over { background: var(--accent-soft); }
    .c.out { background: none; } .c.out .n { color: var(--text-3); font-weight: 400; }
    .n { font-size: 13px; font-weight: 600; width: 24px; height: 24px; display: grid; place-items: center; border-radius: 50%; flex: none; }
    .now .n { background: var(--accent); color: var(--accent-contrast); }
    .c .t { font-size: 11.5px; line-height: 1.25; padding: 2px 7px; border-radius: 6px; background: var(--b); color: var(--t); width: 100%; }
    .c .t b { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .c .m { font-size: 11px; color: var(--text-3); padding-left: 7px; }
    .dots { display: none; gap: 3px; justify-content: center; } .dots i { width: 5px; height: 5px; border-radius: 50%; background: var(--c); }

    /* a day as a list */
    .side { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
    .card { padding: 16px 18px; } .card h2 { font-size: 16.5px; display: flex; align-items: center; margin: 0 0 6px; min-height: 32px; } .card h2 span { flex: 1; }
    .l { display: grid; grid-template-columns: 52px 4px minmax(0, 1fr) auto; gap: 12px; width: 100%; padding: 8px 4px; border-radius: var(--radius-md); align-items: center; }
    .l:hover { background: var(--surface-2); }
    .l time { color: var(--text-3); font-size: 13.5px; font-variant-numeric: tabular-nums; } .l > i { align-self: stretch; min-height: 30px; border-radius: 3px; background: var(--c); }
    .l b { display: block; font-size: 14.5px; overflow-wrap: anywhere; } .l small { display: block; color: var(--text-3); font-size: 13px; overflow-wrap: anywhere; }
    .nowline { display: flex; align-items: center; margin: 3px 0; } .nowline::before { content: ''; flex: 1; height: 2px; background: var(--accent); }
    .nowline span { background: var(--accent); color: var(--accent-contrast); border-radius: 99px; padding: 3px 11px; font-size: 12.5px; font-weight: 600; }
    .free { color: var(--text-3); font-size: 13.5px; margin: 6px 0 0; }

    /* week */
    .wk { display: grid; grid-template-columns: 44px repeat(7, minmax(0, 1fr)); padding: 12px 10px 10px 4px; }
    .wk .h { text-align: center; padding-bottom: 8px; border-radius: var(--radius-md); } .wk .h small { display: block; color: var(--text-3); font-size: 12.5px; }
    .wk .h strong { display: inline-grid; place-items: center; font-size: 18px; min-width: 34px; height: 34px; border-radius: 50%; } .wk .h.now strong { background: var(--accent); color: var(--accent-contrast); }
    .wk .h.now small { color: var(--accent); }
    .wk .ad { padding: 0 4px 6px; display: flex; flex-direction: column; gap: 3px; min-width: 0; }
    .wk .ad .t { font-size: 12px; padding: 4px 9px; border-radius: 8px; background: var(--b); color: var(--t); } .wk .ad b { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .hours { position: relative; } .hours span { position: absolute; right: 10px; transform: translateY(-50%); font-size: 12px; color: var(--text-3); font-variant-numeric: tabular-nums; }
    .col { position: relative; border-left: 1px solid var(--border); border-top: 1px solid var(--border); cursor: cell;
           background-image: linear-gradient(var(--border) 1px, transparent 1px); background-size: 100% ${HOUR}px; background-position: 0 -1px; }
    .col.now { background-color: color-mix(in srgb, var(--accent) 5%, transparent); } .col.over { background-color: var(--accent-soft); }
    .col .t { position: absolute; border-radius: 9px; background: linear-gradient(var(--b), var(--b)), var(--surface); border-left: 4px solid var(--c); padding: 3px 7px; overflow: hidden; font-size: 12.5px; line-height: 1.25; display: flex; flex-direction: column; justify-content: flex-start; }
    .col .t.short { padding-block: 0; justify-content: center; } :is(.short, .one) b { white-space: nowrap; }
    .col .t b { display: block; overflow: hidden; text-overflow: ellipsis; } .col .t small { display: block; color: var(--text-2); font-size: 11.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .col .line { position: absolute; left: 0; right: 0; height: 2px; background: var(--accent); pointer-events: none; z-index: 1; } .col .line::before { content: ''; position: absolute; left: -5px; top: -4px; width: 10px; height: 10px; border-radius: 50%; background: var(--accent); }
    .strip { display: none; }

    /* days */
    .list { display: flex; flex-direction: column; gap: 12px; }
    .d { display: grid; grid-template-columns: 124px minmax(0, 1fr) auto; gap: 14px; padding: 14px 18px; align-items: center; } .d.over { background: var(--accent-soft); }
    .d .w { color: var(--text-3); font-size: 13.5px; } .d .w strong { display: block; font-size: 24px; color: var(--text); line-height: 1.15; } .d.now .w, .d.now .w strong { color: var(--accent); }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; }
    .chips .t { display: flex; gap: 9px; align-items: center; padding: 8px 14px 8px 9px; border-radius: var(--radius-lg); background: var(--b); max-width: 100%; }
    .chips .t > i { width: 4px; align-self: stretch; min-height: 30px; border-radius: 3px; background: var(--c); flex: none; } .chips .t span { min-width: 0; }
    .chips .t b { display: block; font-size: 14px; overflow-wrap: anywhere; } .chips .t small { display: block; color: var(--text-2); font-size: 13px; overflow-wrap: anywhere; }

    .pop { padding: 16px 18px 14px; } .pop h3 { font-size: 17px; margin: 0; overflow-wrap: anywhere; } .pop .k { display: flex; align-items: center; gap: 7px; font-size: 12.5px; color: var(--text-3); margin-bottom: 4px; }
    .pop .k i { width: 9px; height: 9px; border-radius: 3px; background: var(--c); } .pop p { margin: 5px 0 0; color: var(--text-2); font-size: 14px; white-space: pre-line; overflow-wrap: anywhere; }
    .pop .acts { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 14px; }

    @media (max-width: 1080px) { .two { grid-template-columns: minmax(0, 1fr); } }
    @media (max-width: 700px) {
      .seg button { padding: 7px 9px; } .nav { gap: 0; }
      .mo { padding: 10px 6px; } .mo .g { gap: 2px; } .c { min-height: 50px; padding: 3px 0; align-items: center; background: none; } .c .t, .c .m { display: none; } .c .dots { display: flex; }
      .c .n { width: 28px; height: 28px; font-size: 14.5px; }
      .wk { display: none; }
      .strip { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; }
      .strip button { display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 8px 0; border-radius: var(--radius-lg); font-size: 12px; color: var(--text-3); min-height: 62px; }
      .strip strong { font-size: 17px; color: var(--text); } .strip button[aria-pressed=true] { background: var(--accent); color: var(--accent-contrast); } .strip button[aria-pressed=true] strong { color: inherit; }
      .strip .dots { display: flex; min-height: 5px; } .strip [aria-pressed=true] .dots i { background: currentColor; }
      .d { grid-template-columns: 58px minmax(0, 1fr); padding: 12px 14px; gap: 10px; } .d .add { display: none; } .d .w { align-self: start; }
    }
    @media (min-width: 701px) { .phone { display: none; } }
  `];

  constructor() {
    super(); this.view = 'month'; this.day = iso(new Date()); this.data = null; this.error = ''; this.hidden_ = ['own']; this.open = null; this.form = null;
    this.busy = false; this.over = ''; this.now = this.minutes();
  }
  private minutes() { const d = new Date(); return d.getHours() * 60 + d.getMinutes(); }

  connectedCallback() {
    super.connectedCallback();
    this.view = this.host.config.get<View>('calendar_view', 'month');
    this.hidden_ = this.host.config.get<string[]>('calendar_hidden', ['own']);
    void this.load();
    this.onHost('refresh', () => this.load());
    this.onHost('visible', () => this.load());
    this.timer = window.setInterval(() => { const before = this.now; this.now = this.minutes(); if (this.now < before) void this.load(); }, 60_000);   // a new day
  }
  disconnectedCallback() { super.disconnectedCallback(); clearInterval(this.timer); }

  // ── data ────────────────────────────────────────────────────────────
  private range(): string[] {
    return this.view === 'month' ? monthDays(this.day) : this.view === 'week' ? days(monday(this.day), 7) : days(this.day, 10);
  }
  private async load() {
    const mine = ++this.asked, r = this.range();
    const a = await this.host.api<Calendar>('GET', `${API}/calendar`, { query: { start: r[0], end: r[r.length - 1], own: !this.hidden_.includes('own') } });
    if (mine !== this.asked) return;
    if (!a.ok) {      // days never read are not empty days
      this.error = a.status === 0 ? tr('Unavailable') : a.error || tr('Unavailable');
      if (this.data && (r[0] < this.data.first || r[r.length - 1] > this.data.last)) this.data = null;
      return;
    }
    this.error = ''; this.data = a.data; this.aside();
  }
  private get shown(): Thing[] { return (this.data?.items ?? []).filter(i => !this.hidden_.includes(i.layer)); }

  private aside() {
    const d = this.data;
    if (!d) return;
    this.host.side?.([
      { month: { day: this.day, marked: [...new Set(this.shown.filter(i => i.layer !== 'own').flatMap(i => days(i.first, Math.min(between(i.first, i.last), 60) + 1)))], pick: day => this.go(day) }, items: [] },
      { label: tr('What to show'), items: d.layers.map(l => ({ label: l.label, color: colorOf(l.id), checked: !this.hidden_.includes(l.id),
        count: this.hidden_.includes(l.id) ? 0 : d.items.filter(i => i.layer === l.id).length, run: () => this.toggleLayer(l.id) })) },
    ]);
  }
  private toggleLayer(id: string) {
    const off = this.hidden_.includes(id);
    this.hidden_ = off ? this.hidden_.filter(x => x !== id) : [...this.hidden_, id];
    void this.host.config.set('calendar_hidden', this.hidden_);
    this.aside();
    if (id === 'own' && off) void this.load();
  }

  private go(day: string) {
    const before = this.range(), old = this.day;
    this.day = day;
    if (this.view === 'days' ? day !== old : !before.includes(day) || (this.view === 'month' && month(day) !== month(old))) void this.load(); else this.aside();
  }
  private setView(v: View) { if (v === this.view) return; this.view = v; void this.host.config.set('calendar_view', v); void this.load(); }
  private step(n: number) {
    const today = iso(new Date());
    if (this.view === 'month') { const m = addMonths(this.day, n); this.go(month(m) === month(today) ? today : m); }
    else this.go(plus(this.day, n * 7));
  }

  // ── changes ─────────────────────────────────────────────────────────
  private async write(method: 'POST' | 'PATCH' | 'DELETE', opts: { body?: unknown; query?: Record<string, string> }): Promise<boolean> {
    this.busy = true;
    const r = await this.host.api(method, `${API}/calendar`, opts);
    this.busy = false;
    if (!r.ok) { this.host.toast(r.error || tr('Error'), 'danger'); return false; }
    await this.load();
    return true;
  }
  private async save(body: Record<string, any>) {
    const t = this.form?.thing;
    if (t) { if (await this.write('PATCH', { body: { id: t.id, ...(t.occurrence ? { occurrence: t.occurrence } : {}), ...body } })) this.form = null; return; }
    if (await this.write('POST', { body })) { this.form = null; this.go(String(body.start).slice(0, 10)); this.host.event?.('item_added', { what: body.title }); }
  }
  private async move(t: Thing, start: string, end: string | null) {
    const base = { id: t.id, ...(t.occurrence ? { occurrence: t.occurrence } : {}), all_day: t.all_day };
    const back = t.all_day ? { start: t.first, end: t.last } : { start: t.start, ...(t.end ? { end: t.end } : {}) };
    if (await this.write('PATCH', { body: { ...base, start, ...(end ? { end } : {}) } })) {
      this.host.toast(tr('{0}: moved', t.title), 'success', { label: tr('alt::Undo'), run: () => void this.write('PATCH', { body: { ...base, ...back } }) });
    }
  }
  /** Dropped on a day (and, in the week, at a height). */
  private drop(e: DragEvent, day: string, from?: number) {
    e.preventDefault(); this.over = '';
    const d = this.dragged; this.dragged = null;
    if (!d) return;
    const t = d.thing, shift = between(d.day, day);
    if (t.all_day) { if (shift) void this.move(t, plus(t.first, shift), plus(t.last, shift)); return; }
    const old = mins(t.start), begin = from === undefined ? old : Math.max(0, Math.min(1425, Math.round((from - d.grab) / 15) * 15));
    if (!shift && begin === old) return;
    const first = plus(t.first, shift), long = t.end ? between(t.first, t.end.slice(0, 10)) * 1440 + mins(t.end) - old : 0, stop = begin + long;
    void this.move(t, `${first}T${clock(begin)}`, t.end ? `${plus(first, Math.floor(stop / 1440))}T${clock(stop % 1440)}` : null);
  }
  private async discard(t: Thing) {
    this.open = null;
    const plan = t.layer === 'plan';
    if (!plan && !(await this.host.confirm(tr('Remove «{0}»?', t.title), t.source && t.source !== 'local' ? tr('It leaves your linked calendar too.') : ''
      , { label: tr('Remove'), danger: true }))) return;
    if (await this.write('DELETE', { query: { id: t.id, ...(t.occurrence ? { occurrence: t.occurrence } : {}) } })) this.host.toast(plan ? tr('{0}: skipped', t.title) : tr('{0}: removed', t.title), 'success');
  }

  // ── pieces ──────────────────────────────────────────────────────────
  private show(e: Event, thing: Thing) { e.stopPropagation(); this.open = { thing, rect: (e.currentTarget as HTMLElement).getBoundingClientRect() }; }
  private attrs(t: Thing) { return `--c:${colorOf(t.layer)}`; }
  private grab(e: DragEvent, thing: Thing, day: string) {
    e.stopPropagation();
    this.dragged = { thing, day, grab: ((e.clientY - (e.currentTarget as HTMLElement).getBoundingClientRect().top) / HOUR) * 60 };
    e.dataTransfer?.setData('text/plain', thing.title); if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move';
  }
  private thing(t: Thing, day: string, body: unknown, style = '', size = '') {
    return html`<button class="t ${t.state} ${size}" style="${this.attrs(t)};${style}" title=${t.title} draggable=${t.can.includes('move') ? 'true' : 'false'}
      @dragstart=${(e: DragEvent) => this.grab(e, t, day)} @dragend=${() => (this.over = '')} @click=${(e: Event) => this.show(e, t)}>${body}</button>`;
  }
  private dots(items: Thing[]) {
    return html`<span class="dots">${[...new Set(items.map(i => i.layer))].slice(0, 4).map(l => html`<i style="--c:${colorOf(l)}"></i>`)}</span>`;
  }
  private line(t: Thing, day: string, when: string) {
    return html`<button class="t l ${t.state}" style=${this.attrs(t)} @click=${(e: Event) => this.show(e, t)} title=${dayLong(day)}><time>${when}</time><i></i>
      <span><b>${t.title}</b>${t.detail ? html`<small>${t.detail}</small>` : nothing}</span>${t.state === 'done' ? html`<hxk-icon name="check" size="16" tone="success"></hxk-icon>` : nothing}</button>`;
  }
  private dayCard(day: string) {
    const d = this.data!, items = onDay(this.shown, day), next = day === d.today ? items.findIndex(i => (i.all_day ? i.layer === 'plan' : i.first === day && mins(i.start) > this.now)) : -1;
    const now = html`<div class="nowline"><span>${tr('Now')} ${clock(this.now)}</span></div>`;
    return html`<section class="panel card"><h2><span>${cap(day === d.today ? tr('Today, {0}', dayLong(day)) : dayLong(day))}</span>
        <hxk-button variant="ghost" size="sm" icon="plus" aria-label=${tr('Add')} title=${tr('Add')} @click=${() => (this.form = { day, from: this.soon(day) })}></hxk-button></h2>
      ${items.map((t, n) => html`${n === next ? now : nothing}${this.line(t, day, t.all_day ? '' : t.first === day ? hhmm(t.start) : '…')}`)}
      ${day === d.today && next < 0 && items.some(i => !i.all_day) ? now : nothing}
      ${d.free[day] || !items.length ? html`<p class="free">${d.free[day] || tr('Nothing on this day.')}</p>` : nothing}</section>`;
  }
  /** A sensible time for something new: the next hour today, nine o'clock on another day. */
  private soon(day: string) { return day === this.data?.today ? Math.min((Math.floor(this.now / 60) + 1) * 60, 1380) : 540; }

  private renderMonth() {
    const d = this.data!, all = this.range(), items = this.shown;
    const soon = items.filter(i => i.first > d.today && i.first !== this.day && ['commitments', 'deadlines', 'people'].includes(i.layer)).slice(0, SOON);
    return html`<div class="two"><section class="panel mo"><div class="wd">${all.slice(0, 7).map(x => html`<span>${weekday(x)}</span>`)}</div><div class="g">
      ${all.map(x => { const own = onDay(items, x), room = own.length > 3 ? 2 : 3;
        return html`<div class="c ${month(x) !== month(this.day) ? 'out' : ''} ${x === d.today ? 'now' : ''} ${x === this.day ? 'sel' : ''} ${this.over === x ? 'over' : ''}" role="button" tabindex="0"
          aria-label=${`${dayLong(x)}, ${own.length}`} @click=${() => (this.day = x, this.aside())} @dblclick=${() => (this.form = { day: x, from: this.soon(x) })}
          @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter' && e.target === e.currentTarget) { this.day = x; this.aside(); } }}
          @dragover=${(e: DragEvent) => { e.preventDefault(); if (this.over !== x) this.over = x; }} @drop=${(e: DragEvent) => this.drop(e, x)}>
          <span class="n">${Number(x.slice(8))}</span>${own.slice(0, room).map(t => this.thing(t, x, html`<b>${t.title}</b>`))}
          ${own.length > room ? html`<span class="m">${tr('{0} more', own.length - room)}</span>` : nothing}${this.dots(own)}</div>`; })}</div></section>
      <div class="side">${this.dayCard(this.day)}
        ${soon.length ? html`<section class="panel card"><h2><span>${tr('Coming up')}</span></h2>${soon.map(t => this.line(t, t.first, `${Number(t.first.slice(8))} ${weekday(t.first)}`))}</section>` : nothing}</div></div>`;
  }

  /** Things of a day next to each other when they overlap. */
  private columns(items: Thing[], day: string, from: number) {
    const boxes = items.map(t => ({ t, a: t.first < day ? 0 : mins(t.start), b: t.last > day ? 1440 : 0, col: 0, of: 1 }));
    for (const x of boxes) x.b = x.b || Math.max(x.a + 30, x.t.end ? (t => (mins(t) === 0 ? 1440 : mins(t)))(x.t.end) : 0);
    boxes.sort((x, y) => x.a - y.a || y.b - x.b);
    let group: typeof boxes = [], stop = -1;
    const close = () => { const n = Math.max(0, ...group.map(g => g.col)) + 1; group.forEach(g => (g.of = n)); group = []; };
    for (const x of boxes) {
      if (x.a >= stop) { close(); stop = -1; }
      const taken = new Set(group.filter(g => g.b > x.a).map(g => g.col));
      while (taken.has(x.col)) x.col++;
      group.push(x); stop = Math.max(stop, x.b);
    }
    close();
    return boxes.map(x => ({ ...x, style: `top:${((x.a - from) / 60) * HOUR + 1}px;height:${Math.max(24, ((x.b - x.a) / 60) * HOUR - 3)}px;left:calc(${(x.col / x.of) * 100}% + 3px);width:calc(${100 / x.of}% - 6px)` }));
  }
  private renderWeek() {
    const d = this.data!, all = this.range(), items = this.shown, timed = items.filter(i => !i.all_day);
    const from = Math.min(8, ...timed.map(i => (i.first === i.last ? Math.floor(mins(i.start) / 60) : 8))), to = Math.max(21, ...timed.map(i => (i.first === i.last && i.end ? Math.ceil(mins(i.end) / 60) : Math.floor(mins(i.start) / 60) + 1)));
    const hours = Array.from({ length: to - from }, (_, i) => from + i), y = (e: MouseEvent) => from * 60 + ((e.clientY - (e.currentTarget as HTMLElement).getBoundingClientRect().top) / HOUR) * 60;
    return html`<div class="strip">${all.map(x => html`<button aria-pressed=${x === this.day} @click=${() => (this.day = x, this.aside())}>${weekday(x)}<strong>${Number(x.slice(8))}</strong>${this.dots(onDay(items, x))}</button>`)}</div>
      <div class="phone">${this.dayCard(this.day)}</div>
      <section class="panel wk"><span></span>${all.map(x => html`<button class="h ${x === d.today ? 'now' : ''}" title=${dayLong(x)} @click=${() => { this.day = x; this.setView('days'); }}><small>${weekday(x)}</small><strong>${Number(x.slice(8))}</strong></button>`)}
        <span></span>${all.map(x => html`<div class="ad">${onDay(items, x).filter(i => i.all_day).map(t => this.thing(t, x, html`<b>${t.title}</b>`))}</div>`)}
        <div class="hours" style="height:${hours.length * HOUR}px">${hours.slice(1).map((h, i) => html`<span style="top:${(i + 1) * HOUR}px">${h}</span>`)}</div>
        ${all.map(x => html`<div class="col ${x === d.today ? 'now' : ''} ${this.over === x ? 'over' : ''}" title=${tr('Click to add')} @click=${(e: MouseEvent) => (this.form = { day: x, from: Math.floor(y(e) / 30) * 30 })}
            @dragover=${(e: DragEvent) => { e.preventDefault(); if (this.over !== x) this.over = x; }} @drop=${(e: DragEvent) => this.drop(e, x, y(e))}>
          ${this.columns(onDay(timed, x), x, from * 60).map(b => this.thing(b.t, x, html`<b>${b.t.title}</b>${b.b - b.a >= 45 ? html`<small>${hhmm(b.t.start)}${b.t.detail ? ` · ${b.t.detail}` : ''}</small>` : nothing}`, b.style, b.b - b.a < 45 ? 'short' : b.b - b.a < 80 ? 'one' : ''))}
          ${x === d.today && this.now >= from * 60 && this.now <= to * 60 ? html`<div class="line" style="top:${((this.now - from * 60) / 60) * HOUR}px"></div>` : nothing}</div>`)}</section>`;
  }

  private renderDays() {
    const d = this.data!, items = this.shown;
    return html`<div class="list">${this.range().map(x => { const own = onDay(items, x);
      return html`<section class="panel d ${x === d.today ? 'now' : ''} ${this.over === x ? 'over' : ''}" @dragover=${(e: DragEvent) => { e.preventDefault(); if (this.over !== x) this.over = x; }} @drop=${(e: DragEvent) => this.drop(e, x)}>
        <div class="w">${relative(x, d.today)}<strong>${Number(x.slice(8))}</strong></div>
        <div><div class="chips">${own.map(t => this.thing(t, x, html`<i></i><span><b>${t.title}</b><small>${[t.all_day ? whole(t) : hhmm(t.start), t.detail].filter(Boolean).join(' · ')}</small></span>`))}</div>
          ${d.free[x] || !own.length ? html`<p class="free">${d.free[x] || tr('Nothing on this day.')}</p>` : nothing}</div>
        <hxk-button class="add" variant="ghost" icon="plus" aria-label=${tr('Add')} title=${tr('Add')} @click=${() => (this.form = { day: x, from: this.soon(x) })}></hxk-button></section>`; })}</div>`;
  }

  private renderOpen() {
    if (!this.open) return nothing;
    const { thing: t, rect } = this.open, label = this.data?.layers.find(l => l.id === t.layer)?.label ?? '';
    const close = () => (this.open = null), many = t.first !== t.last;
    return html`<chronos-pop open .anchor=${rect} .width=${340} @close=${close}><div class="pop" style=${this.attrs(t)}>
      <div class="k"><i></i>${label}</div><h3>${t.title}</h3>
      <p>${cap(many ? `${dayLong(t.first)} – ${dayLong(t.last)}` : dayLong(t.first))}${t.all_day ? '' : `, ${timeOf(t)}`}</p>
      ${t.detail ? html`<p>${t.detail}</p>` : nothing}${t.note ? html`<p>${t.note}</p>` : nothing}
      <div class="acts">
        ${t.can.includes('edit') ? html`<hxk-button size="sm" variant="primary" icon="edit" @click=${() => { close(); this.form = { day: t.first, thing: t }; }}>${tr('Edit')}</hxk-button>` : nothing}
        ${t.module && t.page ? html`<hxk-button size="sm" variant=${t.can.includes('edit') ? 'ghost' : 'primary'} icon="external" @click=${() => { close(); this.host.navigate(t.page, {}, t.module); }}>${tr('Open')}</hxk-button>` : nothing}
        ${t.link ? html`<hxk-button size="sm" variant="ghost" icon="external" @click=${() => window.open(t.link, '_blank', 'noopener')}>${tr('In your calendar')}</hxk-button>` : nothing}
        ${t.can.includes('remove') ? html`<hxk-button size="sm" variant="ghost" icon=${t.layer === 'plan' ? 'skip' : 'trash'} @click=${() => this.discard(t)}>${t.layer === 'plan' ? tr('Skip') : tr('Remove')}</hxk-button>` : nothing}
      </div></div></chronos-pop>`;
  }

  render() {
    const d = this.data, r = this.range();
    if (!d) return html`<div class="page"><hxk-hero kicker=${tr('Calendar')} heading=${tr('Calendar')}></hxk-hero><hxk-state kind=${this.error ? 'offline' : 'loading'} text=${this.error} @retry=${() => this.load()}></hxk-state></div>`;
    const label = this.view === 'month' ? monthLong(this.day) : rangeLabel(r[0], r[r.length - 1]);
    return html`<div class="page">
      <hxk-hero kicker=${label} heading=${d.headline.text} sub=${d.headline.sub}>
        <span class="nav"><hxk-button variant="ghost" icon="chevron-left" aria-label=${tr('Before')} title=${tr('Before')} @click=${() => this.step(-1)}></hxk-button>
          <hxk-button variant="ghost" @click=${() => this.go(iso(new Date()))}>${tr('Today')}</hxk-button>
          <hxk-button variant="ghost" icon="chevron-right" aria-label=${tr('After')} title=${tr('After')} @click=${() => this.step(1)}></hxk-button></span>
        ${segmented<View>([{ value: 'days', label: tr('Days') }, { value: 'week', label: tr('Week') }, { value: 'month', label: tr('Month') }], this.view, v => this.setView(v))}
      </hxk-hero>
      ${this.view === 'month' ? this.renderMonth() : this.view === 'week' ? this.renderWeek() : this.renderDays()}
      <hxk-say about=${this.open?.thing.title || (this.view === 'days' ? cap(dayLong(this.day)) : '')} placeholder=${tr('Move the gym to tomorrow, note the dentist on Thursday at 10…')} .hints=${{ ...(this.open ? { open: this.open.thing.title, at: this.open.thing.start ?? '' } : {}), day: this.day, view: this.view }}></hxk-say>
      ${this.renderOpen()}
      <chronos-thing-form .seed=${this.form} .busy=${this.busy} @save=${(e: CustomEvent) => void this.save(e.detail)} @close=${() => (this.form = null)}></chronos-thing-form>
    </div>`;
  }
}
