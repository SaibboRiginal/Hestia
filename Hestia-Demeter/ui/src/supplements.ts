/**
 * <demeter-groups>      — the supplements of a day, by moment: one tap for the whole group, or a tap on the picture of each one he takes.
 * <demeter-supplements> — the cabinet: what he takes, what waits, what he had; each with its pack, what is left, prices and periods.
 */
import { HestiaElement, bought, css, html, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { API, TIMES, WEEK, call, dayShort, foodSide, foodStyles, hhmm, localDay, num } from './util';

const STATUS: Record<string, string> = { active: tr('I take it'), spare: tr('In the cabinet'), paused: tr('Paused'), finished: tr('Finished'), removed: tr('I stopped it') };
const LOOK: Record<string, [string, number]> = { morning: ['sun', 5], midday: ['bowl', 6], afternoon: ['cup', 7], evening: ['moon', 2], any: ['pill', 3], as_needed: ['pill', 8] };

/** From which hour a moment is the one of now. */
const STARTS: Record<string, number> = { midday: 11, afternoon: 15, evening: 18 };

const picStyles = css`
  .pic { width: 46px; height: 46px; flex: none; border-radius: 14px; overflow: hidden; display: grid; place-items: center; background: color-mix(in srgb, var(--c, var(--cal-3)) 14%, var(--surface)); color: var(--c, var(--cal-3)); } .pic img { width: 100%; height: 100%; object-fit: contain; background: #fff; }`;
const pic = (host: any, x: any, size = 'thumb') => html`<span class="pic">${x.photo ? html`<img alt="" loading="lazy" src=${host.image(`${API}/supplements/${x.id}/photo?size=${size}&v=${x.photo}`)}>` : html`<hxk-icon name="pill" size="20"></hxk-icon>`}</span>`;

/** The groups of the day with what he marked without network. */
export function groupsSeen(host: any, day: string, groups: any[]): any[] {
  const marks = (host.waiting?.() ?? []).filter((w: any) => (w.body?.date || w.query?.date || localDay(new Date(w.at))) === day);
  return marks.length ? groups.map(g => {
    let { items } = g;
    for (const w of marks) {
      const on = w.method === 'POST', b = w.body ?? w.query ?? {}, one = /\/supplements\/([^/]+)\/take$/.exec(w.path)?.[1];
      if (w.path === `${API}/supplements/groups/take` && (b.group || w.query?.group) === g.key) { items = items.map((x: any) => ({ ...x, taken: on && !(b.skip || []).includes(x.id) || on && x.taken })); }
      else if (one && one !== 'groups' && (b.moment || w.query?.moment || g.moment) === g.moment) items = items.map((x: any) => (x.id === decodeURIComponent(one) ? { ...x, taken: on } : x));
    }
    const taken = items.filter((x: any) => x.taken).length;
    return { ...g, items, taken, done: taken > 0 };
  }) : groups;
}

export class DemeterGroups extends HestiaElement {
  static properties = { ...HestiaElement.properties, day: {}, groups: { attribute: false }, more: { attribute: false }, open: { state: true }, busy: { state: true } };
  declare day: string; declare groups: any[]; declare more: any[]; declare open: string; declare busy: string;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles, picStyles, css`:host { display: grid; gap: 14px; }
    .g { padding: 16px 18px; } .hd { display: flex; align-items: center; gap: 13px; width: 100%; border: 0; background: none; padding: 0; color: inherit; font: inherit; text-align: left; cursor: pointer; min-height: 48px; }
    .ic { position: relative; width: 48px; height: 48px; flex: none; border-radius: 15px; display: grid; place-items: center; color: #fff; background: var(--c); } .ic .ok { position: absolute; right: -6px; top: -6px; width: 21px; height: 21px; border-radius: 50%; background: var(--success); border: 2px solid var(--surface); display: grid; place-items: center; }
    .hd .w { flex: 1; min-width: 0; } .hd b { font-size: 18px; display: block; } .hd small { color: var(--text-2); font-size: 14.5px; }
    .who { display: grid; grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); gap: 8px; margin-top: 14px; }
    .sy { position: relative; display: flex; flex-direction: column; align-items: center; gap: 7px; padding: 10px 4px; border: 1.5px solid var(--border); border-radius: 17px; background: none; color: inherit; font: 500 13.5px/1.2 var(--font-sans); text-align: center; cursor: pointer; min-width: 0; overflow-wrap: anywhere; } .sy[aria-checked=true] { border-color: var(--success); background: color-mix(in srgb, var(--success) 9%, transparent); } .sy .ok { position: absolute; right: 6px; top: 6px; width: 21px; height: 21px; border-radius: 50%; display: grid; place-items: center; color: #fff; background: var(--success); } .sy small { display: block; color: var(--text-2); font-weight: 400; font-size: 12.5px; } .sy small.low { color: var(--warning); } .sy:focus-visible { outline: 3px solid var(--focus-ring); }
    .go { width: 100%; margin-top: 13px; min-height: 50px; border: 0; border-radius: 15px; background: var(--accent); color: var(--accent-contrast); font: 650 17px var(--font-sans); cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 9px; } .ln { display: flex; gap: 10px; align-items: center; } .ln .hd { flex: 1; min-width: 0; } .go.sm { width: auto; margin: 0; min-height: 44px; padding: 0 17px; font-size: 15.5px; background: var(--accent-soft); color: var(--accent); flex: none; } .go.soft { background: var(--accent-soft); color: var(--accent); } .go:disabled { opacity: .6; }
    .rows { margin-top: 10px; } .tick { min-height: 54px; } .tick .grow { flex: 1; } .tick .n { display: block; overflow-wrap: anywhere; } .tick small.low { color: var(--warning); }
    .had { display: flex; align-items: center; gap: 8px; margin-top: 10px; color: var(--text-2); font-size: 15px; } .had span { flex: 1; }`];
  constructor() { super(); this.day = localDay(); this.groups = []; this.more = []; this.open = ''; this.busy = ''; }
  connectedCallback() { super.connectedCallback(); }
  private changed() { this.dispatchEvent(new CustomEvent('changed')); this.requestUpdate(); }
  private async all(g: any) {
    this.busy = g.key;
    const r = await call(this.host, 'POST', '/supplements/groups/take', { group: g.key, date: this.day, at: new Date().toISOString() });
    this.busy = '';
    if (r.ok) { this.open = ''; this.host.toast(tr('Written'), 'success', { label: tr('Undo'), run: () => this.undo(g) }); }
    this.changed();
  }
  private async undo(g: any) { await call(this.host, 'DELETE', '/supplements/groups/take', undefined, { group: g.key, date: this.day }); this.changed(); }
  /** One of them, by itself: written at once. The group stays open under the finger. */
  private async one(g: any, x: any) { this.open = g.key; await this.take(x, g.moment); }
  private async take(x: any, moment: string) {
    if (x.taken) await call(this.host, 'DELETE', `/supplements/${x.id}/take`, undefined, { date: this.day, moment });
    else await call(this.host, 'POST', `/supplements/${x.id}/take`, { date: this.day, moment, at: new Date().toISOString() });
    this.changed();
  }
  private low(x: any) { return x.days_left !== null && x.days_left !== undefined && x.days_left <= 7; }
  private symbol(g: any, x: any) {
    return html`<button class="sy" role="checkbox" aria-checked=${!!x.taken} @click=${() => void this.one(g, x)}>${pic(this.host, x)}${x.taken ? html`<span class="ok"><hxk-icon name="check" size="12"></hxk-icon></span>` : nothing}
      <span>${x.name}${this.low(x) ? html`<small class="low">${x.days_left ? x.days_left === 1 ? tr('1 day left') : tr('{0} days left', x.days_left) : tr('it is finished')}</small>` : x.dose ? html`<small>${x.dose}</small>` : nothing}</span></button>`;
  }
  private row(x: any, on: boolean, tap: () => void) {
    const low = this.low(x);
    return html`<button class="tick" role="checkbox" aria-checked=${on} @click=${tap}>${pic(this.host, x)}<span class="grow"><span class="n">${x.name}</span>
      <small class=${low ? 'low' : ''}>${[x.dose, x.training ? tr('if you train') : '', x.with_food ? tr('with food') : '', low ? (x.days_left ? x.days_left === 1 ? tr('1 day left') : tr('{0} days left', x.days_left) : tr('it is finished')) : ''].filter(Boolean).join(' · ')}</small></span><span class="o"><hxk-icon name="check" size="14"></hxk-icon></span></button>`;
  }
  render() {
    const groups = groupsSeen(this.host, this.day, this.groups || []), hour = new Date().getHours(), still = groups.filter(g => !g.done);
    // the group of now stands open with its pictures; the others are one line, with the same button, small
    const now = this.day === localDay() ? ([...still].reverse().find(g => (STARTS[g.moment] ?? 0) <= hour) ?? still[0])?.key : '';
    return html`${groups.map(g => {
      const wide = this.open === g.key || (!this.open && now === g.key), rest = g.items.length - g.taken, [icon, c] = LOOK[g.moment] ?? LOOK.any;
      return html`<div class="card g" style="--c:var(--cal-${c})"><div class="ln"><button class="hd" aria-expanded=${wide} @click=${() => { this.open = wide ? '-' : g.key; }}>
          <span class="ic"><hxk-icon name=${icon} size="23"></hxk-icon>${g.done ? html`<span class="ok"><hxk-icon name="check" size="12"></hxk-icon></span>` : nothing}</span>
          <span class="w"><b>${g.group || TIMES[g.moment]}</b><small>${g.done ? [g.at && this.day === localDay() ? tr('taken at {0}', hhmm(g.at)) : tr('taken'), rest ? g.items.filter((x: any) => x.taken).map((x: any) => x.name).join(', ') : ''].filter(Boolean).join(' · ') : g.items.map((x: any) => x.name).join(', ')}</small></span>
          <hxk-icon name=${wide ? 'chevron-up' : 'chevron-down'} size="18" tone="muted"></hxk-icon></button>${g.done || wide ? nothing : html`<button class="go sm" ?disabled=${!!this.busy} @click=${() => this.all(g)}>${g.items.length === 1 ? tr('Taken') : tr('alt::All taken')}</button>`}</div>
        ${!wide ? nothing : html`<div class="who">${g.items.map((x: any) => this.symbol(g, x))}</div>
          ${rest ? html`<button class="go ${g.taken ? 'soft' : ''}" ?disabled=${!!this.busy} @click=${() => this.all(g)}><hxk-icon name="check" size="19"></hxk-icon>${g.items.length === 1 ? tr('Taken') : g.taken ? tr('The others too') : tr('All taken')}</button>` : nothing}
          ${g.done ? html`<div class="had"><span></span><hxk-button size="sm" variant="ghost" icon="undo" @click=${() => this.undo(g)}>${tr('I did not take them')}</hxk-button></div>` : nothing}`}</div>`; })}
      ${this.more?.length ? html`<div class="card g"><h2>${tr('Only when needed')}</h2>${this.more.map(x => this.row(x, !!x.taken, () => void this.take(x, x.training ? x.moment : 'as_needed')))}</div>` : nothing}`;
  }
}

