/**
 * <chronos-cal-editor> — create / edit an agenda item (title, type, time, recurrence, description, action).
 * `seed` opens it (null = closed). Events: cal-save (EditorResult), cal-ask (EditorAsk), close.
 * Ported from the WebUI's event-editor component.
 */
import { LitElement, css, html, nothing, tokens, kitStyles, tr } from '@hestia/webui-sdk';
import { type AgendaItem, type AgendaType, TYPE_META, fire, ownerLabel } from './models';
import { WEEKDAYS, WEEKDAY_LABELS, addMinutes, fromLocalInput, toLocalInput } from './date';
import { type Freq, type RepeatModel, buildRRule, describeRRule, emptyRepeat, firstTime, parseRRule } from './rrule';
import { calStyles, segmented } from './ui';

export interface EditorSeed {
  start: Date; end?: Date | null; type?: AgendaType; item?: AgendaItem; duplicate?: boolean;
  /** Natural-language quick add: fields Oracle understood (the user reviews them here). */
  prefill?: { title?: string; description?: string; recurrence?: string | null };
}
export interface EditorAsk { title: string; start: Date | null; end: Date | null; type: AgendaType; }
export interface EditorResult { key?: string; body: Record<string, unknown>; }
type Errors = { title?: string; start?: string; end?: string; body?: string };

const TYPES: AgendaType[] = ['event', 'task', 'job', 'window'];
const FREQS: { value: Freq; label: string }[] = [
  { value: 'none', label: tr('Doesn\'t repeat') }, { value: 'MINUTELY', label: tr('Every N minutes') }, { value: 'HOURLY', label: tr('Every N hours') },
  { value: 'DAILY', label: tr('Daily') }, { value: 'WEEKLY', label: tr('Weekly') }, { value: 'MONTHLY', label: tr('Monthly') },
  { value: 'YEARLY', label: tr('Yearly') }, { value: 'custom', label: tr('Custom rule (RRULE)') },
];

export const formStyles = css`
  .form { display: flex; flex-direction: column; gap: 14px; padding-bottom: 6px; }
  .f { display: flex; flex-direction: column; gap: 4px; }
  .f > span { font-size: 12px; color: var(--text-2); font-weight: 500; }
  .f > span b { color: var(--danger); }
  .f .hint { font-size: 12px; color: var(--text-3); } .f .er { font-size: 12px; color: var(--danger); }
  input:not([type=checkbox]), select, textarea { font: inherit; color: var(--text); background: var(--surface-2);
    border: 1px solid var(--border-strong); border-radius: var(--radius-sm); padding: 7px 10px; outline: none; width: 100%; min-width: 0; box-sizing: border-box; }
  input:focus, select:focus, textarea:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--focus-ring); }
  .mono { font-family: var(--font-mono); font-size: 12.5px; }
  .row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .inl { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--text-2); }
  .num { width: 74px !important; }
  @media (max-width: 640px) { .row2 { grid-template-columns: 1fr; } }
`;

export class ChronosCalEditor extends LitElement {
  static properties = { seed: { attribute: false }, f: { state: true }, rep: { state: true }, errors: { state: true } };
  declare seed: EditorSeed | null;
  declare f: { title: string; description: string; start: string; end: string; type: AgendaType;
               svc: string; method: string; path: string; body: string; flexFrom: string; flexTo: string };
  declare rep: RepeatModel; declare errors: Errors;
  private loadedFor: EditorSeed | null = null;
  static styles = [tokens, kitStyles, calStyles, formStyles, css`
    .title { font-size: 16px; padding: 10px 12px !important; }
    .rep { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    .rep select { width: auto; min-width: 220px; }
    .rep.end { margin-top: 8px; }
    .days { display: flex; gap: 5px; margin-top: 8px; flex-wrap: wrap; }
    .day { width: 42px; height: 30px; border-radius: 99px; border: 1px solid var(--border-strong); font-size: 12.5px; color: var(--text-2); }
    .day.on { background: var(--accent); border-color: var(--accent); color: var(--accent-contrast); }
    .row3 { display: grid; grid-template-columns: 1fr 110px 2fr; gap: 10px; margin-bottom: 10px; }
    .adv { border: 1px solid var(--border); border-radius: var(--radius-md); padding: 8px 12px; }
    .adv summary { cursor: pointer; font-size: 13px; color: var(--text-2); font-weight: 500; padding: 2px 0 6px; }
    .note { font-size: 12.5px; color: var(--text-3); background: var(--surface-2); padding: 8px 10px; border-radius: var(--radius-md); margin: 0; }
    .ask { margin-right: auto; }
    @media (max-width: 640px) { .row3 { grid-template-columns: 1fr; } }
  `];

