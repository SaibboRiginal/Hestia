/**
 * <hygieia-today> — «Self care» (docs/work/2026-12-22-pages-redesign §3.12): this morning and tonight, one tick per step and why a step
 * is not for today; what is running out; how the skin is. Also a day of the past (`?data=`).
 */
import { HestiaElement, css, html, nothing, talkStyles, locale, tr } from '@hestia/webui-sdk';
import { careSide, careStyles, howLong } from './care';
import { API, addDays, call, dayLabel, hygieiaStyles, icon, localDay, productName, search, secs, STEP_STATE, today } from './util';

/** Wait timers survive page changes (one per step). */
const WAITS = 'waits';                                                       // written here, not yet sent
const timers: Record<string, number> = {};
const LOOK: Record<string, [string, number]> = { morning: ['sun', 5], evening: ['moon', 2], anytime: ['sparkle', 8] };
const FEEL: Array<[string, string]> = [['good', tr('skin::Good')], ['dry', tr('skin::Dry')], ['irritated', tr('skin::Irritated')]];

export class HygieiaToday extends HestiaElement {
  static properties = { ...HestiaElement.properties, plan: { state: true }, alerts: { state: true }, open: { state: true }, busy: { state: true }, date: { state: true },
    adhoc: { state: true }, products: { state: true }, q: { state: true }, beat: { state: true } };
  declare plan: any; declare alerts: any[]; declare open: string; declare busy: string; declare date: string;
  declare adhoc: boolean; declare products: any[] | null; declare q: string; declare beat: number;
  private clock: any = null;
  /** Showing today (not a day chosen from the past). */
  private live = true;
  static styles = [...HestiaElement.styles, talkStyles, hygieiaStyles, careStyles, css`
    .cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(270px, 1fr)); gap: 18px; align-items: start; } .colm { display: grid; gap: 16px; min-width: 0; }
    .rh { display: flex; gap: 13px; align-items: center; min-height: 48px; margin-bottom: 4px; width: 100%; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; } .rh b { display: block; font-size: 18px; line-height: 1.25; overflow-wrap: anywhere; } .rh small { color: var(--text-2); } .rh.shut { margin: 0; } .rh .w { flex: 1; min-width: 0; }
    .k { position: relative; width: 48px; height: 48px; border-radius: 15px; color: #fff; background: var(--c); } .ok { position: absolute; display: grid; place-items: center; width: 21px; height: 21px; border-radius: 50%; color: #fff; background: var(--success); } .k .ok { right: -6px; top: -6px; border: 2px solid var(--surface); }
    .who { display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 8px; margin-top: 12px; } .st { display: flex; flex-direction: column; align-items: center; gap: 2px; min-width: 0; }
    .sy { position: relative; flex: 1; width: 100%; display: flex; flex-direction: column; align-items: center; gap: 7px; padding: 10px 5px; border: 1.5px solid var(--border); border-radius: 17px; background: none; color: inherit; font: 500 13.5px/1.2 var(--font-sans); text-align: center; cursor: pointer; overflow-wrap: anywhere; } .sy[aria-checked=true] { border-color: var(--success); background: color-mix(in srgb, var(--success) 9%, transparent); } .sy:focus-visible { outline: 3px solid var(--focus-ring); }
    .sy .pic { width: 46px; border-radius: 14px; color: var(--c); background: color-mix(in srgb, var(--c) 14%, var(--surface)); } .sy .pic img { object-fit: contain; background: #fff; } .sy .ok { right: 6px; top: 6px; } .sy small { display: block; color: var(--text-2); font-weight: 400; font-size: 12.5px; margin-top: 2px; } .no { opacity: .55; border-style: dashed; }
    .end + .end { margin-top: 16px; } .end b { display: block; }
    @media (max-width: 860px) { .now { order: -1; } }`];
  constructor() { super(); this.plan = undefined; this.alerts = []; this.open = ''; this.busy = ''; this.date = today(); this.adhoc = false; this.products = null; this.q = ''; this.beat = 0; }
  connectedCallback() {
    super.connectedCallback();
    careSide(this.host, 'today');
    if (/^\d{4}-\d{2}-\d{2}$/.test(this.ctx?.query?.data || '')) { this.date = this.ctx.query.data; this.live = this.now; }
    void this.load(); this.onHost('refresh', () => this.load()); this.onHost('visible', () => this.load());
    this.clock = setInterval(() => { if (Object.keys(timers).length) this.beat = Date.now(); }, 1000);
  }
  disconnectedCallback() { super.disconnectedCallback(); clearInterval(this.clock); }
  private get now() { return this.date === today(); }
  private async load() {
    if (this.live && !this.now) { this.date = today(); this.open = ''; }          // left open past midnight: it is another day
    const day = this.date;
    const [p, a] = await Promise.all([this.host.api('GET', `${API}/today`, { query: { date: day } }), this.host.api('GET', `${API}/alerts`)]);
    if (day !== this.date) return;
    if (!p.ok) { this.plan ??= null; return; }
    this.plan = p.data; this.alerts = a.ok ? a.data.items || [] : [];
    careSide(this.host, 'today', p.data.menu);
  }
  private go(n: number) { const d = addDays(this.date, n); if (d > today()) return; this.date = d; this.live = this.now; this.plan = undefined; this.open = ''; void this.load(); }

