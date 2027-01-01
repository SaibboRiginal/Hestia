/**
 * <athena-diary> — «Diary», the assistant's own page (docs/work/2026-12-22-pages-redesign §3.4): on the left she, how she
 * is and three numbers; on the right the day on one line of time: her questions first, with their buttons, then what she
 * did, told, learned and noticed, each with «Why?» when the reason is known. The days before open one after the other.
 * Under her figure, what she is doing in this moment, live; the jobs she did by herself with a model open in place, with the
 * words said (docs/work/2027-01-01-what-i-am-doing).
 * Reads GET /api/athena/diary?day= and /api/athena/doing; answers with POST /api/athena/diary/answer/{id}; undoes with /learning/{id}/undo.
 */
import { DoingNow, HestiaElement, clockTime, html, css, lasted, nothing, talkStyles, locale, tr } from '@hestia/webui-sdk';
import { API } from './util';

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const before = (day: string, n = 1) => { const d = new Date(`${day}T12:00:00`); d.setDate(d.getDate() - n); return iso(d); };
const COLOR: Record<string, string> = { ask: 'var(--accent)', did: 'var(--success)', learned: '#8b5cf6', noticed: '#8b5cf6', wrote: '#3b6fe0', job: 'var(--accent)', told: 'var(--text-3)' };
const TONE: Record<string, string> = { warning: 'var(--warning)', error: 'var(--danger)', critical: 'var(--danger)', success: 'var(--success)' };

/** The words of a chat message: no tags, no emoji. */
const plain = (text?: string) => (new DOMParser().parseFromString(text ?? '', 'text/html').body.textContent ?? '').replace(/\p{Extended_Pictographic}/gu, '').trim();

export class AthenaDiary extends HestiaElement {
  static properties = { ...HestiaElement.properties, days: { state: true }, error: { state: true }, open: { state: true }, busy: { state: true }, free: { state: true }, run: { state: true } };
  declare days: any[]; declare error: string; declare open: string; declare busy: string; declare free: Record<string, string>;
  /** The time chosen in an open job. */
  declare run: string;
  private now = new DoingNow(this, `${API}/doing`, () => { clearTimeout(this.soon); this.soon = setTimeout(() => void this.load(), 4000); });
  private soon?: ReturnType<typeof setTimeout>;