  constructor() {
    super(); this.seed = null; this.errors = {}; this.rep = emptyRepeat();
    this.f = { title: '', description: '', start: '', end: '', type: 'event', svc: '', method: 'POST', path: '', body: '',
               flexFrom: '', flexTo: '' };
  }

  willUpdate() {
    const s = this.seed;
    if (!s || s === this.loadedFor) return;
    this.loadedFor = s;
    const it = s.item, dup = !!s.duplicate;
    const start = it && !dup ? firstTime(it.start_at, it.recurrence) : s.start;
    const end = it && !dup ? (it.end_at ? new Date(start.getTime() + new Date(it.end_at).getTime() - new Date(it.start_at).getTime()) : null)
      : (s.end ?? (it?.end_at ? new Date(s.start.getTime() + (new Date(it.end_at).getTime() - new Date(it.start_at).getTime())) : addMinutes(s.start, 60)));
    this.f = {
      title: it ? (dup ? tr('{0} (copy)', it.title) : it.title) : (s.prefill?.title ?? ''),
      description: it?.description ?? s.prefill?.description ?? '',
      start: toLocalInput(start), end: end ? toLocalInput(end) : '', type: it?.type ?? s.type ?? 'event',
      svc: it?.action?.service ?? '', method: it?.action?.method ?? 'POST', path: it?.action?.path ?? '',
      body: it?.action?.body ? JSON.stringify(it.action.body, null, 2) : '',
      flexFrom: String((it?.params as any)?.flex?.earliest ?? ''), flexTo: String((it?.params as any)?.flex?.latest ?? ''),
    };
    this.rep = parseRRule(it?.recurrence ?? s.prefill?.recurrence);
    this.errors = {};
  }

  private get editing() { return !!this.seed?.item && !this.seed?.duplicate; }
  private get needsEnd() { return this.f.type === 'window' || this.f.type === 'event'; }
  private set(k: keyof ChronosCalEditor['f'], v: string) { this.f = { ...this.f, [k]: v }; }

  private onStart(v: string) {   // keep the duration when the start moves
    const s = fromLocalInput(v), old = fromLocalInput(this.f.start), e = fromLocalInput(this.f.end);
    this.f = { ...this.f, start: v, end: s && old && e ? toLocalInput(new Date(e.getTime() + (s.getTime() - old.getTime()))) : this.f.end };
  }

  private patchRep(p: Partial<RepeatModel>) {
    const next = { ...this.rep, ...p } as RepeatModel;
    if (p.freq === 'WEEKLY' && !next.byday.length) {
      const d = fromLocalInput(this.f.start) ?? new Date();
      next.byday = [WEEKDAYS[(d.getDay() + 6) % 7]];
    }
    if (p.freq === 'custom' && !next.raw)
      next.raw = buildRRule({ ...this.rep, freq: (this.rep.freq === 'custom' ? 'DAILY' : this.rep.freq) as Freq }) ?? '';
    this.rep = next;
  }

  private toggleDay(d: string) {
    const r = this.rep, byday = r.byday.includes(d) ? r.byday.filter(x => x !== d) : [...r.byday, d];
    this.rep = { ...r, byday: byday.length ? byday : r.byday };
  }

  private ask() {
    fire(this, 'cal-ask', { title: this.f.title.trim(), start: fromLocalInput(this.f.start),
                            end: this.f.end ? fromLocalInput(this.f.end) : null, type: this.f.type } as EditorAsk);
  }

