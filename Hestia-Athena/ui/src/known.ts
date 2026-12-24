/**
 * <athena-known> — «What I know about you» (docs/work/2026-12-22-pages-redesign §3.4): on top what she is not sure of,
 * one question at a time («Right / No / Correct it», «Tidy up / Leave»); below everything she remembers, by area, each
 * thing with the words it comes from, to correct or forget in place.
 * Reads GET /api/athena/known; writes /known, /known/{id}, /learning/{id}/confirm|undo, /memory/proposals/{id}/apply|dismiss.
 */
import { HestiaElement, html, css, nothing, talkStyles, plural, locale, tr } from '@hestia/webui-sdk';
import { API, AREA_ICON, AREA_TONE, area } from './util';

const SHOWN = 5;

export class AthenaKnown extends HestiaElement {
  static properties = { ...HestiaElement.properties, data: { state: true }, error: { state: true }, edit: { state: true }, all: { state: true }, busy: { state: true }, q: { state: true } };
  declare data: any; declare error: string; declare edit: { id: string; text: string; entry?: string } | null; declare all: string; declare busy: string; declare q: string;

  static styles = [...HestiaElement.styles, talkStyles, css`
    .ask { padding: 16px 20px; } .ask h2 { font-size: 16.5px; margin: 0 0 10px; } .ask h2 span { color: var(--accent); }
    .ask .r { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; } .ask .t { flex: 1 1 320px; font-size: 15.5px; overflow-wrap: anywhere; } .ask small { display: block; color: var(--text-3); font-size: 13px; margin-top: 3px; }
    .acts { display: flex; gap: 8px; flex-wrap: wrap; }
    .g { columns: 3 300px; column-gap: 16px; } .g .card { break-inside: avoid; margin: 0 0 16px; padding: 16px 18px; }
    .h { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; } .h h2 { font-size: 16.5px; margin: 0; flex: 1; } .h small { color: var(--text-3); }
    .ic { width: 32px; height: 32px; border-radius: 10px; display: grid; place-items: center; color: var(--c); background: color-mix(in srgb, var(--c) 16%, transparent); }
    .f { display: flex; align-items: flex-start; gap: 6px; padding: 6px 0; } .f > div { flex: 1; min-width: 0; font-size: 14.5px; line-height: 1.4; overflow-wrap: anywhere; } .f small { display: block; color: var(--text-3); font-size: 12.5px; }
    .f button { border: 0; background: none; color: var(--text-3); padding: 4px; border-radius: var(--radius-sm); cursor: pointer; } .f button:hover { color: var(--text); background: var(--surface-2); }
    .ed { display: flex; flex-direction: column; gap: 8px; padding: 6px 0; } textarea { width: 100%; min-height: 64px; box-sizing: border-box; }
    .find { max-width: 420px; }
  `];

  constructor() { super(); this.data = null; this.error = ''; this.edit = null; this.all = ''; this.busy = ''; this.q = ''; }
  connectedCallback() { super.connectedCallback(); void this.load(); for (const e of ['refresh', 'visible'] as const) this.onHost(e, () => void this.load()); }

  private async load() {
    const r = await this.host.api('GET', `${API}/known`);
    if (!r.ok) { this.error = r.error || tr('Memory not reachable'); return; }
    this.error = ''; this.data = r.data;
  }

  private async act(key: string, method: 'POST' | 'PATCH' | 'DELETE', path: string, body: any, done: string) {
    this.busy = key;
    const r = await this.host.api(method, `${API}/${path}`, body ? { body } : undefined);
    this.busy = '';
    if (!r.ok) { this.host.toast(r.error || tr('alt::Failed'), 'danger'); return; }
    if (key === 'edit') this.edit = null;      // another button must not throw away what is being written
    this.host.toast(done, 'success');
    await this.load();
  }

  private save() {
    const e = this.edit; if (!e || !e.text.trim()) return;
    if (e.id === 'new') void this.act('edit', 'POST', 'known', { fact: e.text.trim() }, tr("Got it, I'll remember."));
    else void this.act('edit', 'PATCH', `known/${e.id}`, { fact: e.text.trim(), ...(e.entry ? { entry: e.entry } : {}) }, tr('Corrected'));
  }
  private async forget(m: any) {
    if (await this.host.confirm(tr('Forget this?'), m.fact, { label: tr('Forget'), danger: true })) await this.act(`f${m.id}`, 'DELETE', `known/${m.id}`, null, tr('Forgotten'));
  }

  private form() {
    return html`<div class="ed"><textarea .value=${this.edit!.text} maxlength="400" aria-label=${tr('What I should know')} placeholder=${tr("I don't eat mushrooms")} @input=${(e: any) => (this.edit = { ...this.edit!, text: e.target.value })}></textarea>
      <div class="acts"><hxk-button size="sm" variant="primary" ?loading=${this.busy === 'edit'} @click=${() => this.save()}>${tr('Save')}</hxk-button>
        <hxk-button size="sm" variant="ghost" @click=${() => (this.edit = null)}>${tr('Cancel')}</hxk-button></div></div>`;
  }