  static styles = [...HestiaElement.styles, talkStyles, css`
    .two { display: grid; grid-template-columns: minmax(230px, 300px) minmax(0, 1fr); gap: 18px; align-items: start; }
    .page > .two { margin-left: 0; padding-right: 0; }
    .me { text-align: center; padding: 22px 18px; position: sticky; top: 12px; }
    .seat { display: var(--assistant-seat, none); width: 150px; height: 214px; margin: 0 auto 10px; }
    h1 { font: 700 22px/1.25 var(--font-display, var(--font-sans)); letter-spacing: -.01em; }
    .me p { margin: 6px 0 0; color: var(--text-2); font-size: 14.5px; }
    .chip { display: inline-flex; align-items: center; gap: 7px; margin-top: 12px; padding: 5px 12px; border-radius: var(--radius-full); background: var(--surface-2); font-size: 13.5px; }
    .chip i { width: 8px; height: 8px; border-radius: 50%; background: var(--success); } .chip.low i { background: var(--warning); }
    .n { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-top: 18px; padding-top: 16px; border-top: 1px solid var(--border); }
    .n button { border: 0; background: none; font: inherit; color: inherit; padding: 4px; border-radius: var(--radius-md); cursor: pointer; } .n button:hover { background: var(--surface-2); }
    .n b { display: block; font-size: 20px; } .n small { color: var(--text-3); font-size: 12px; line-height: 1.3; display: block; }
    .days { display: flex; flex-direction: column; gap: 16px; }
    .day { padding: 18px 20px; } .day h2 { font-size: 16.5px; margin: 0 0 12px; }
    ol { list-style: none; margin: 0; padding: 0; }
    li { position: relative; padding: 0 0 18px 24px; } li:last-child { padding-bottom: 0; }
    li::before { content: ''; position: absolute; left: 0; top: 4px; width: 11px; height: 11px; border-radius: 50%; background: var(--c); }
    li::after { content: ''; position: absolute; left: 5px; top: 20px; bottom: -2px; width: 1px; background: var(--border-strong); } li:last-child::after { display: none; }
    time { font-size: 12.5px; color: var(--text-3); } .tx { font-size: 15px; line-height: 1.45; overflow-wrap: anywhere; white-space: pre-line; }
    .ask { margin-top: 5px; background: var(--accent-soft); border-radius: var(--radius-lg); padding: 12px 14px; }
    .acts { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 9px; }
    .why { border: 0; background: none; padding: 0; margin-left: 6px; font: inherit; font-size: 13.5px; color: var(--accent); cursor: pointer; white-space: nowrap; } .why:hover { text-decoration: underline; }
    .reason { margin-top: 5px; font-size: 13.5px; color: var(--text-2); overflow-wrap: anywhere; } .ans { color: var(--text-3); font-size: 13px; }
    .free { display: flex; gap: 8px; margin-top: 9px; } .free input { flex: 1; min-width: 0; }
    .more { align-self: center; }
    .doing { display: block; width: 100%; margin-top: 16px; padding: 11px 13px; border: 1px solid color-mix(in srgb, var(--accent) 35%, transparent); border-radius: 16px; background: var(--accent-soft); color: inherit; font: inherit; font-size: 14px; line-height: 1.45; text-align: left; cursor: pointer; }
    .doing:focus-visible { outline: 3px solid var(--focus-ring); } .doing b { display: flex; align-items: center; gap: 8px; } .doing b i { width: 9px; height: 9px; border-radius: 50%; background: var(--accent); flex: none; animation: breathe 1.6s infinite; } @keyframes breathe { 50% { opacity: .35; } }
    .doing span { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; margin-top: 4px; color: var(--text-2); overflow-wrap: anywhere; } .doing small { display: block; margin-top: 4px; color: var(--text-3); font-size: 12.5px; }
    .in { margin-top: 9px; padding: 13px 14px; border: 1px solid var(--border); border-radius: 16px; background: var(--bg-subtle); } .times { display: flex; gap: 6px; overflow-x: auto; margin-bottom: 10px; padding-bottom: 2px; }
    .times button { flex: none; min-height: 32px; padding: 0 11px; border: 1px solid var(--border-strong); border-radius: 99px; background: none; color: var(--text-2); font: inherit; font-size: 13px; cursor: pointer; } .times [aria-pressed=true] { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); } .times .bad { border-color: var(--danger); }
    @media (prefers-reduced-motion: reduce) { .doing b i { animation: none; } }
    @media (max-width: 860px) {
      .two { grid-template-columns: minmax(0, 1fr); gap: 14px; } .page > .two { margin-top: 46px; }
      .me { position: static; display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 14px; text-align: left; padding: 14px 16px; }
      .seat { width: 78px; height: 104px; margin: 0; grid-row: 1; } .doing { grid-column: 1 / -1; margin-top: 12px; } .n { grid-column: 1 / -1; margin-top: 12px; padding-top: 12px; text-align: center; }
      .day { padding: 16px; }
    }
  `];

  constructor() { super(); this.days = []; this.error = ''; this.open = ''; this.busy = ''; this.free = {}; this.run = ''; }