  private save(e?: Event) {
    e?.preventDefault();
    const f = this.f, errs: Errors = {};
    const start = fromLocalInput(f.start), end = this.needsEnd ? fromLocalInput(f.end) : null;
    if (!f.title.trim()) errs.title = tr('A title is needed');
    if (!start) errs.start = tr('Invalid date/time');
    if (f.type === 'window' && !end) errs.end = tr('A window needs its end');
    if (start && end && end <= start) errs.end = tr('The end must be after the start');
    let body: unknown = undefined;
    if (f.body.trim()) { try { body = JSON.parse(f.body); } catch { errs.body = tr('Invalid JSON'); } }
    this.errors = errs;
    if (Object.keys(errs).length) return;
    const action = (f.type === 'task' || f.type === 'job') && f.svc.trim() && f.path.trim()
      ? { ...this.seed?.item?.action, service: f.svc.trim(), path: f.path.trim(), method: f.method, body: body ?? null } : undefined;
    const recurrence = f.type === 'task' ? null : buildRRule(this.rep);
    const payload: Record<string, unknown> = { title: f.title.trim(), description: f.description.trim() || (this.editing ? '' : null),
      start_at: start!.toISOString(), end_at: end ? end.toISOString() : this.editing ? '' : null, recurrence: recurrence ?? '' };
    if (action) payload['action'] = action;
    if (f.type === 'job') {   // flexible time around the user's events (recap dossier §3.8): stored in params.flex
      const params: Record<string, unknown> = { ...(this.seed?.item?.params ?? {}) };
      if (f.flexFrom && f.flexTo) params['flex'] = { earliest: f.flexFrom, latest: f.flexTo };
      else delete params['flex'];
      payload['params'] = params;
    } else if (this.seed?.duplicate && this.seed.item?.params) payload['params'] = this.seed.item.params;   // a copy keeps the place and the rest
    const it = this.seed?.item;
    fire(this, 'cal-save', (this.editing && it ? { key: it.key, body: payload }
      : { body: { ...payload, type: f.type, recurrence: recurrence ?? null, owner: 'user', created_by: 'user' } }) as EditorResult);
  }

  private field(label: string, body: unknown, o: { req?: boolean; hint?: string; err?: string } = {}) {
    return html`<label class="f"><span>${label}${o.req ? html` <b>*</b>` : nothing}</span>${body}
      ${o.err ? html`<span class="er">${o.err}</span>` : o.hint ? html`<span class="hint">${o.hint}</span>` : nothing}</label>`;
  }