export class DemeterSupplements extends HestiaElement {
  static properties = { ...HestiaElement.properties, items: { state: true }, groups: { state: true }, today: { state: true }, draft: { state: true }, show: { state: true }, old: { state: true } };
  declare items: any[] | null | undefined; declare groups: any[]; declare today: any[]; declare draft: any; declare show: any; declare old: boolean;
  static styles = [...HestiaElement.styles, talkStyles, foodStyles, picStyles, css`
    .sp { display: flex; gap: 13px; align-items: center; padding: 11px 0; border: 0; border-bottom: 1px solid var(--border); width: 100%; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; min-height: 64px; } .sp:last-child { border: 0; } .sp .w { flex: 1; min-width: 0; } .sp b { display: block; overflow-wrap: anywhere; } .sp small { display: block; color: var(--text-2); } .sp .v { text-align: right; white-space: nowrap; color: var(--text-2); font-size: 14px; } .sp .v.low { color: var(--warning); font-weight: 650; }
    .big { width: 112px; height: 112px; border-radius: 22px; } .big .pic { width: 100%; height: 100%; border-radius: inherit; } .top { display: flex; gap: 16px; align-items: center; } .big { border: 0; padding: 0; background: none; cursor: pointer; flex: none; }
    .kv { display: flex; justify-content: space-between; gap: 14px; padding: 8px 0; border-top: 1px solid var(--border); } .kv span:first-child { color: var(--text-2); } .kv span:last-child { text-align: right; overflow-wrap: anywhere; } details { border-top: 1px solid var(--border); padding-top: 10px; } summary { cursor: pointer; font-weight: 600; padding: 6px 0; min-height: 36px; } details .form { margin-top: 10px; } h3 { margin: 16px 0 4px; font-size: 16px; }`];
  constructor() { super(); this.items = undefined; this.groups = []; this.today = []; this.draft = null; this.show = null; this.old = false; }
  connectedCallback() {
    super.connectedCallback(); foodSide(this.host, 'supplements');
    void this.load().then(() => { const id = this.ctx?.query?.id; if (id) this.show = this.items?.find(s => s.id === id) ?? null; if (this.ctx?.query?.new === '1') this.draft = { moments: ['morning'], days: [] }; });
    this.onHost('refresh', () => this.load());
  }
  private async load() {
    const r = await call(this.host, 'GET', '/supplements', undefined, { all: true });
    if (!r.ok) { this.items ??= null; return; }
    this.items = r.data.items; this.groups = r.data.groups; this.today = r.data.today;
    if (this.show) this.show = r.data.items.find((s: any) => s.id === this.show.id) ?? null;
    foodSide(this.host, 'supplements', this.groups.filter(g => !g.done).length);
  }
  private async put(s: any, body: any, said = tr('Saved')) { const r = await call(this.host, 'PUT', `/supplements/${s.id}`, body); if (r.ok) { this.host.toast(said, 'success'); await this.load(); } return r.ok; }
  private async save() {
    const d = this.draft, r = d.id ? await call(this.host, 'PUT', `/supplements/${d.id}`, d) : await call(this.host, 'POST', '/supplements', d);
    if (r.ok) { this.draft = null; this.host.toast(tr('Saved'), 'success'); await this.load(); if (!d.id) this.show = this.items?.find(s => s.id === r.data.id) ?? null; }
  }
  private async erase(s: any) { if (await this.host.confirm(tr('Delete?'), tr('«{0}» and its history disappear. To keep the history choose «Finished».', s.name), { label: tr('Delete'), danger: true })) { this.show = this.draft = null; await call(this.host, 'DELETE', `/supplements/${s.id}`); void this.load(); } }
  private async photo(s: any) { const [up] = await this.host.upload({ accept: 'image/*' }); if (up && (await call(this.host, 'POST', `/supplements/${s.id}/photo`, { photo: up })).ok) void this.load(); }
  /** «Morning · every day · with food». */
  private when(s: any) {
    return [s.as_needed ? tr('only when needed') : s.moments.map((m: string) => TIMES[m]).join(', '), s.as_needed ? '' : s.days?.length ? s.days.map((i: number) => WEEK[i]).join(' ') : s.training_days_only ? '' : tr('every day'), s.training_days_only ? tr('on workout days') : '', s.with_food ? tr('with food') : ''].filter(Boolean).join(' · ');
  }
  private period(p: any) { return p.to ? tr('{0} – {1}', p.from ? dayShort(p.from) : '…', dayShort(p.to)) : tr('since {0}', p.from ? dayShort(p.from) : '…'); }