  /** The day with what he marked without network: a tick that seems lost is made twice. */
  private get seen(): any {
    const p = this.plan, marks = this.host.waiting?.() ?? [];
    if (!p || !marks.length) return p;
    let { skin, routines } = p;
    for (const w of marks) {
      const day = w.body?.date || w.query.date || localDay(new Date(w.at));
      if (day !== this.date) continue;
      if (w.path === `${API}/skin`) { skin = w.body?.feel ?? null; continue; }
      const [, id, what] = /\/routines\/([^/]+)\/(tick|done|skip)$/.exec(w.path) ?? [];
      if (!id) continue;
      routines = routines.map((r: any) => {
        if (r.routine_id !== decodeURIComponent(id)) return r;
        if (what === 'skip') return { ...r, skipped_id: r.skipped_id || WAITS };
        const on = what === 'tick' ? w.body?.done !== false : w.method === 'POST', one = what === 'tick' && w.body?.step_id !== '*' ? w.body?.step_id : '';
        const steps = r.steps.map((s: any) => (one ? s.step_id === one : on ? s.include : true) ? { ...s, done: on } : s);
        const some = steps.length ? steps.some((s: any) => s.done) : on, all = some && steps.every((s: any) => s.done || !s.include);
        return { ...r, steps, log_id: some ? r.log_id || WAITS : null, complete: all, done_at: all ? r.done_at || w.at : null, skipped_id: some ? '' : r.skipped_id };
      });
    }
    return { ...p, skin, routines };
  }