  private asking() {
    const c = this.data.confirm?.[0], p = this.data.cleanups?.[0], total = (this.data.confirm_total || 0) + (this.data.cleanups?.length || 0);
    if (!total) return nothing;
    const row = c ? html`<div class="t">${c.fact}${c.quote ? html`<small>${tr('You told me: «{0}»', c.quote)}</small>` : nothing}</div>
        <div class="acts"><hxk-button variant="primary" ?disabled=${!!this.busy} @click=${() => this.act('c', 'POST', `learning/${c.id}/confirm`, null, tr('Good, thank you.'))}>${tr("That's right")}</hxk-button>
          <hxk-button ?disabled=${!!this.busy} @click=${() => this.act('c', 'POST', `learning/${c.id}/undo`, null, tr('Forgotten'))}>${tr('No')}</hxk-button>
          <hxk-button ?disabled=${!!this.busy} @click=${() => (this.edit = { id: String(c.memory_id), text: c.fact, entry: c.id })}>${tr('It depends')}</hxk-button></div>`
      : html`<div class="t">${p.why || tr('These say the same thing.')}<small>${(p.facts || []).slice(0, 4).map((f: string) => `«${f}»`).join(' · ')}</small>${p.merged ? html`<small>${tr('I would keep: «{0}»', p.merged)}</small>` : nothing}</div>
        <div class="acts"><hxk-button variant="primary" ?disabled=${!!this.busy} @click=${() => this.act('c', 'POST', `memory/proposals/${p.id}/apply`, null, tr('Memory tidied'))}>${tr('Yes, tidy up')}</hxk-button>
          <hxk-button ?disabled=${!!this.busy} @click=${() => this.act('c', 'POST', `memory/proposals/${p.id}/dismiss`, null, tr('Left as it is'))}>${tr('Leave it')}</hxk-button></div>`;
    return html`<section class="card ask"><h2>${tr('Is it right?')} <span>· ${total}</span></h2><div class="r">${row}</div>${c && this.edit?.entry === c.id ? this.form() : nothing}</section>`;
  }

  private fact(m: any) {
    if (this.edit && this.edit.id === String(m.id) && !this.edit.entry) return this.form();
    const from = m.quote ? tr('You told me: «{0}»', m.quote) : m.source === 'external' ? tr('Noted by {0}', m.access || tr('another AI')) : new Date(m.created_at).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' });
    return html`<div class="f"><div title=${from}>${m.fact}${m.source === 'external' ? html`<small>${from}</small>` : nothing}</div>
      <button aria-label=${tr('Correct: {0}', m.fact)} title=${tr('Correct')} @click=${() => (this.edit = { id: String(m.id), text: m.fact })}><hxk-icon name="edit" size="15"></hxk-icon></button>
      <button aria-label=${tr('Forget: {0}', m.fact)} title=${tr('Forget')} @click=${() => this.forget(m)}><hxk-icon name="trash" size="15"></hxk-icon></button></div>`;
  }

  render() {
    if (this.error && !this.data) return html`<div class="page"><hxk-state kind="offline" text=${this.error} @retry=${() => this.load()}></hxk-state></div>`;
    if (!this.data) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    const items: any[] = this.data.items, asks = (this.data.confirm_total || 0) + (this.data.cleanups?.length || 0), q = this.q.trim().toLowerCase();
    const groups = new Map<string, any[]>();
    for (const m of items) if (!q || `${m.fact} ${m.quote} ${m.topic}`.toLowerCase().includes(q)) { const k = AREA_ICON[m.domains?.[0]] ? m.domains[0] : 'general'; groups.set(k, [...(groups.get(k) || []), m]); }
    const known = items.length === 1 ? tr('I know one thing about you.') : items.length ? tr('I know {0} things about you.', items.length) : tr("I don't know anything about you yet.");
    return html`<div class="page">
      <hxk-hero kicker=${tr('What I know about you')} heading=${asks ? `${known} ${asks === 1 ? tr('I would like to check one.') : tr('I would like to check {0}.', asks)}` : known}
        sub=${items.length ? tr('You can correct or delete everything, whenever you want.') : tr('Tell me about you in chat, or add something here.')}>
        <hxk-button icon="history" variant="ghost" @click=${() => this.host.navigate('learned')}>${tr('How I learned it')}</hxk-button>
        <hxk-button icon="plus" variant="primary" @click=${() => (this.edit = { id: 'new', text: '' })}>${tr('Add')}</hxk-button></hxk-hero>
      ${this.edit?.id === 'new' ? html`<section class="card ask">${this.form()}</section>` : nothing}
      ${this.asking()}
      ${items.length > 12 ? html`<input class="find" type="search" placeholder=${tr('Search in what I know')} aria-label=${tr('Search in what I know')} .value=${this.q} @input=${(e: any) => (this.q = e.target.value)}>` : nothing}
      <div class="g">${[...groups].sort((a, b) => b[1].length - a[1].length).map(([k, list]) => html`<section class="card"><div class="h"><span class="ic" style="--c:${AREA_TONE[k]}"><hxk-icon name=${AREA_ICON[k]} size="17"></hxk-icon></span><h2>${k === 'general' ? tr('About you') : area(k)}</h2><small aria-label=${plural(list.length, 'thing', 'things')}>${list.length}</small></div>
        ${(this.all === k || q ? list : list.slice(0, SHOWN)).map(m => this.fact(m))}
        ${!q && list.length > SHOWN ? html`<hxk-button size="sm" variant="ghost" @click=${() => (this.all = this.all === k ? '' : k)}>${this.all === k ? tr('Show less') : tr('Show all')}</hxk-button>` : nothing}</section>`)}</div>
      ${q && !groups.size ? html`<hxk-state kind="empty" text=${tr('Nothing with these words')}></hxk-state>` : nothing}
      <hxk-say placeholder=${tr('Remember that I am allergic to nuts…')} .hints=${{ page: 'what I know about you' }}></hxk-say></div>`;
  }
}