  private editor() {
    const d = this.draft, set = (k: string, v: any) => { this.draft = { ...this.draft, [k]: v }; }, days: number[] = d.days || [], moments: string[] = d.moments || ['morning'];
    const f = (k: string, label: string, type = '', extra: any = {}) => html`<hxk-field label=${label} type=${type || 'text'} unit=${extra.unit || ''} placeholder=${extra.hint || ''} .options=${extra.options || []} .value=${d[k] ?? ''} @change=${(e: any) => set(k, e.detail)}></hxk-field>`;
    const mine = [...new Set((this.items || []).map(s => s.group).filter(Boolean))] as string[], first = d.links?.[0]?.url ?? '';
    return html`<hxk-dialog open heading=${d.id ? d.name : tr('New supplement')} @close=${() => (this.draft = null)}><div class="form">
      <div class="pair">${f('name', tr('Name'))}${f('brand', tr('Brand'))}</div>${f('dose', tr('Dose'), '', { hint: tr('E.g. 1 tablet') })}
      <span class="small muted">${tr('When (more than one if you take it more times)')}</span>
      <div class="chips">${Object.entries(TIMES).map(([k, v]) => html`<button class="chip" aria-pressed=${!d.as_needed && moments.includes(k)} @click=${() => { this.draft = { ...this.draft, as_needed: false, moments: moments.includes(k) && moments.length > 1 && !d.as_needed ? moments.filter(m => m !== k) : [...new Set([...moments, k])] }; }}>${v}</button>`)}
        <button class="chip" aria-pressed=${!!d.as_needed} @click=${() => set('as_needed', !d.as_needed)}>${tr('Only when needed')}</button></div>
      <div class="chips"><button class="chip" aria-pressed=${!!d.training_days_only} @click=${() => set('training_days_only', !d.training_days_only)}>${tr('Only on workout days')}</button>
        <button class="chip" aria-pressed=${!!d.with_food} @click=${() => set('with_food', !d.with_food)}>${tr('With food')}</button></div>
      ${f('group', tr('Your group (empty = by moment)'), '', { hint: mine.join(', ') || tr('E.g. Before the gym') })}
      ${mine.length ? html`<div class="chips">${mine.map(g => html`<button class="chip" aria-pressed=${d.group === g} @click=${() => set('group', d.group === g ? '' : g)}>${g}</button>`)}</div>` : nothing}
      <details ?open=${!!d.days?.length}><summary>${tr('Only some days')}</summary><div class="chips">${WEEK.map((w, i) => html`<button class="chip" aria-pressed=${days.includes(i)} @click=${() => set('days', days.includes(i) ? days.filter(x => x !== i) : [...days, i])}>${w}</button>`)}</div></details>
      <details><summary>${tr('The pack')}</summary><div class="form"><div class="pair">${f('size', tr('How many in the pack'), 'float')}${f('unit', tr('Of what'), '', { hint: tr('E.g. capsules') })}${f('per_dose', tr('How many at a time'), 'float')}${f('left', tr('How many left'), 'float')}</div>${f('expires_at', tr('Expires on'), 'date')}</div></details>
      <details><summary>${tr('Where and how much')}</summary><div class="form"><div class="pair">${f('price', tr('Price'), 'float', { unit: d.currency || '' })}${f('shop', tr('Shop'))}</div>${f('url', tr('Link'), '', { hint: 'https://' })}
        <hxk-field label=${tr('Another link')} placeholder="https://" .value=${first} @change=${(e: any) => set('links', [...(e.detail ? [{ url: e.detail }] : []), ...(d.links || []).slice(1)])}></hxk-field></div></details>
      <details><summary>${tr('State and notes')}</summary><div class="form"><div class="chips">${Object.entries(STATUS).map(([k, v]) => html`<button class="chip" aria-pressed=${(d.status || 'active') === k} @click=${() => set('status', k)}>${v}</button>`)}</div>
        <div class="pair">${f('started_on', tr('Started on'), 'date')}${f('ended_on', tr('Ended on'), 'date')}</div>
        ${f('start_after', tr('It starts when this one is finished'), 'enum', { options: [{ value: '', label: '—' }, ...(this.items || []).filter(s => s.id !== d.id && ['active', 'paused', 'spare'].includes(s.status)).map(s => ({ value: s.id, label: s.name }))] })}
        ${f('notes', tr('Notes'), 'textarea')}</div></details></div>
      <div slot="footer" class="acts" style="margin:0">${d.id ? html`<hxk-button variant="ghost" @click=${() => void this.erase(d)}>${tr('Delete')}</hxk-button>` : nothing}
        <hxk-button variant="primary" ?disabled=${!d.name?.trim()} @click=${() => this.save()}>${tr('Save')}</hxk-button></div></hxk-dialog>`;
  }
  private one() {
    const s = this.show, next = this.items?.find(x => x.start_after === s.id), after = this.items?.find(x => x.id === s.start_after), kv = (k: string, v: any) => v ? html`<div class="kv"><span>${k}</span><span>${v}</span></div>` : nothing;
    return html`<hxk-dialog open heading=${s.name} @close=${() => (this.show = null)}>
      <div class="top"><button class="big" title=${s.photo ? tr('Change the photo') : tr('Take a photo')} @click=${() => this.photo(s)}>${pic(this.host, s, 'medium')}</button><div><b>${[s.brand, s.dose].filter(Boolean).join(' · ') || STATUS[s.status]}</b><div class="muted">${this.when(s)}</div></div></div>
      <div style="margin-top:14px">${kv(tr('State'), STATUS[s.status])}${kv(tr('Group'), s.group)}
        ${kv(tr('What is left'), s.left === null ? '' : [`${num(s.left)}${s.size ? ` / ${num(s.size)}` : ''} ${s.unit || ''}`.trim(), s.days_left !== null ? tr('about {0} days left', s.days_left) : ''].filter(Boolean).join(' · '))}
        ${kv(tr('Expires on'), s.expires_at && dayShort(s.expires_at))}${kv(tr('It starts after'), after?.name)}${kv(tr('Then comes'), next?.name)}${kv(tr('When I took it'), s.periods.length ? s.periods.map((p: any) => html`<div>${this.period(p)}</div>`) : '')}${kv(tr('Notes'), s.notes)}</div>
      ${s.prices.length || s.url || s.links.length ? html`<h3>${tr('Where and how much')}</h3>${bought(s)}` : nothing}
      <div slot="footer" class="acts" style="margin:0">${s.status === 'active' ? html`<hxk-button variant="ghost" @click=${() => this.put(s, { status: 'paused' })}>${tr('Pause')}</hxk-button><hxk-button variant="ghost" @click=${() => this.put(s, { status: 'finished' })}>${tr("It's finished")}</hxk-button>`
          : html`<hxk-button variant="ghost" @click=${() => this.put(s, { status: 'active', start_after: '', ...(s.status === 'finished' && s.size ? { left: s.size } : {}) })}>${s.status === 'paused' ? tr('Resume') : s.status === 'spare' ? tr('I start it today') : tr('I bought it again')}</hxk-button>`}
        <hxk-button variant="primary" @click=${() => { this.draft = { ...s }; this.show = null; }}>${tr('Change')}</hxk-button></div></hxk-dialog>`;
  }
  private list(rows: any[], title: string) {
    return rows.length ? html`<div class="card"><h2>${title}</h2>${rows.map(s => html`<button class="sp" @click=${() => (this.show = s)}>${pic(this.host, s)}<span class="w"><b>${s.name}</b><small>${[s.brand, s.dose, ['active', 'paused'].includes(s.status) ? this.when(s) : s.periods.length ? this.period(s.periods[s.periods.length - 1]) : ''].filter(Boolean).join(' · ')}</small></span>
      ${s.status === 'active' ? s.days_left !== null ? html`<span class="v ${s.days_left <= 7 ? 'low' : ''}">${s.days_left === 1 ? tr('1 day') : tr('{0} days', s.days_left)}</span>` : nothing : html`<span class="v">${STATUS[s.status]}</span>`}</button>`)}</div>` : nothing;
  }
  render() {
    const all = this.items;
    if (all === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (all === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const of = (...st: string[]) => all.filter(s => st.includes(s.status)), on = of('active'), groups = groupsSeen(this.host, localDay(), this.groups), open = groups.filter(g => !g.done), had = of('finished', 'removed');
    const more = on.filter(s => s.as_needed).map(s => ({ ...s, taken: this.today.some(x => x.id === s.id && x.taken) }));
    return html`<div class="page">
      <hxk-hero kicker=${tr('Supplements')} heading=${!on.length ? tr('You take no supplement now.') : open.length ? tr('Still to take: {0}.', open.map(g => g.group || TIMES[g.moment].toLowerCase()).join(', ')) : groups.length ? tr('You took everything today.') : tr('Nothing to take today.')} sub=${tr('One tap for the whole group, or touch only what you take.')}>
        <hxk-button variant="primary" @click=${() => { this.draft = { moments: ['morning'], days: [] }; }}>${tr('Add')}</hxk-button></hxk-hero>
      <div class="split">${groups.length || more.length ? html`<demeter-groups .host=${this.host} .day=${localDay()} .groups=${this.groups} .more=${more} @changed=${() => this.load()}></demeter-groups>` : nothing}
        <div class="r">${this.list([...on, ...of('paused')], tr('What I take'))}${this.list(of('spare'), tr('In the cabinet'))}
          ${had.length ? this.old ? this.list(had, tr('What I had')) : html`<button class="link" @click=${() => (this.old = true)}>${tr('What I had ({0})', had.length)}</button>` : nothing}</div></div>
      <hxk-say placeholder=${tr('I take vitamin D every morning')} .hints=${{ page: 'food_supplements' }}></hxk-say>${this.show ? this.one() : nothing}${this.draft ? this.editor() : nothing}</div>`;
  }
}