  protected willUpdate() { this.now.watch(this.now.running[0]?.id ?? ''); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.soon); }

  connectedCallback() {
    super.connectedCallback();
    void this.load();
    for (const e of ['refresh', 'visible', 'online'] as const) this.onHost(e, () => void this.load());
  }

  /** Today again (the days already open stay). */
  private async load() {
    const r = await this.host.api('GET', `${API}/diary`);
    if (!r.ok) { this.error = r.error || tr('Not available'); return; }
    this.error = '';
    this.days = [r.data, ...this.days.filter(d => d.day !== r.data.day)];
    // A quiet morning is not an empty page: yesterday is there too.
    if (this.days.length === 1 && r.data.entries.length < 4) void this.older();
  }

  private async older() {
    const last = this.days[this.days.length - 1]?.day;
    if (!last || this.busy === 'older') return;
    this.busy = 'older';
    const r = await this.host.api('GET', `${API}/diary`, { query: { day: before(last) } });
    this.busy = '';
    if (!r.ok) { this.host.toast(r.error || tr('Not available'), 'danger'); return; }
    if (!this.days.some(d => d.day === r.data.day)) this.days = [...this.days, r.data];
  }

  updated() { const s = this.renderRoot.querySelector<HTMLElement>('.seat'); if (s && s !== this.seat) { this.seat = s; this.host.seat?.(s); } }
  private seat: HTMLElement | null = null;

  private async answer(e: any, body: any, label: string) {
    this.busy = e.id;
    const r = await this.host.api('POST', `${API}/diary/answer/${encodeURIComponent(e.notice)}`, { body });
    this.busy = '';
    if (r.ok && r.data?.execute === 'command' && r.data.command) { this.host.navigate('commands', { command: String(r.data.command) }, 'mcp'); return; }
    if (!r.ok && r.status !== 409) { this.host.toast(r.error || tr('alt::Failed'), 'danger'); return; }
    this.host.toast(r.status === 409 ? tr('Already handled') : plain(r.data?.answer?.outcome_text) || label, 'success');
    void this.load();
  }

  private async undo(e: any) {
    this.busy = e.id;
    const r = await this.host.api('POST', `${API}/learning/${encodeURIComponent(e.undo)}/undo`);
    this.busy = '';
    if (!r.ok) { this.host.toast(r.error || tr('Not cancelled'), 'warning'); return; }
    this.host.toast(tr('Forgotten'), 'success');
    this.days = this.days.map(d => ({ ...d, entries: d.entries.filter((x: any) => x.id !== e.id) }));
  }

  private dayName(day: string) {
    if (day === iso(new Date())) return tr('Today');
    if (day === before(iso(new Date()))) return tr('Yesterday');
    const t = new Date(`${day}T12:00:00`).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' });
    return t[0].toUpperCase() + t.slice(1);
  }

  private at(e: any, today: boolean) {
    if (!e.at) return nothing;
    const d = new Date(e.at), t = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
    return html`<time>${today && iso(d) !== iso(new Date()) ? `${d.toLocaleDateString(locale(), { day: 'numeric', month: 'short' })}, ${t}` : t}</time>`;
  }

  private buttons(e: any) {
    const busy = this.busy === e.id, q = e.question;
    const link = e.link?.page ? html`<hxk-button size="sm" variant="ghost" @click=${() => this.host.navigate(e.link.page, e.link.params || {}, e.link.module || undefined)}>${tr('Show me')}</hxk-button>` : nothing;
    if (e.form || (q && q.multiple)) return html`<div class="acts"><hxk-button size="sm" variant="primary" @click=${() => this.host.navigate('notifications', { focus: e.notice }, 'hermes')}>${tr('Answer')}</hxk-button></div>`;
    const opts: any[] = q ? (q.options || []).map((o: any) => ({ label: o.label, body: { answer: o.value } })) : (e.actions || []).map((a: any) => ({ label: a.label, connection: a.connection, body: { action_id: a.id } }));
    const text = this.free[e.id] || '';
    return html`${opts.length ? html`<div class="acts">${opts.map((o, i) => html`<hxk-button size="sm" variant=${i ? 'secondary' : 'primary'} ?disabled=${busy} @click=${() => (o.connection ? this.host.openConnection(o.connection, true) : this.answer(e, o.body, o.label))}>${o.label}</hxk-button>`)}${link}</div>` : nothing}
      ${q && (q.allow_other || !opts.length) ? html`<form class="free" @submit=${(ev: Event) => { ev.preventDefault(); if (text.trim()) void this.answer(e, { answer: text.trim() }, tr('Answer sent')); }}>
        <input .value=${text} placeholder=${tr('Your answer')} aria-label=${tr('Your answer')} @input=${(ev: any) => (this.free = { ...this.free, [e.id]: ev.target.value })}>
        <hxk-button size="sm" ?disabled=${busy || !text.trim()} @click=${() => text.trim() && this.answer(e, { answer: text.trim() }, tr('Answer sent'))}>${tr('Send')}</hxk-button></form>` : nothing}`;
  }

  /** A job she did by herself: how it went, and the words said, in place. */
  private jobEntry(e: any, today: boolean) {
    const open = this.open === e.id, runs: any[] = e.runs, run = runs.find(r => r.id === this.run) ?? runs[0];
    const more = [e.area === e.text ? '' : e.area, e.model, runs.length > 1 ? tr('{0} times today', runs.length) : ''];
    if (!today) more[2] = runs.length > 1 ? tr('{0} times', runs.length) : '';
    return html`<li style="--c:${TONE[e.tone] || COLOR.job}">${this.at(e, today)}
      <div class="tx">${e.text}<button class="why" aria-expanded=${open} @click=${() => { this.open = open ? '' : e.id; this.run = ''; }}>${open ? tr('Close') : tr('What I did')}</button></div>
      <div class="ans">${more.filter(Boolean).join(' · ')}</div>${e.tone ? html`<div class="reason">${e.detail || tr('It did not work.')}</div>` : nothing}
      ${open ? html`<div class="in">${runs.length > 1 ? html`<div class="times" role="group" aria-label=${tr('Times')}>${runs.slice(0, 30).map(r => html`<button class=${r.ok ? '' : 'bad'} aria-pressed=${r.id === run.id} @click=${() => (this.run = r.id)}>${clockTime(r.at)}</button>`)}</div>` : nothing}
        <hxk-doing plain base=${`${API}/doing`} job=${run.id}></hxk-doing></div>` : nothing}</li>`;
  }

  /** What she is doing in this moment, as it is being written. */
  private doing() {
    const j = this.now.running[0];
    if (!j) return nothing;
    const words = (this.now.open ?? []).slice(-1)[0]?.answer?.replace(/\s+/g, ' ').slice(-220) ?? '';
    return html`<button class="doing" @click=${() => this.host.navigate('doing', { job: j.id }, 'oracle')}><b><i></i>${j.name}</b>${words ? html`<span>${words}</span>` : nothing}
      <small>${[j.model_label, j.status === 'waiting' ? tr('waiting for the model') : tr('for {0}', lasted(j))].filter(Boolean).join(' · ')}</small></button>`;
  }

  private entry(e: any, today: boolean) {
    if (e.kind === 'job') return this.jobEntry(e, today);
    const ask = e.kind === 'ask', shown = this.open === e.id;
    const why = e.why ? html`<button class="why" aria-expanded=${shown} @click=${() => (this.open = shown ? '' : e.id)}>${tr('Why?')}</button>` : nothing;
    const text = html`<div class="tx">${e.text}${why}</div>${shown ? html`<div class="reason">${e.why}</div>` : nothing}`;
    return html`<li style="--c:${TONE[e.tone] || COLOR[e.kind] || COLOR.told}">${this.at(e, today)}
      ${ask ? html`<div class="ask">${text}${this.buttons(e)}</div>` : html`${text}
        ${e.answer ? html`<div class="ans">${tr('You answered: {0}', e.answer)}</div>` : nothing}
        ${e.undo || e.kind === 'noticed' || e.link?.page ? html`<div class="acts">
          ${e.link?.page ? html`<hxk-button size="sm" @click=${() => this.host.navigate(e.link.page, e.link.params || {}, e.link.module || undefined)}>${tr('Show me')}</hxk-button>` : nothing}
          ${e.kind === 'noticed' ? html`<hxk-button size="sm" @click=${() => this.host.say?.(tr('You noticed this about me: «{0}». What can we do about it?', e.text))}>${tr("Let's talk about it")}</hxk-button>` : nothing}
          ${e.undo ? html`<hxk-button size="sm" variant="ghost" ?disabled=${this.busy === e.id} @click=${() => this.undo(e)}>${tr('Forget it')}</hxk-button>` : nothing}</div>` : nothing}`}</li>`;
  }

  private renderMe(me: any) {
    const known = me.known ?? '–', limits: string[] = me.limits || [];
    return html`<aside class="card me"><div class="seat" data-zoom=${this.ctx?.phone ? 1.15 : 1.6} aria-hidden="true"></div>
      <div><h1>${tr("Hi, I'm here.")}</h1><p>${me.line}</p>
        <span class="chip ${limits.length ? 'low' : ''}"><i></i>${limits.length ? limits.join(' · ') : tr('All good')}</span></div>${this.doing()}
      <div class="n"><button @click=${() => this.host.navigate('known')}><b>${known}</b><small>${tr('things I know about you')}</small></button>
        <button @click=${() => this.host.navigate('recap')}><b>${me.done}</b><small>${tr('done today by myself')}</small></button>
        <button @click=${() => this.host.navigate('noticed')}><b>${me.days}</b><small>${tr('days together')}</small></button></div></aside>`;
  }

  render() {
    if (this.error && !this.days.length) return html`<div class="page"><hxk-state kind="offline" text=${this.error} @retry=${() => this.load()}></hxk-state></div>`;
    if (!this.days.length) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    return html`<div class="page"><div class="two">
        ${this.renderMe(this.days[0].me || {})}
        <div class="days">${this.days.map((d, i) => { const list = [...(d.waiting || []), ...d.entries]; return html`<section class="card day"><h2>${this.dayName(d.day)}</h2>
            ${d.missing ? html`<p class="muted" style="margin:0">${tr("I can't read everything about this day right now.")}</p>` : nothing}
            ${d.missing && !list.length ? nothing : list.length ? html`<ol>${list.map(e => this.entry(e, !i))}</ol>` : html`<p class="muted" style="margin:0">${i ? tr('A quiet day: nothing to tell.') : tr('Nothing yet today: what I do appears here.')}</p>`}
            ${d.waiting_total > (d.waiting || []).length ? html`<hxk-button size="sm" variant="ghost" @click=${() => this.host.navigate('notifications', { filter: 'pending' }, 'hermes')}>${tr('See all my questions ({0})', d.waiting_total)}</hxk-button>` : nothing}</section>`; })}
          <hxk-button class="more" variant="ghost" ?loading=${this.busy === 'older'} @click=${() => this.older()}>${tr('The day before')}</hxk-button></div>
      </div>
      <hxk-say placeholder=${tr('Ask me why I did something, or correct me…')} .hints=${{ page: 'diary' }}></hxk-say></div>`;
  }
}
