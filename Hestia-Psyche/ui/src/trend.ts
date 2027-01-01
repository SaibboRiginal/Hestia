/** <psyche-trend> — «How I'm doing» (§3.14): five weeks with a face per day, the days of the week, one thing that comes together with them. */
import { HestiaElement, css, html, locale, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { addDays, at, call, cap, dayName, face, level, moodSide, moodStyles, today, words } from './util';

export class PsycheTrend extends HestiaElement {
  static properties = { ...HestiaElement.properties, d: { state: true } };
  declare d: any;
  static styles = [...HestiaElement.styles, talkStyles, moodStyles, css`
    .month { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 7px; } .month > span { text-align: center; color: var(--text-2); font-size: 13px; }
    .cell { position: relative; min-height: 58px; border: 0; border-radius: 13px; background: var(--surface-2); color: var(--text-2); font: inherit; font-size: 13.5px; cursor: pointer; text-align: left; vertical-align: top; }
    .cell > i { position: absolute; top: 7px; left: 9px; font-style: normal; } .cell .fc { position: absolute; right: 7px; bottom: 7px; } .cell[class*=' m'] { background: color-mix(in srgb, var(--c) 17%, var(--surface)); color: var(--text); }
    .cell[aria-current] { box-shadow: 0 0 0 3px var(--accent); } .cell:disabled { opacity: .45; cursor: default; }
    .bar { display: grid; grid-template-columns: 96px 1fr; gap: 12px; align-items: center; min-height: 32px; } .bar i { display: block; height: 12px; border-radius: 6px; background: var(--c); min-width: 12px; } .bar small { color: var(--text-2); }
    p { margin: 0 0 8px; } @media (max-width: 480px) { .month { gap: 5px; } .cell { min-height: 52px; } }`];
  constructor() { super(); this.d = undefined; }
  connectedCallback() { super.connectedCallback(); moodSide(this.host, 'trend'); void this.load(); this.onHost('refresh', () => this.load()); }
  private async load() { const r = await call(this.host, 'GET', '/trend'); if (r.ok) { this.d = r.data; moodSide(this.host, 'trend', r.data.entries); } else this.d ??= null; }
  private async refuse(key: string) {
    if (!(await call(this.host, 'PUT', `/patterns/${key}`, {})).ok) return;
    this.host.toast(tr('I will not say it again'), 'neutral', { label: tr('Undo'), run: async () => { await call(this.host, 'PUT', `/patterns/${key}`, { refused: false }); await this.load(); } });
    await this.load();
  }
  private heading(): [string, string] {
    const { best, worst, stats, previous, enough, missing } = this.d;
    if (!enough) return [missing === 1 ? tr('One more day and I can tell you how you are doing.') : tr('{0} more days and I can tell you how you are doing.', missing), tr('One touch a day on «Today» is enough.')];
    const from = tr('I see it from the days you wrote.');
    if (best && worst) return [tr('The heaviest day is {0}, the best one {1}.', worst, best), from];
    const step = previous.mood_avg === null ? 0 : stats.mood_avg - previous.mood_avg;
    return [Math.abs(step) >= .3 ? step > 0 ? tr('This month goes better than the last one.') : tr('This month is heavier than the last one.') : tr('Your days are quite alike: {0}.', level(stats.mood_avg).label.toLocaleLowerCase()), from];
  }
  private month() {
    const { from, days } = this.d, now = today();
    return html`<div class="month">${[0, 1, 2, 3, 4, 5, 6].map(i => html`<span>${at(addDays(from, i)).toLocaleDateString(locale(), { weekday: 'short' })}</span>`)}
      ${Array.from({ length: 35 }, (_, i) => addDays(from, i)).map(day => { const x = days[day]; return html`<button class="cell ${x ? 'm' + x.mood : ''}" ?disabled=${day > now} aria-current=${day === now ? 'date' : nothing}
        title=${`${dayName(day)}${x ? `: ${[level(x.mood).label, words(x)].filter(Boolean).join(', ')}` : ''}`} @click=${() => this.host.navigate('mood', { data: day })}><i>${at(day).getDate()}</i>${x ? face(x.mood, 22) : nothing}</button>`; })}</div>`;
  }
  render() {
    const d = this.d;
    if (d === undefined) return html`<div class="page"><hxk-state kind="loading"></hxk-state></div>`;
    if (d === null) return html`<div class="page"><hxk-state kind="offline" @retry=${() => this.load()}></hxk-state></div>`;
    const [heading, sub] = this.heading(), p = d.pattern, known = d.weekdays.some((w: any) => w.mood !== null);
    return html`<div class="page"><hxk-hero kicker=${tr('Mood')} heading=${heading} sub=${sub}></hxk-hero>
      <hx-board key="psyche/trend" arrange><div class="card" data-block="month" data-name=${tr('The last five weeks')} data-cells="7 1"><h2>${tr('The last five weeks')}</h2>${this.month()}</div>
          ${p ? html`<div class="card" data-block="pattern" data-name=${tr('Mood')} data-cells="5 1"><p>${p.text}</p><span class="muted">${tr('It happened {0} times out of {1}, in two months.', p.times, p.of)}</span>
            <div class="acts">${p.key === 'sleep.bad' ? html`<hxk-button variant="primary" @click=${() => this.host.say?.(tr('Remind me every evening to go to bed: ask me at what time.'), { page: 'mood' })}>${tr('Remind me to go to bed')}</hxk-button>`
              : html`<hxk-button variant="primary" @click=${() => this.host.say?.(p.kind === 'bad' ? tr('What could I do about this? {0}', p.text) : tr('How can I have more of these days? {0}', p.text), { page: 'mood' })}>${tr("Let's talk about it")}</hxk-button>`}
              <hxk-button @click=${() => this.refuse(p.key)}>${tr('It is not so')}</hxk-button></div></div>` : nothing}
          ${known ? html`<div class="card" data-block="weekdays" data-name=${tr('Your days')} data-cells="5 1"><h2>${tr('Your days')}</h2>${d.weekdays.map((w: any) => html`<div class="bar"><span>${cap(w.name)}</span>${w.mood === null ? html`<small>${tr('too few notes')}</small>` : html`<i class="m${level(w.mood).v}" style="width:${w.mood * 20}%" role="img" aria-label=${level(w.mood).label}></i>`}</div>`)}</div>` : nothing}
          ${d.enough ? html`<div class="card" data-block="short" data-name=${tr('In short')} data-cells="7 1"><h2>${tr('In short')}</h2>${d.sentences.map((s: string) => html`<p>${s}</p>`)}</div>` : nothing}</hx-board>
      <hxk-say placeholder=${d.worst ? tr('Why does {0} always go badly?', d.worst) : tr('How was I this week?')} .hints=${{ page: 'mood', view: 'trend' }}></hxk-say></div>`;
  }
}
