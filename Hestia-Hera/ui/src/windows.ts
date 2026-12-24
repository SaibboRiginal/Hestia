/**
 * The windows of the space (docs/work/2026-12-22-pages-redesign §3.13): <hera-card> — a new person or who they are; <hera-thing> — one more
 * thing about a person (taste, to avoid, gift, to remember, date); <hera-gift> — what becomes of a gift. All say `done` (the person, or null).
 */
import { HestiaElement, css, html, nothing, tr } from '@hestia/webui-sdk';
import { RELATIONS, call, giftState, longDay, peopleStyles } from './util';

const done = (el: HTMLElement, p: any = null) => el.dispatchEvent(new CustomEvent('done', { detail: p }));
const enter = (run: () => unknown) => (e: KeyboardEvent) => { if (e.key === 'Enter' && !(e.composedPath()[0] instanceof HTMLTextAreaElement)) void run(); };

export class HeraCard extends HestiaElement {
  static properties = { ...HestiaElement.properties, person: { attribute: false }, d: { state: true }, busy: { state: true } };
  declare person: any; declare d: any; declare busy: boolean;
  static styles = [...HestiaElement.styles, peopleStyles];
  constructor() { super(); this.person = null; this.d = {}; this.busy = false; }
  connectedCallback() {
    super.connectedCallback();
    const p = this.person;
    this.d = p ? { name: p.name, relation: p.relation, detail: p.detail, contact_every_days: p.contact_every_days } : { name: '', relation: 'family', detail: '' };
  }
  private set(k: string, v: any) { this.d = { ...this.d, [k]: v }; }
  private async save() {
    if (!String(this.d.name || '').trim() || this.busy) return;
    this.busy = true;
    const r = this.person ? await call(this.host, 'PUT', `/${this.person.id}`, this.d) : await call(this.host, 'POST', '', this.d);
    this.busy = false;
    if (r.ok) done(this, r.data);
  }
  private async drop() {
    const p = this.person;
    if (!await this.host.confirm(tr('Delete {0}?', p.name), tr('Everything I know about {0} goes away, and the dates leave the calendar.', p.name), { label: tr('Delete'), danger: true })) return;
    if ((await call(this.host, 'DELETE', `/${p.id}`)).ok) done(this, { gone: p.id });
  }
  render() {
    const d = this.d, p = this.person;
    return html`<hxk-dialog open heading=${p ? p.name : tr('Who do you want to add?')} @close=${() => done(this)}>
      <div class="form" @keydown=${enter(() => this.save())}>
        <hxk-field label=${tr('Name')} .value=${d.name || ''} @change=${(e: any) => this.set('name', e.detail)}></hxk-field>
        <div class="chips">${RELATIONS.map(r => html`<button class="chip" aria-pressed=${d.relation === r.value} @click=${() => this.set('relation', r.value)}>${r.label}</button>`)}</div>
        <hxk-field label=${tr('Who they are to you')} placeholder=${tr('E.g. sister, school friend')} .value=${d.detail || ''} @change=${(e: any) => this.set('detail', e.detail)}></hxk-field>
        ${p ? html`<hxk-field label=${tr('Remind me to get in touch every')} type="int" unit=${tr('days')} .value=${d.contact_every_days ?? ''} @change=${(e: any) => this.set('contact_every_days', e.detail || null)}></hxk-field>`
          : html`<hxk-field label=${tr('Birthday, if you know it')} placeholder=${tr('E.g. 27/12 or 27/12/1995')} .value=${d.birthday || ''} @change=${(e: any) => this.set('birthday', e.detail)}></hxk-field>`}</div>
      <div slot="footer" class="acts" style="margin:0">${p ? html`<hxk-button variant="ghost" @click=${() => this.drop()}>${tr('Delete')}</hxk-button>` : nothing}
        <hxk-button variant="primary" ?disabled=${!String(d.name || '').trim() || this.busy} @click=${() => this.save()}>${tr('Save')}</hxk-button></div></hxk-dialog>`;
  }
}

const THINGS: Record<string, [string, string]> = {
  like: [tr('What do they like?'), tr('E.g. jazz')], dislike: [tr('What is better to avoid?'), tr('E.g. strong perfumes')], gift: [tr('Which gift?'), tr('E.g. a set of watercolours')],
  fact: [tr('What should I remember?'), tr('E.g. a new job since October, ask how it goes')], date: [tr('Which date?'), tr('E.g. anniversary, name day')] };