  render() {
    const s = this.seed, f = this.f, r = this.rep, er = this.errors;
    const series = this.editing && r.freq !== 'none';
    const typeOpts = TYPES.map(t => ({ value: t, label: TYPE_META[t].label, title: TYPE_META[t].hint }));
    return html`<chronos-dialog .open=${!!s} heading=${this.editing ? tr('alt::Edit item') : tr('New agenda item')} size="lg" @close=${() => fire(this, 'close')}>
      ${s ? html`<form class="form" @submit=${(e: Event) => this.save(e)}>
        ${this.field(tr('Title'), html`<input class="title" .value=${f.title} placeholder=${tr("E.g. Check the bank's emails")}
          @input=${(e: any) => this.set('title', e.target.value)}>`, { req: true, err: er.title })}
        ${this.field(tr('Type'), segmented(typeOpts, f.type, v => { if (!this.editing) this.set('type', v); }),
          { hint: this.editing ? tr('The type can\'t be changed: duplicate the item to create one of another type.') : TYPE_META[f.type].hint })}
        <div class="row2">
          ${this.field(series ? tr('Start of the streak') : tr('Start'), html`<input type="datetime-local" .value=${f.start}
            @change=${(e: any) => this.onStart(e.target.value)}>`,
            { req: true, err: er.start, hint: series ? tr("First occurrence of the rule: move it to change the time of all") : '' })}
          ${this.needsEnd ? this.field(tr('End'), html`<input type="datetime-local" .value=${f.end}
            @change=${(e: any) => this.set('end', e.target.value)}>`, { req: f.type === 'window', err: er.end }) : nothing}
        </div>
        ${f.type === 'task' ? nothing : this.field(tr('Repetition'), html`
          <div class="rep">
            <select @change=${(e: any) => this.patchRep({ freq: e.target.value })}>
              ${FREQS.map(o => html`<option value=${o.value} ?selected=${o.value === r.freq}>${o.label}</option>`)}</select>
            ${r.freq !== 'none' && r.freq !== 'custom' ? html`<span class="inl">${tr("every")} <input class="num" type="number" min="1" .value=${String(r.interval)}
              @change=${(e: any) => this.patchRep({ interval: +e.target.value || 1 })}></span>` : nothing}
          </div>
          ${r.freq === 'WEEKLY' ? html`<div class="days">${WEEKDAYS.map(d => html`<button type="button" class="day ${r.byday.includes(d) ? 'on' : ''}"
            @click=${() => this.toggleDay(d)}>${WEEKDAY_LABELS[d]}</button>`)}</div>` : nothing}
          ${r.freq === 'custom' ? html`<input class="mono" .value=${r.raw} placeholder="FREQ=WEEKLY;BYDAY=MO,WE;BYHOUR=3"
            @change=${(e: any) => this.patchRep({ raw: e.target.value })}>` : nothing}
          ${r.freq !== 'none' && r.freq !== 'custom' ? html`<div class="rep end">
            <span class="inl">${tr('End')}: <input type="date" style="width:auto" .value=${r.until || ''} @change=${(e: any) => this.patchRep({ until: e.target.value, count: null })}></span>
            <span class="inl">${tr("or after")} <input class="num" type="number" min="1" .value=${r.count ? String(r.count) : ''}
              @change=${(e: any) => this.patchRep({ count: +e.target.value || null, until: '' })}> ${tr("times")}</span></div>` : nothing}`,
          { hint: describeRRule(buildRRule(r)) })}
        ${f.type === 'job' && r.freq !== 'none' ? this.field(tr('Flexible time'), html`<div class="rep">
            <span class="inl">${tr("in")} <input type="time" style="width:auto" .value=${f.flexFrom} @change=${(e: any) => this.set('flexFrom', e.target.value)}></span>
            <span class="inl">${tr('and')} <input type="time" style="width:auto" .value=${f.flexTo} @change=${(e: any) => this.set('flexTo', e.target.value)}></span></div>`,
          { hint: f.flexFrom && f.flexTo ? tr('If at that time you have an appointment it starts right before or right after, inside this slot.')
            : tr('Optional: leave empty for a fixed time.') }) : nothing}
        ${this.field(tr('Description'), html`<textarea rows="3" .value=${f.description} @input=${(e: any) => this.set('description', e.target.value)}></textarea>`)}
        ${f.type === 'task' || f.type === 'job' ? html`<details class="adv" ?open=${!!f.svc}>
          <summary>${tr("Action to run (via Hub)")}</summary>
          <div class="row3">
            ${this.field(tr('Service'), html`<input .value=${f.svc} placeholder=${"scout"} @input=${(e: any) => this.set('svc', e.target.value)}>`)}
            ${this.field(tr('Method'), html`<select @change=${(e: any) => this.set('method', e.target.value)}>
              ${['POST', 'GET', 'PUT', 'PATCH', 'DELETE'].map(m => html`<option ?selected=${m === f.method}>${m}</option>`)}</select>`)}
            ${this.field(tr('Path'), html`<input class="mono" .value=${f.path} placeholder="/api/scout/cycle" @input=${(e: any) => this.set('path', e.target.value)}>`)}
          </div>
          ${this.field(tr('JSON body'), html`<textarea class="mono" rows="3" .value=${f.body} placeholder='{"trigger": "agenda"}'
            @input=${(e: any) => this.set('body', e.target.value)}></textarea>`, { err: er.body })}
        </details>` : nothing}
        ${this.editing && s.item?.created_by !== 'user' ? html`<p class="note">${tr("This item belongs to")} <b>${ownerLabel(s.item?.owner ?? '')}</b>${tr(": after your change the module won't overwrite it any more.")}</p>` : nothing}
        <button type="submit" hidden></button>
      </form>` : nothing}
      <div slot="footer" style="display:flex;gap:8px;width:100%;flex-wrap:wrap">
        ${this.editing ? nothing : html`<hxk-button class="ask" variant="ghost" icon="sparkle" title=${tr("Describe in words what you want: {assistant} creates the item")}
          @click=${() => this.ask()}>${tr("Ask {assistant}")}</hxk-button>`}
        <span style="flex:1"></span>
        <hxk-button variant="ghost" @click=${() => fire(this, 'close')}>${tr("Cancel")}</hxk-button>
        <hxk-button variant="primary" @click=${() => this.save()}>${this.editing ? tr('Save') : tr('Create')}</hxk-button>
      </div>
    </chronos-dialog>`;
  }
}