  // ── what one can do ─────────────────────────────────────────────────
  private put(plan: any) { this.plan = { ...this.plan, routines: this.plan.routines.map((r: any) => r.routine_id === plan.routine_id ? plan : r) }; }
  private async tick(r: any, step: string, done: boolean) {
    this.busy = r.routine_id;
    const a = await call(this.host, 'POST', `${API}/routines/${r.routine_id}/tick`, { body: { step_id: step, done, date: this.date } });
    this.busy = '';
    if (!a.ok) { this.requestUpdate(); return; }
    this.put(a.data);
    if (step === '*' && done) this.host.toast(tr('Done: {0}', r.name), 'success', { label: tr('Undo'), run: () => this.restore(r) });
    void this.load();                                                      // a step done here can close one of another routine
  }
  /** «Undo» after «All done»: the ticks of before. */
  private async restore(r: any) {
    await call(this.host, 'DELETE', `${API}/routines/${r.routine_id}/done`, { query: { date: this.date } });
    for (const s of r.steps.filter((x: any) => x.done)) await call(this.host, 'POST', `${API}/routines/${r.routine_id}/tick`, { body: { step_id: s.step_id, done: true, date: this.date } });
    await this.load();
  }
  /** A routine without steps is one press, done or not. */
  private async whole(r: any) {
    const a = r.log_id ? await call(this.host, 'DELETE', `${API}/routines/${r.routine_id}/done`, { query: { date: this.date } }) : await call(this.host, 'POST', `${API}/routines/${r.routine_id}/done`, { body: { date: this.date } });
    if (a.ok) await this.load(); else this.requestUpdate();
  }
  private async skip(r: any) {
    const a = await call(this.host, 'POST', `${API}/routines/${r.routine_id}/skip`, { body: { date: this.date } });
    if (a.ok) { this.host.toast(tr('{0} skipped', r.name), 'neutral', { label: tr('Undo'), run: () => this.unskip(a.data.id) }); this.open = ''; await this.load(); }
    else { if (a.status === 202) this.open = ''; this.requestUpdate(); }
  }
  private async unskip(id: string) { await call(this.host, 'DELETE', `${API}/logs/${id}`); await this.load(); }
  private async feel(f: string) {
    const a = await call(this.host, 'PUT', `${API}/skin`, { body: { date: this.date, feel: this.seen.skin === f ? null : f } });
    if (a.ok) this.plan = { ...this.plan, skin: a.data.feel }; else this.requestUpdate();
  }
  private async again(a: any) {
    const r = await call(this.host, 'POST', `${API}/products/${a.product_id}/repurchase`, { body: {} });
    if (!r.ok) return;
    this.host.toast(tr('{0}: the new one is in stock', a.name), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'DELETE', `${API}/products/${r.data.id}`); await this.load(); } });
    await this.load();
  }
  private wait(key: string, seconds: number) {
    const end = timers[key] = Date.now() + seconds * 1000; this.beat = Date.now();
    setTimeout(() => {
      if (timers[key] !== end) return;                                    // stopped, or started again
      delete timers[key]; this.beat = Date.now();
      this.host.notify(tr('Self care'), tr('You can move to the next step'), { tag: 'hygieia-timer' });
      this.host.toast(tr('Wait over: next step'), 'info');
    }, seconds * 1000);
  }
  private async openAdhoc() {
    this.adhoc = true;
    if (!this.products) { const r = await this.host.api('GET', `${API}/products`, { query: { status: 'current' } }); this.products = r.ok ? r.data.items : []; }
  }
  private async use(p: any) {
    const r = await call(this.host, 'POST', `${API}/products/${p.id}/use`, { body: { date: this.date } });
    if (r.ok) this.host.toast(tr('{0} used', p.name), 'success', { label: tr('Undo'), run: async () => { await call(this.host, 'DELETE', `${API}/products/${p.id}/use`, { query: { date: this.date } }); await this.load(); } });
    this.adhoc = false; this.q = ''; await this.load();
  }

  // ── words ───────────────────────────────────────────────────────────
  /** For today or already begun; the others wait below, closed. */
  private active(r: any) { return !!r.log_id || ['due', 'suggested'].includes(r.state); }
  private left(r: any) { return r.steps.filter((s: any) => s.include && !s.done); }
  private get half() { return this.now && new Date().getHours() < 14 ? 'morning' : 'evening'; }
  private words(): [string, string] {
    const rs = this.seen.routines, todo = rs.filter((r: any) => this.active(r) && !r.complete && !r.skipped_id);
    if (!rs.length) return [tr('What do you use, and when?'), tr('Tell me your routine in one sentence, or build it here. No fixed times, just how often.')];
    if (!this.now) { const n = rs.filter((r: any) => r.log_id).length; return [n ? tr('What you did that day.') : tr('Nothing written on this day.'), '']; }
    const morning = rs.filter((r: any) => r.slot === 'morning' && this.active(r)), said = morning.length && morning.every((r: any) => r.complete) ? tr('The morning is already done.') : '';
    const r = todo.find((x: any) => x.slot === this.half) ?? (this.half === 'morning' ? todo.find((x: any) => x.slot === 'anytime') : todo.find((x: any) => x.slot !== 'morning'));
    if (!r) return todo.length ? [tr('Tonight there is nothing left.'), tr('This morning {0} was left.', todo[0].name)] : [rs.some((x: any) => x.complete) ? tr('All done for today.') : tr('Nothing planned for today.'), ''];
    const star = this.left(r).find((s: any) => s.cadence), n = this.left(r).length;
    const head = star ? (r.slot === 'evening' ? tr('Tonight there is {0}.', star.label) : r.slot === 'morning' ? tr('This morning there is {0}.', star.label) : tr('Today there is {0}.', star.label))
      : !n ? tr('Today there is {0}.', r.name) : n === 1 ? tr('One step left.') : r.slot === 'evening' ? tr('{0} steps for tonight.', n) : tr('{0} steps for this morning.', n);
    return [head, r.slot === 'evening' ? said : ''];
  }

  // ── drawing ─────────────────────────────────────────────────────────
  private step(r: any, s: any) {
    const key = `${r.routine_id}:${s.step_id}`, left = timers[key] ? (timers[key] - Date.now()) / 1000 : 0, off = !s.include && !s.done;
    const why = [s.reason || (s.include ? '' : STEP_STATE[s.state] || ''), s.include && s.cadence ? s.hint : '', s.amount, s.optional ? tr('optional') : '', s.note, ...(s.include ? s.warnings || [] : [])].filter(Boolean).join(' · ');
    const p = s.product;
    return html`<div class="st"><button class="sy ${off ? 'no' : ''}" role="checkbox" aria-checked=${!!s.done} ?disabled=${this.busy === r.routine_id} @click=${() => this.tick(r, s.step_id, !s.done)}>
        <span class="pic">${p?.photo ? html`<img alt="" loading="lazy" src=${this.host.image(`${API}/products/${p.id}/photo?size=thumb&v=${p.photo}`)}>` : html`<hxk-icon name="drop" size="20"></hxk-icon>`}</span>${s.done ? html`<span class="ok"><hxk-icon name="check" size="12"></hxk-icon></span>` : nothing}
        <span>${s.label}${why ? html`<small>${why}</small>` : nothing}</span></button>
      ${s.wait_seconds && this.now && !off ? (left > 0 ? html`<hxk-button size="sm" variant="ghost" icon="timer" @click=${() => { delete timers[key]; this.beat = Date.now(); }}>${secs(left)}</hxk-button>`
        : html`<hxk-button size="sm" variant="ghost" icon="timer" title=${tr('Start the wait before the next step')} @click=${() => this.wait(key, s.wait_seconds)}>${secs(s.wait_seconds)}</hxk-button>`) : nothing}</div>`;
  }
  private card(r: any) {
    const [name, colour] = LOOK[r.slot] ?? LOOK.anytime, shown = (this.active(r) && !r.skipped_id) || this.open === r.routine_id;
    const at = r.complete && r.done_at ? new Date(r.done_at).toLocaleTimeString(locale(), { hour: 'numeric', minute: '2-digit' }) : '';
    const sub = r.complete ? (this.now && at ? tr('done at {0}', at) : tr('all done')) : r.skipped_id ? tr('skipped today') : this.active(r) ? (r.minutes ? r.minutes === 1 ? tr('one minute') : tr('about {0} minutes', r.minutes) : r.hint) : r.reason || r.hint || tr('when you want');
    return html`<div class="card" style="--c:var(--cal-${colour})"><button class="rh ${shown ? '' : 'shut'}" aria-expanded=${shown} @click=${() => shown && this.open !== r.routine_id ? this.host.navigate('routine/' + r.routine_id) : (this.open = shown ? '' : r.routine_id)}>
        <span class="k"><hxk-icon name=${name} size="23"></hxk-icon>${r.complete ? html`<span class="ok"><hxk-icon name="check" size="12"></hxk-icon></span>` : nothing}</span><span class="w"><b>${r.name}</b><small>${sub}</small></span>
        <hxk-icon name=${shown && this.open !== r.routine_id ? 'chevron-right' : shown ? 'chevron-up' : 'chevron-down'} size="18" tone="muted"></hxk-icon></button>
      ${shown ? html`${r.steps.length ? html`<div class="who">${r.steps.map((s: any) => this.step(r, s))}</div>` : nothing}
        ${r.complete && r.steps.length ? nothing : html`<div class="acts">${r.steps.length ? html`<hxk-button variant="primary" ?loading=${this.busy === r.routine_id} @click=${() => this.tick(r, '*', true)}>${tr('All done')}</hxk-button>`
          : html`<hxk-button variant=${r.log_id ? 'default' : 'primary'} @click=${() => this.whole(r)}>${r.log_id ? tr('Undo') : tr('f::Done')}</hxk-button><hxk-button @click=${() => this.host.navigate('routine/' + r.routine_id)}>${tr('Add the steps')}</hxk-button>`}
          ${r.log_id ? nothing : r.skipped_id === WAITS ? nothing : r.skipped_id ? html`<hxk-button @click=${() => this.unskip(r.skipped_id)}>${tr("I'm not skipping it")}</hxk-button>` : html`<hxk-button @click=${() => this.skip(r)}>${r.slot === 'evening' && this.now ? tr("Not tonight") : tr('Not today')}</hxk-button>`}</div>`}` : nothing}</div>`;
  }
  private ending() {
    const out = this.alerts.filter(a => a.type === 'restock').slice(0, 2), old = this.alerts.filter(a => a.type === 'expiry').slice(0, 2);
    if (!this.now) return nothing;
    return html`${out.length ? html`<div class="card"><h2 style="margin-bottom:10px">${tr('Running out')}</h2>${out.map(a => html`<div class="end"><b class="click" @click=${() => this.host.navigate('products/' + a.product_id)}>${a.name}</b><span class="muted">${a.days == null ? tr('almost finished') : a.days <= 0 ? tr('it should be finished by now') : tr('it lasts you another {0}', howLong(a.days))}</span>
          <div class="acts"><hxk-button variant="primary" @click=${() => this.again(a)}>${tr('I bought it again')}</hxk-button><hxk-button @click=${() => this.host.say?.(tr('{0} is running out: find me another one to try, suited to me.', a.name), { product_id: a.product_id })}>${tr('Try another one')}</hxk-button></div></div>`)}</div>` : nothing}
      ${old.length ? html`<div class="card"><h2 style="margin-bottom:6px">${tr('Expiring')}</h2>${old.map(a => html`<button class="li" style="width:100%;border-width:0 0 1px;background:none;color:inherit;font:inherit;text-align:left" @click=${() => this.host.navigate('products/' + a.product_id)}><span class="grow">${a.text}</span><hxk-icon name="chevron-right" size="16"></hxk-icon></button>`)}</div>` : nothing}`;
  }
  private sheet() {
    const items = search(this.products || [], this.q, p => `${p.brand} ${p.name} ${p.category}`);
    return html`<hxk-dialog open heading=${tr('I used a product')} @close=${() => (this.adhoc = false)}><input class="in" style="width:100%" placeholder=${tr('Search…')} .value=${this.q} @input=${(e: any) => (this.q = e.target.value)}>
      ${this.products === null ? html`<hxk-state kind="loading"></hxk-state>` : html`<div class="list">${items.slice(0, 40).map(p => html`<div class="li" @click=${() => this.use(p)}><div class="grow"><b>${productName(p)}</b><div class="small muted">${tr('{0} uses', p.uses)}</div></div>${icon('plus', 16)}</div>`)}
        ${items.length ? nothing : html`<div class="empty">${tr('No product in use.')} <button class="link" @click=${() => this.host.navigate('products', { new: '1' })}>${tr('Add one')}</button></div>`}</div>`}</hxk-dialog>`;
  }
  render() {
    const p = this.seen;
    if (p === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (p === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const [heading, sub] = this.words(), of = (...slots: string[]) => p.routines.filter((r: any) => slots.includes(r.slot)).sort((a: any, b: any) => +this.active(b) - +this.active(a));
    const day = of('morning', 'anytime'), night = of('evening');
    return html`<div class="page">
      <hxk-hero kicker=${this.now ? tr('Self care') : dayLabel(this.date)} heading=${heading} sub=${sub}>
        <div class="row"><hxk-button variant="ghost" icon="chevron-left" title=${tr('Day before')} @click=${() => this.go(-1)}></hxk-button>
          <hxk-button variant="ghost" icon="chevron-right" title=${tr('Day after')} ?disabled=${this.now} @click=${() => this.go(1)}></hxk-button></div>
        ${p.routines.length ? html`<hxk-button @click=${() => this.openAdhoc()}>${tr('I used a product')}</hxk-button>` : nothing}</hxk-hero>
      <div class="cols">
        ${p.routines.length ? nothing : html`<div class="card"><h2>${tr('Your first routine')}</h2><p class="muted">${tr('For example «evening face: cleanser, retinol three times a week, cream». I work out which steps go on which day.')}</p>
          <div class="acts"><hxk-button variant="primary" @click=${() => this.host.navigate('routine', { new: '1' })}>${tr('Create a routine')}</hxk-button><hxk-button @click=${() => this.host.navigate('products', { new: '1' })}>${tr('Add a product')}</hxk-button></div></div>`}
        ${day.length ? html`<div class="colm ${this.half === 'morning' ? 'now' : ''}">${day.map((r: any) => this.card(r))}</div>` : nothing}
        ${night.length ? html`<div class="colm ${this.half === 'evening' ? 'now' : ''}">${night.map((r: any) => this.card(r))}</div>` : nothing}
        <div class="colm">${this.ending()}
          <div class="card"><h2 style="margin-bottom:12px">${this.now ? tr('How is your skin?') : tr('How your skin was')}</h2><div class="chips">${FEEL.map(([k, l]) => html`<button class="chip" aria-pressed=${p.skin === k} @click=${() => this.feel(k)}>${l}</button>`)}</div></div>
          ${(p.adhoc || []).length ? html`<div class="card"><h2 style="margin-bottom:8px">${tr('Used besides')}</h2>${p.adhoc.map((a: any) => html`<div>${icon('check', 14, 'success')} ${a.product}</div>`)}</div>` : nothing}</div></div>
      <hxk-say placeholder=${tr('The retinol reddened my skin…')} .hints=${{ page: 'selfcare', day: this.date }}></hxk-say>
      ${this.adhoc ? this.sheet() : nothing}
    </div>`;
  }
}