export class HeraThing extends HestiaElement {
  static properties = { ...HestiaElement.properties, kind: {}, person: { attribute: false }, people: { attribute: false }, who: { state: true }, text: { state: true }, day: { state: true }, birthday: { state: true }, busy: { state: true } };
  declare kind: string; declare person: any; declare people: any[]; declare who: string; declare text: string; declare day: string; declare birthday: boolean; declare busy: boolean;
  static styles = [...HestiaElement.styles, peopleStyles];
  constructor() { super(); this.kind = 'like'; this.person = null; this.people = []; this.who = ''; this.text = ''; this.day = ''; this.birthday = false; this.busy = false; }
  connectedCallback() { super.connectedCallback(); this.who = this.person?.id || this.people[0]?.id || ''; this.birthday = this.kind === 'date' && !this.about?.dates.some((d: any) => d.kind === 'birthday'); }
  private get about() { return this.person || this.people.find(p => p.id === this.who); }
  private get ready() { return !!this.who && (this.kind === 'date' ? !!this.day.trim() && (this.birthday || !!this.text.trim()) : !!this.text.trim()); }
  private async save() {
    if (!this.ready || this.busy) return;
    this.busy = true;
    const at = `/${this.who}`, text = this.text.trim();
    const r = this.kind === 'date' ? await call(this.host, 'PUT', at, this.birthday ? { birthday: this.day } : { dates: [{ label: text, day: this.day, kind: 'event' }] })
      : this.kind === 'gift' ? await call(this.host, 'POST', `${at}/gift`, { idea: text }) : this.kind === 'fact' ? await call(this.host, 'POST', `${at}/fact`, { text })
      : await call(this.host, 'POST', `${at}/like`, { text, dislike: this.kind === 'dislike' });
    this.busy = false;
    if (r.status === 202) done(this);        // no network: it waits on the device
    if (r.ok) done(this, r.data);
  }
  render() {
    const [heading, eg] = THINGS[this.kind];
    return html`<hxk-dialog open heading=${heading} @close=${() => done(this)}><div class="form" @keydown=${enter(() => this.save())}>
        ${this.person ? nothing : html`<hxk-field label=${tr('For whom')} type="enum" .options=${this.people.map(p => ({ value: p.id, label: p.name }))} .value=${this.who} @change=${(e: any) => (this.who = e.detail)}></hxk-field>`}
        ${this.kind === 'date' ? html`<div class="chips"><button class="chip" aria-pressed=${this.birthday} @click=${() => (this.birthday = true)}>${tr('Birthday')}</button><button class="chip" aria-pressed=${!this.birthday} @click=${() => (this.birthday = false)}>${tr('Another date')}</button></div>` : nothing}
        ${this.kind === 'date' && this.birthday ? nothing : html`<hxk-field label=${this.kind === 'date' ? tr('What is it') : this.about?.name || tr('What')} type=${this.kind === 'fact' ? 'textarea' : 'string'} placeholder=${eg} .value=${this.text} @change=${(e: any) => (this.text = e.detail)}></hxk-field>`}
        ${this.kind === 'date' ? html`<hxk-field label=${tr('Day')} placeholder=${tr('E.g. 27/12 or 27/12/1995')} .value=${this.day} @change=${(e: any) => (this.day = e.detail)}></hxk-field><span class="muted small">${tr('It comes back every year: I put it in the calendar and tell you a week before.')}</span>` : nothing}</div>
      <div slot="footer" class="acts" style="margin:0"><hxk-button variant="primary" ?disabled=${!this.ready || this.busy} @click=${() => this.save()}>${tr('Save')}</hxk-button></div></hxk-dialog>`;
  }
}

export class HeraGift extends HestiaElement {
  static properties = { ...HestiaElement.properties, person: { attribute: false }, gift: { attribute: false }, busy: { state: true } };
  declare person: any; declare gift: any; declare busy: boolean;
  static styles = [...HestiaElement.styles, peopleStyles, css`p { margin: 0; }`];
  constructor() { super(); this.person = null; this.gift = null; this.busy = false; }
  private async put(state: string) {
    if (this.busy) return;
    this.busy = true;
    const r = await call(this.host, 'PUT', `/${this.person.id}/gift/${this.gift.id}`, { state });
    this.busy = false;
    if (!r.ok) return;
    const g = r.data.gifts.find((x: any) => x.id === this.gift.id);
    if (state === 'planned' && g?.remind_on) this.host.toast(tr('I remind you on {0}', longDay(g.remind_on)), 'success');
    done(this, r.data);
  }
  private async drop() { const r = await call(this.host, 'DELETE', `/${this.person.id}/item/gift`, undefined, { ref: this.gift.id }); if (r.ok) done(this, r.data); }
  render() {
    const g = this.gift;
    return html`<hxk-dialog open heading=${g.text} @close=${() => done(this)}><p class="muted">${this.person.name} · ${giftState(g)}</p>
      <div slot="footer" class="acts" style="margin:0"><hxk-button variant="ghost" ?disabled=${this.busy} @click=${() => this.drop()}>${tr('Delete')}</hxk-button>
        ${g.state === 'idea' ? html`<hxk-button ?disabled=${this.busy} @click=${() => this.put('given')}>${tr('Already given')}</hxk-button><hxk-button variant="primary" ?disabled=${this.busy} @click=${() => this.put('planned')}>${tr('Remind me to get it')}</hxk-button>`
          : g.state === 'planned' ? html`<hxk-button ?disabled=${this.busy} @click=${() => this.put('idea')}>${tr('Back to an idea')}</hxk-button><hxk-button variant="primary" ?disabled=${this.busy} @click=${() => this.put('given')}>${tr('Given')}</hxk-button>`
          : html`<hxk-button ?disabled=${this.busy} @click=${() => this.put('idea')}>${tr('Back to an idea')}</hxk-button>`}</div></hxk-dialog>`;
  }
}
