/**
 * <hercules-live> — the workout in progress, one exercise at a time (docs/work/2026-12-22-pages-redesign §3.10): the list on the
 * left, the set to do now on the right. It reads and writes only the local mirror, so it works offline in the gym and syncs
 * later (data.ts).
 */
import { HestiaElement, css, html, locale, nothing, talkStyles, tr } from '@hestia/webui-sdk';
import { API, nowIso, uuid } from './data';
import { rest, working } from './session';
import { LocalPage } from './templates';
import { FEEDBACK_TAGS, REPLACED, SET_TYPES, amount, dayLabel, dur, e1rm, herculesStyles, how, kg, minutes, muscleText, parseNum, plates, setLabel, usesTime, usesWeight, warmups } from './util';

export class HerculesLive extends LocalPage {
  static properties = {
    ...HestiaElement.properties, tick: { state: true }, cur: { state: true }, at: { state: true }, less: { state: true }, more: { state: true }, picker: { state: true },
    finishing: { state: true }, result: { state: true }, adapting: { state: true }, busy: { state: true },
  };
  declare tick: number;
  declare cur: string;                 // the exercise on the right; '' = the first with something left
  declare at: number | null;           // a set chosen by hand; null = the next one to do
  declare less: boolean; declare more: boolean;
  declare picker: { mode: 'add' | 'replace'; block?: string; prefer?: string[] } | null;
  declare finishing: { effort: number | null; notes: string; update: boolean } | null;
  declare result: any; declare adapting: any; declare busy: string;
  protected place = 'training';
  private timer: any = null;
  private drafts = new Map<string, { weight_kg?: number | null; reps?: number | null; rpe?: number | null; duration_s?: number | null }>();

  static styles = [...HestiaElement.styles, talkStyles, herculesStyles, css`
    .split { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.35fr); gap: 18px; align-items: start; } .l { display: grid; gap: 16px; } .card h2 { font-size: 18px; margin: 0 0 12px; }
    .bl { display: grid; grid-template-columns: 34px minmax(0, 1fr) auto; gap: 13px; align-items: center; width: 100%; padding: 11px 12px; border: 0; border-radius: var(--radius-lg); background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
    .bl:hover { background: var(--surface-2); } .bl[aria-current=true] { background: var(--accent-soft); } .bl b { font-weight: 600; display: block; } .bl small { color: var(--text-2); font-size: 13.5px; } .bl .v { color: var(--text-2); }
    .no { width: 32px; height: 32px; border-radius: 50%; display: grid; place-items: center; background: var(--surface-3); font-weight: 600; font-size: 14px; } [aria-current=true] .no { background: var(--accent); color: var(--accent-contrast); } .full .no { background: var(--success); color: #fff; }
    .tt { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; } .now h2 { font-size: 22px; margin: 0; cursor: pointer; } .now .mu { color: var(--text-2); margin: 2px 0 14px; }
    .big { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; font-size: 44px; font-weight: 700; letter-spacing: -.02em; font-variant-numeric: tabular-nums; line-height: 1.1; } .big small { font-size: 17px; font-weight: 400; letter-spacing: 0; color: var(--text-2); }
    .big input { width: var(--w, 2ch); box-sizing: content-box; padding: 0 5px; border: 0; border-bottom: 2px dashed var(--border-strong); background: none; color: inherit; font: inherit; letter-spacing: inherit; text-align: center; border-radius: 0; outline: none; } .big input:focus { border-bottom: 2px solid var(--accent); }
    .sets { display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 9px; margin: 18px 0; } .s { padding: 10px 12px; border-radius: var(--radius-md); border: 2px solid transparent; background: var(--surface-2); color: inherit; font: inherit; text-align: left; cursor: pointer; font-variant-numeric: tabular-nums; } .s b { display: block; font-size: 15px; white-space: nowrap; } .s small { color: var(--text-2); font-size: 13px; }
    .s.ok { background: var(--success-soft); } .s[aria-current=true] { border-color: var(--accent); } .acts { display: flex; gap: 9px; flex-wrap: wrap; align-items: center; } .why { background: var(--accent-soft); border-radius: var(--radius-lg); padding: 12px 15px; margin-top: 16px; }
    .restbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; background: var(--accent-soft); color: var(--accent); border-radius: var(--radius-lg); padding: 9px 14px; margin-bottom: 16px; } .restbar .t { font-size: 24px; font-weight: 700; font-variant-numeric: tabular-nums; min-width: 66px; } .restbar .bar { flex: 1; min-width: 60px; height: 6px; background: var(--surface); border-radius: 3px; overflow: hidden; } .restbar .bar i { display: block; height: 100%; background: var(--accent); } .restbar.over { background: var(--success-soft); color: var(--success); }
    .panel { display: grid; gap: 10px; margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--border); } .plates { display: flex; gap: 5px; align-items: center; flex-wrap: wrap; margin-top: 12px; font-size: 14px; } .plate { border-radius: 6px; background: var(--surface-3); padding: 2px 8px; font-weight: 600; } .chip { min-height: 40px; min-width: 44px; }
    .res { max-width: 640px; } .num { display: flex; gap: 26px; flex-wrap: wrap; margin-bottom: 16px; } .num b { display: block; font-size: 30px; font-weight: 700; } .pr { display: flex; gap: 10px; align-items: center; padding: 6px 0; } .warn { color: var(--warning); font-size: 14px; } textarea { width: 100%; box-sizing: border-box; }
    @media (max-width: 1000px) { .split { grid-template-columns: minmax(0, 1fr); } .now { order: -1; } } @media (max-width: 480px) { .big { font-size: 38px; } .sets { grid-template-columns: repeat(auto-fill, minmax(68px, 1fr)); gap: 7px; } .s { padding: 9px 5px; text-align: center; } .s b { font-size: 13px; } .s small { font-size: 12px; } .restbar .w { display: none; } }
  `];

  constructor() {
    super();
    this.tick = 0; this.cur = ''; this.at = null; this.less = false; this.more = false; this.picker = null; this.finishing = null; this.result = null; this.adapting = null; this.busy = '';
  }
  connectedCallback() { super.connectedCallback(); this.timer = setInterval(() => this.onTick(), 500); }
  disconnectedCallback() { super.disconnectedCallback(); clearInterval(this.timer); }

  private onTick() {
    if (!this.L?.activeSession() && !rest.until) return;
    this.tick = Date.now();
    if (rest.until && !rest.notified && Date.now() >= rest.until) {
      rest.notified = true;
      try { navigator.vibrate?.([200, 100, 200]); } catch { /* not supported */ }
      if (document.hidden) this.host.notify(tr('Rest over'), rest.label || tr('Next set'), { tag: 'hercules-rest' });
    }
  }

  // ── where we are ────────────────────────────────────────────────────────
  private doneOf(sess: any, b: any): number { return this.L.setsOf(sess.id).filter(s => s.session_exercise_id === b.id).length; }
  private full(sess: any, b: any): boolean { return b.skipped || this.doneOf(sess, b) >= (b.planned || []).length; }
  private block(sess: any): any | null {
    const list = (sess.exercises || []) as any[];
    return list.find(b => b.id === this.cur) || list.find(b => !this.full(sess, b)) || list[list.length - 1] || null;
  }
  private index(sess: any, b: any): number {
    const n = (b.planned || []).length;
    if (this.at !== null && this.at < n) return this.at;
    const next = (b.planned || []).findIndex((_: any, i: number) => !this.setAt(sess, b, i));
    return next < 0 ? Math.max(0, n - 1) : next;
  }
  private show(id: string) { this.cur = id; this.at = null; this.less = false; this.more = false; }
  /** A set is written: the other exercise of a superset, the next set, or the next exercise with something left. */
  private log(sess: any, b: any, i: number, ex: any) {
    this.toggle(sess, b, i, ex);
    if (!this.setAt(sess, b, i)) return;
    const list = (sess.exercises || []) as any[];
    const mate = b.superset ? list.filter(x => x.superset === b.superset && x.id !== b.id && !this.full(sess, x)).sort((x, y) => this.doneOf(sess, x) - this.doneOf(sess, y))[0] : null;
    if (mate && this.doneOf(sess, mate) < this.doneOf(sess, b)) this.cur = mate.id;
    else if (this.full(sess, b)) { const after = list.slice(list.indexOf(b) + 1).find(x => !this.full(sess, x)) || list.find(x => !this.full(sess, x)); this.cur = after?.id || b.id; }
    else this.cur = b.id;
  }
  /** Too heavy: the sets still to do go down by one step (at least a tenth), and the plan remembers it. */
  private lighter(sess: any, b: any, ex: any) {
    const inc = this.L.settings.increments[ex?.equipment] || 2.5;
    const planned = (b.planned || []).map((p: any, i: number) => {
      const w = this.value(sess, b, i, 'weight_kg');
      if (this.setAt(sess, b, i) || !w || p.type === 'warmup') return p;
      this.drafts.delete(this.draftKey(b, i));
      const less = Math.min(w - inc, Math.round(w * .9 / inc) * inc);
      return { ...p, weight_kg: less > 0 ? less : Math.round(w * 9) / 10 };        // a light dumbbell never becomes heavier, nor nothing
    });
    this.updateBlock(sess, b.id, { planned });
    this.L.put('feedback', uuid(), { session_id: sess.id, exercise_id: b.exercise_id, tags: ['too_heavy'], at: nowIso(), text: '' });
    this.host.toast(tr('Lighter from here on. Next time I start from this.'), 'success');
  }

  private setAt(sess: any, block: any, i: number): any | null {
    return this.L.setsOf(sess.id).find(s => s.session_exercise_id === block.id && (s.position ?? 0) === i) || null;
  }

  private saveSession(sess: any, changes: any) {
    this.L.put('session', sess.id, { ...sess, ...changes });
  }


  private draftKey(block: any, i: number) { return `${block.id}:${i}`; }
  private clearDrafts(block: any) { for (const k of [...this.drafts.keys()]) if (k.startsWith(`${block.id}:`)) this.drafts.delete(k); }

  private value(sess: any, block: any, i: number, field: 'weight_kg' | 'reps' | 'rpe' | 'duration_s'): number | null {
    const d = this.drafts.get(this.draftKey(block, i));
    if (d && d[field] !== undefined) return d[field] as number | null;
    const s = this.setAt(sess, block, i);
    if (s) return s[field] ?? null;
    const p = (block.planned || [])[i] || {};
    if (field === 'reps') return p.reps_target ?? p.reps_max ?? p.reps_min ?? null;
    if (field === 'weight_kg') {
      if (p.weight_kg !== null && p.weight_kg !== undefined) return p.weight_kg;
      const prev = this.L.lastTime(block.exercise_id, sess.id);
      const work = prev?.sets.filter((x: any) => x.type !== 'warmup') || [];
      return work.length ? work[Math.max(0, Math.min(i, work.length - 1))].weight_kg ?? null : null;
    }
    return p[field] ?? null;
  }

  private edit(sess: any, block: any, i: number, field: 'weight_kg' | 'reps' | 'rpe' | 'duration_s', raw: string) {
    const key = this.draftKey(block, i);
    const v = field === 'duration_s' ? parseDuration(raw) : parseNum(raw);
    this.drafts.set(key, { ...(this.drafts.get(key) || {}), [field]: v });
    const existing = this.setAt(sess, block, i);
    if (existing) this.L.put('set', existing.id, { ...existing, [field]: v });
  }

  private toggle(sess: any, block: any, i: number, ex: any) {
    const existing = this.setAt(sess, block, i);
    if (existing) { this.L.remove('set', existing.id); this.at = i; return; }
    const p = (block.planned || [])[i] || {};
    const body = {
      session_id: sess.id, session_exercise_id: block.id, exercise_id: block.exercise_id, session_at: sess.started_at,
      position: i, type: p.type || 'normal', weight_kg: usesWeight(ex?.kind) ? this.value(sess, block, i, 'weight_kg') : null,
      reps: usesTime(ex?.kind) ? null : this.value(sess, block, i, 'reps'), rpe: this.value(sess, block, i, 'rpe'),
      duration_s: usesTime(ex?.kind) ? this.value(sess, block, i, 'duration_s') : null, completed: true, completed_at: nowIso(), notes: '',
    };
    this.L.put('set', uuid(), body);
    this.drafts.delete(this.draftKey(block, i));
    this.less = false; this.more = false; this.at = null;
    const secs = Number(block.rest_seconds || this.L.settings.rest_default || 90);
    if (p.type !== 'warmup' || secs) {
      const s = p.type === 'warmup' ? Math.min(60, secs) : secs;
      Object.assign(rest, { until: Date.now() + s * 1000, total: s, label: ex?.name || '', notified: false });
    }
  }

  private addSet(sess: any, block: any) {
    const last = (block.planned || [])[block.planned.length - 1] || { type: 'normal', reps_min: 8, reps_max: 12 };
    this.updateBlock(sess, block.id, { planned: [...(block.planned || []), { ...last, type: last.type === 'warmup' ? 'normal' : last.type }] });
  }
  private removeLastSet(sess: any, block: any) {
    const n = (block.planned || []).length;
    if (!n) return;
    const s = this.setAt(sess, block, n - 1);
    if (s) this.L.remove('set', s.id);
    this.drafts.delete(this.draftKey(block, n - 1));
    this.updateBlock(sess, block.id, { planned: block.planned.slice(0, -1) });
  }
  private addWarmups(sess: any, block: any, ex: any) {
    const work = (block.planned || []).find((p: any) => p.type !== 'warmup');
    const w = work ? this.value(sess, block, block.planned.indexOf(work), 'weight_kg') : null;      // the weight typed now, else the planned one
    const inc = this.L.settings.increments[ex?.equipment] || 2.5;
    const ws = warmups(w, this.L.settings.warmup, inc, ex?.equipment === 'barbell' ? this.L.settings.bar_weight : 0);
    if (!ws.length) { this.host.toast(tr('A working weight is needed to compute the warm-up'), 'info'); return; }
    const kept = (block.planned || []).filter((p: any) => p.type !== 'warmup');
    // logged sets keep their position: shift them after the new warm-ups
    const sets = this.L.setsOf(sess.id).filter(s => s.session_exercise_id === block.id);
    const oldWarm = (block.planned || []).filter((p: any) => p.type === 'warmup').length;
    for (const s of sets) this.L.put('set', s.id, { ...s, position: (s.position ?? 0) - oldWarm + ws.length });
    const typed = (block.planned || []).map((_: any, i: number) => this.drafts.get(this.draftKey(block, i)));
    this.clearDrafts(block);                                     // what was typed follows its set too
    typed.forEach((d: any, i: number) => { if (d && i >= oldWarm) this.drafts.set(this.draftKey(block, i - oldWarm + ws.length), d); });
    this.updateBlock(sess, block.id, { planned: [...ws.map(x => ({ type: 'warmup', reps_min: x.reps, reps_max: x.reps, reps_target: x.reps, weight_kg: x.weight_kg })), ...kept] });
    this.more = false;
  }
  private updateBlock(sess: any, blockId: string, changes: any) {
    const fresh = this.L.get('session', sess.id) || sess;
    this.saveSession(fresh, { exercises: (fresh.exercises || []).map((b: any) => (b.id === blockId ? { ...b, ...changes } : b)) });
  }
  private move(sess: any, blockId: string, dir: -1 | 1) {
    const list = [...(sess.exercises || [])];
    const i = list.findIndex(b => b.id === blockId), j = i + dir;
    if (i < 0 || j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]];
    this.saveSession(sess, { exercises: list });
  }
  private removeBlock(sess: any, block: any) {
    for (const s of this.L.setsOf(sess.id).filter(s => s.session_exercise_id === block.id)) this.L.remove('set', s.id);
    this.saveSession(sess, { exercises: (sess.exercises || []).filter((b: any) => b.id !== block.id) });
    this.more = false;
  }

  private pick(ex: any) {
    const sess = this.L.activeSession();
    if (!sess || !this.picker) return;
    const prev = this.L.lastTime(ex.id);
    const work = prev?.sets.filter((s: any) => s.type !== 'warmup') || [];
    const w = work.length ? work[0].weight_kg : null;
    if (this.picker.mode === 'add') {
      const planned = Array.from({ length: Math.max(3, work.length || 3) }, (_, i) => ({
        type: 'normal', reps_min: 8, reps_max: 12, reps_target: work[i]?.reps ?? 10, weight_kg: work[i]?.weight_kg ?? w,
      }));
      this.saveSession(sess, { exercises: [...(sess.exercises || []), { id: uuid(), exercise_id: ex.id, superset: null, rest_seconds: null, notes: '', template_item_id: null, planned, skipped: false, replaced_from: null }] });
    } else {
      const blk = (sess.exercises || []).find((b: any) => b.id === this.picker!.block);
      if (blk) {
        const done = this.L.setsOf(sess.id).filter(s => s.session_exercise_id === blk.id), all = (blk.planned || []) as any[];
        const kept = all.filter((_, i) => done.some(s => (s.position ?? 0) === i)), left = all.filter(p => !kept.includes(p));
        const fresh = (left.length ? left : all.slice(-1)).map(p => ({ ...p, weight_kg: p.type === 'warmup' ? null : w }));
        this.clearDrafts(blk);                                   // the weight typed was for the other exercise
        if (!done.length) this.updateBlock(sess, blk.id, { exercise_id: ex.id, replaced_from: blk.exercise_id, replaced_reason: '', planned: fresh });
        else {                                                   // the sets already done stay where they were done
          done.forEach((s, i) => { if ((s.position ?? 0) !== i) this.L.put('set', s.id, { ...s, position: i }); });
          const next = { ...blk, id: uuid(), exercise_id: ex.id, replaced_from: blk.exercise_id, replaced_reason: '', planned: fresh };
          this.saveSession(sess, { exercises: (sess.exercises || []).flatMap((b: any) => (b.id === blk.id ? [{ ...b, planned: kept }, next] : [b])) });
          this.show(next.id);
        }
      }
    }
    this.picker = null; this.more = false;
  }

  private async finish() {
    const sess = this.L.activeSession();
    if (!sess || !this.finishing) return;
    const f = this.finishing;
    this.busy = 'finish';
    const body = { perceived_effort: f.effort, notes: f.notes || null, update_template: f.update };
    let detail: any = null;
    if (this.host.online && await this.L.sync()) {
      const r = await this.host.api('POST', `${API}/sessions/${sess.id}/finish`, { body });
      if (r.ok) { detail = r.data; await this.L.sync(); }
    }
    if (!detail) {
      this.saveSession(sess, { status: 'done', ended_at: nowIso(), perceived_effort: f.effort, notes: f.notes });
      const work = this.L.setsOf(sess.id).filter(x => x.type !== 'warmup');
      detail = { ...sess, offline: true, prs: this.localPrs(sess), summary: {
        sets: work.length, volume: Math.round(work.reduce((v, x) => v + (x.weight_kg || 0) * (x.reps || 0), 0)),
        duration_min: Math.round((Date.now() - Date.parse(sess.started_at)) / 60000) } };
    }
    this.result = detail;
    this.host.event?.('workout_done', { records: (detail.prs || []).filter((p: any) => !p.first).length });
    this.finishing = null; this.busy = ''; rest.until = 0;
  }

  /** PRs computed on the device when finishing offline (heaviest weight and best e1RM vs history). */
  private localPrs(sess: any): any[] {
    const out: any[] = [];
    const exs = this.L.exercises(), formula = this.L.settings.e1rm_formula;
    const mine = this.L.setsOf(sess.id).filter(s => s.type !== 'warmup' && s.completed !== false);
    const others = this.L.list('set').filter(s => s.session_id !== sess.id && s.type !== 'warmup');
    const doneIds = new Set(this.L.doneSessions().map(s => s.id));
    for (const exId of new Set(mine.map(s => s.exercise_id))) {
      const hist = others.filter(s => s.exercise_id === exId && doneIds.has(s.session_id));
      if (!hist.length) continue;
      const best = (arr: any[], f: (s: any) => number | null) => Math.max(0, ...arr.map(s => f(s) || 0));
      const name = exs.get(exId)?.name || '?';
      const w = best(mine.filter(s => s.exercise_id === exId), s => s.weight_kg), wh = best(hist, s => s.weight_kg);
      if (w > wh) out.push({ exercise: name, label: tr('Maximum weight'), value: w });
      const e = best(mine.filter(s => s.exercise_id === exId), s => e1rm(s.weight_kg, s.reps, formula)), eh = best(hist, s => e1rm(s.weight_kg, s.reps, formula));
      if (e > eh) out.push({ exercise: name, label: tr('estimated 1RM'), value: Math.round(e * 10) / 10 });
    }
    return out;
  }

  private async discard() {
    const sess = this.L.activeSession();
    if (!sess) return;
    if (!(await this.host.confirm(tr('Cancel the workout?'), tr('The recorded sets will be discarded.'), { label: tr('Discard'), danger: true }))) return;
    this.saveSession(sess, { status: 'discarded', ended_at: nowIso() });
    rest.until = 0; this.host.navigate('training');
  }

  private async restore() {
    const sess = this.L.activeSession();
    if (!sess?.original_plan) return;
    if (!this.host.online) { this.host.toast(tr('A connection is needed'), 'warning'); return; }
    await this.L.sync();
    const r = await this.host.api('POST', `${API}/restore`, { body: { session_id: sess.id } });
    if (r.ok) await this.L.sync(); else this.host.toast(r.error || tr('alt::Failed'), 'danger');
  }

  // ── drawing ─────────────────────────────────────────────────────────────
  render() {
    const nr = this.notReady(); if (nr) return nr;
    if (!this.L) return nothing;
    const sess = this.L.activeSession();
    if (this.result) return html`<div class="page">${this.renderResult()}</div>`;
    if (!sess) return html`<div class="page"><hxk-hero kicker=${tr('Training')} heading=${tr('No workout in progress.')}><hxk-button variant="primary" @click=${() => this.host.navigate('training')}>${tr('To the week')}</hxk-button></hxk-hero></div>`;
    const sets = this.L.setsOf(sess.id), list = (sess.exercises || []) as any[], b = this.block(sess);
    const total = list.reduce((n, x) => n + (x.skipped ? 0 : (x.planned || []).length), 0), over = !!list.length && list.every(x => this.full(sess, x));
    const wait = this.host.online ? '' : this.L.pending ? tr('Offline: I keep everything here and send it later.') : tr('Offline');
    return html`<div class="page">
      <hxk-hero kicker=${tr('Workout in progress')} heading=${over ? tr('All done, well done!') : sess.name}
        sub=${[tr('{0} sets of {1}', sets.length, total), dur((Date.now() - Date.parse(sess.started_at)) / 1000), wait].filter(Boolean).join(' · ')}>
        <hxk-button variant=${over ? 'primary' : 'secondary'} @click=${() => (this.finishing = { effort: null, notes: '', update: false })}>${tr('Finish')}</hxk-button></hxk-hero>
      <div class="split"><div class="l">
        <div class="card" style="padding:8px">${list.map((x, i) => this.renderRow(sess, x, i, b))}
          <button class="bl" @click=${() => (this.picker = { mode: 'add' })}><span class="no"><hxk-icon name="plus" size="16"></hxk-icon></span><b>${tr('Add exercise')}</b></button></div>
        <div class="card"><h2>${tr('How is the day?')}</h2><div class="acts">
          <hxk-button @click=${() => (this.adapting = { time: 30 })}>${tr('I have little time')}</hxk-button><hxk-button @click=${() => (this.adapting = { energy: 2 })}>${tr('Little energy')}</hxk-button><hxk-button @click=${() => (this.adapting = {})}>${tr('Something hurts')}</hxk-button>
          ${sess.original_plan ? html`<hxk-button variant="ghost" @click=${() => this.restore()}>${tr('Back to the original plan')}</hxk-button>` : nothing}</div></div>
      </div>${b ? this.renderNow(sess, b) : html`<div class="card now"><p class="muted">${tr('Add the first exercise, or tell me what you want to do.')}</p></div>`}</div>
      <hxk-say placeholder=${tr("The bench is taken, what do I do…")} .hints=${{ page: 'workout in progress', session_id: sess.id, exercise_id: b?.exercise_id || '' }}></hxk-say>
      ${this.picker ? html`<hxk-dialog open heading=${this.picker.mode === 'add' ? tr('Add exercise') : tr('Another exercise instead')} @close=${() => (this.picker = null)}>
        <hercules-picker bare .host=${this.host} .ctx=${this.ctx} .prefer=${this.picker.prefer || []} @pick=${(e: CustomEvent) => this.pick(e.detail)}></hercules-picker></hxk-dialog>` : nothing}
      ${this.adapting ? html`<hercules-adapt .host=${this.host} .preset=${this.adapting} @done=${() => { this.adapting = null; this.show(''); }}></hercules-adapt>` : nothing}
      ${this.finishing ? this.renderFinish(sess, sets.length) : nothing}
    </div>`;
  }

  private renderRow(sess: any, b: any, i: number, now: any) {
    const ex = this.L.exercises().get(b.exercise_id), w = working(b), p = w[0] || {}, full = this.full(sess, b);
    const load = usesWeight(ex?.kind) ? this.value(sess, b, (b.planned || []).indexOf(p), 'weight_kg') : null;
    return html`<button class="bl ${full ? 'full' : ''}" aria-current=${b.id === now?.id ? 'true' : 'false'} @click=${() => this.show(b.id)}>
      <span class="no">${full ? html`<hxk-icon name="check" size="16"></hxk-icon>` : i + 1}</span>
      <span><b>${ex?.name || tr('Exercise')}</b><small>${amount(w.length, { ...p, weight_kg: null }, ex?.kind)}</small></span><span class="v">${load ? `${kg(load)} kg` : ''}</span></button>`;
  }

  private renderNow(sess: any, b: any) {
    const L = this.L, ex = L.exercises().get(b.exercise_id), kind = ex?.kind, time = usesTime(kind), weight = usesWeight(kind);
    const planned = (b.planned || []) as any[], i = this.index(sess, b), p = planned[i] || {}, logged = this.setAt(sess, b, i), full = this.full(sess, b);
    const w = this.value(sess, b, i, 'weight_kg'), reps = this.value(sess, b, i, 'reps'), nth = planned.slice(0, i + 1).filter(x => x.type !== 'warmup').length;
    const sug = b.template_item_id ? L.suggestions[b.template_item_id] : null, last = L.lastTime(b.exercise_id, sess.id);
    const why = sug?.reason && sug.action !== 'plan' ? sug.reason : last ? tr('Last time, {0}: {1}.', dayLabel(last.date).toLocaleLowerCase(), last.sets.slice(0, 5).map((s: any) => setLabel(s, kind)).join(', ')) : '';
    const type = (f: 'weight_kg' | 'reps' | 'duration_s', shown: string, label: string, mode = 'decimal') => html`<input inputmode=${mode} aria-label=${label} style="--w:${Math.max(1, shown.length)}ch" .value=${shown}
      @focus=${(e: any) => e.target.select()} @input=${(e: any) => e.target.style.setProperty('--w', `${Math.max(1, e.target.value.length)}ch`)} @change=${(e: any) => { this.edit(sess, b, i, f, e.target.value); this.requestUpdate(); }}>`;
    return html`<div class="card now">
      ${this.renderRest()}
      <div class="tt"><h2 @click=${() => this.host.navigate('exercises/' + b.exercise_id)}>${ex?.name || tr('Exercise')}</h2>
        <hxk-button variant="ghost" title=${tr('More')} aria-expanded=${this.more} @click=${() => (this.more = !this.more)}>${tr('Adjust')}</hxk-button></div><p class="mu">${[muscleText(ex), how(p)].filter(Boolean).join(' · ')}</p>
      ${b.replaced_from ? this.instead(sess, b) : nothing}
      ${planned.length ? html`<div class="big">${time ? html`${type('duration_s', fmtDuration(this.value(sess, b, i, 'duration_s')), tr('Time'))}${weight ? html`<span>×</span>${type('weight_kg', w === null ? '' : kg(w), tr('Weight'))}<span>kg</span>` : nothing}`
        : html`${type('reps', String(reps ?? ''), tr('Reps'), 'numeric')}${weight ? html`<span>×</span>${type('weight_kg', w === null ? '' : kg(w), tr('Weight'))}<span>kg</span>` : html`<small>${tr('reps')}</small>`}`}
        <small>${p.type === 'warmup' ? tr('warm-up') : tr('set {0}', nth.toLocaleString(locale()))}${p.type === 'drop' || p.type === 'failure' ? ` ${SET_TYPES[p.type]}` : ''}</small></div>` : nothing}
      ${ex?.equipment === 'barbell' && w ? this.renderPlates(w) : nothing}
      <div class="sets">${planned.map((x, k) => { const s = this.setAt(sess, b, k), r = this.value(sess, b, k, 'reps'), kgs = this.value(sess, b, k, 'weight_kg');
        return html`<button class="s ${s ? 'ok' : ''}" aria-current=${k === i ? 'true' : 'false'} @click=${() => { this.at = k; this.less = false; }}><b>${time ? fmtDuration(this.value(sess, b, k, 'duration_s')) || '–' : weight && kgs ? `${r ?? '–'} × ${kg(kgs)}` : r ?? '–'}</b>
          <small>${s ? tr('f::done') : k === i ? tr('now') : x.type === 'warmup' ? tr('warm-up') : tr('later')}</small></button>`; })}</div>
      <div class="acts">${logged ? html`<hxk-button icon="undo" @click=${() => this.toggle(sess, b, i, ex)}>${tr('Not done yet')}</hxk-button>${full ? nothing : html`<hxk-button variant="primary" @click=${() => (this.at = null)}>${tr('To the next set')}</hxk-button>`}`
        : planned.length ? html`<hxk-button variant="primary" size="lg" @click=${() => this.log(sess, b, i, ex)}>${tr('f::Done')}</hxk-button>${time ? nothing : html`<hxk-button @click=${() => (this.less = !this.less)}>${tr('I did fewer')}</hxk-button>`}
          ${weight && w ? html`<hxk-button @click=${() => this.lighter(sess, b, ex)}>${tr('Too heavy')}</hxk-button>` : nothing}` : nothing}
        <hxk-button @click=${() => (this.picker = { mode: 'replace', block: b.id, prefer: ex?.primary_muscles || [] })}>${tr('Change exercise')}</hxk-button></div>
      ${this.less && !logged ? html`<div class="panel"><b>${tr('How many did you do?')}</b><div class="chips">${Array.from({ length: Math.min(10, Math.max(0, (reps || 1) - 1)) }, (_, k) => (reps || 1) - 1 - k).map(n => html`<button class="chip" @click=${() => { this.edit(sess, b, i, 'reps', String(n)); this.log(sess, b, i, ex); }}>${n}</button>`)}</div></div>` : nothing}
      ${this.more ? this.renderMore(sess, b, ex) : nothing}
      ${why ? html`<div class="why">${why}</div>` : nothing}</div>`;
  }

  /** It is here instead of another one: why, in one tap, so that the next time it is known. */
  private instead(sess: any, b: any) {
    const was = this.L.exercises().get(b.replaced_from)?.name || tr('another exercise');
    if (b.replaced_reason) return html`<p class="mu">${tr('Instead of {0}', was)}: ${REPLACED[b.replaced_reason] || b.replaced_reason}</p>`;
    return html`<div class="panel" style="margin:12px 0 18px"><b>${tr('Why not {0}?', was)}</b><div class="chips">${Object.entries(REPLACED).map(([k, l]) => html`<button class="chip" @click=${() => this.updateBlock(sess, b.id, { replaced_reason: k })}>${l}</button>`)}</div></div>`;
  }

  private renderMore(sess: any, b: any, ex: any) {
    const list = sess.exercises || [], k = list.findIndex((x: any) => x.id === b.id), secs = Number(b.rest_seconds || this.L.settings.rest_default);
    return html`<div class="panel"><div class="acts">
        <hxk-button size="sm" icon="plus" @click=${() => this.addSet(sess, b)}>${tr('One more set')}</hxk-button>
        ${(b.planned || []).length ? html`<hxk-button size="sm" icon="minus" @click=${() => this.removeLastSet(sess, b)}>${tr('One set less')}</hxk-button>` : nothing}
        ${usesWeight(ex?.kind) ? html`<hxk-button size="sm" icon="flame" @click=${() => this.addWarmups(sess, b, ex)}>${tr('Prepare the warm-up')}</hxk-button>` : nothing}
        <hxk-button size="sm" icon="chevron-up" ?disabled=${k === 0} @click=${() => this.move(sess, b.id, -1)}>${tr('Do it earlier')}</hxk-button>
        <hxk-button size="sm" icon="chevron-down" ?disabled=${k === list.length - 1} @click=${() => this.move(sess, b.id, 1)}>${tr('Do it later')}</hxk-button>
        <hxk-button size="sm" icon="trash" @click=${() => { this.removeBlock(sess, b); this.show(''); }}>${tr('Take it out')}</hxk-button></div>
      <div class="acts"><span class="muted">${tr('Rest between sets: {0}', dur(secs))}</span>
        <hxk-button size="sm" @click=${() => this.updateBlock(sess, b.id, { rest_seconds: Math.max(30, secs - 30) })}>−30 s</hxk-button><hxk-button size="sm" @click=${() => this.updateBlock(sess, b.id, { rest_seconds: secs + 30 })}>+30 s</hxk-button></div></div>`;
  }

  private renderRest() {
    if (!rest.until) return nothing;
    const left = (rest.until - Date.now()) / 1000, over = left <= 0;
    const pct = over ? 100 : Math.max(0, Math.min(100, 100 - (left / rest.total) * 100));
    return html`<div class="restbar ${over ? 'over' : ''}"><span class=${over ? '' : 'w'}>${over ? tr('Go!') : tr('alt::Rest')}</span><span class="t">${over ? '+' + dur(-left) : dur(left)}</span><span class="bar"><i style="width:${pct}%"></i></span>
      ${over ? nothing : html`<hxk-button size="sm" variant="ghost" @click=${() => { rest.until += 15000; rest.total += 15; rest.notified = false; this.tick++; }}>+15 s</hxk-button>`}
      <hxk-button size="sm" variant="ghost" @click=${() => { rest.until = 0; this.tick++; }}>${over ? tr('Close') : tr('Skip')}</hxk-button></div>`;
  }

  private renderPlates(w: number) {
    const s = this.L.settings, p = plates(w, s.bar_weight, s.plates);
    return p.perSide.length ? html`<div class="plates"><span class="muted">${tr('On each side')}</span>${p.perSide.map(x => html`<span class="plate">${kg(x)}</span>`)}<span class="muted">${tr('bar of {0} kg', kg(s.bar_weight))}${p.rest ? `, ${tr('{0} kg left over', kg(p.rest))}` : ''}</span></div>` : nothing;
  }

  private renderFinish(sess: any, logged: number) {
    const f = this.finishing!, set = (p: any) => (this.finishing = { ...f, ...p });
    return html`<hxk-dialog open heading=${tr('How did it go?')} @close=${() => (this.finishing = null)}><div class="col" style="gap:14px">
      ${logged ? nothing : html`<div class="warn">${tr("You haven't written any set yet.")}</div>`}
      <div class="col"><b>${tr('How hard was it?')}</b><div class="chips">${[[5, tr('Easy')], [7, tr('Right')], [9, tr('alt::Hard')], [10, tr('At the limit')]].map(([v, l]) => html`<button class="chip" aria-pressed=${f.effort === v} @click=${() => set({ effort: f.effort === v ? null : v })}>${l}</button>`)}</div></div>
      <textarea class="in" rows="2" placeholder=${tr('Something to remember?')} .value=${f.notes} @input=${(e: any) => { f.notes = e.target.value; }}></textarea>
      ${sess.template_id ? html`<label class="row"><input type="checkbox" .checked=${f.update} @change=${(e: any) => set({ update: e.target.checked })}> ${tr("Update the plan with today's weights")}</label>` : nothing}</div>
      <div slot="footer" class="row wrap"><hxk-button variant="ghost" @click=${() => this.discard()}>${tr('Throw it away')}</hxk-button><hxk-button variant="primary" ?loading=${this.busy === 'finish'} @click=${() => this.finish()}>${tr('Save')}</hxk-button></div></hxk-dialog>`;
  }

  private renderResult() {
    const r = this.result, sm = r.summary || {}, prs = (r.prs || []).filter((p: any) => !p.first);
    return html`<hxk-hero kicker=${tr('Training')} heading=${prs.length ? prs.length > 1 ? tr('Well done: {0} records!', prs.length) : tr('Well done: a new record!') : tr('Well done, workout finished.')} sub=${r.offline ? tr('Offline: I keep everything here and send it later.') : ''}>
        <hxk-button variant="primary" @click=${() => { this.result = null; this.host.navigate('training'); }}>${tr('To the week')}</hxk-button></hxk-hero>
      <div class="card res"><div class="num">${sm.duration_min !== undefined ? html`<span><b>${minutes(sm.duration_min)}</b>${tr('of training')}</span>` : nothing}${sm.sets !== undefined ? html`<span><b>${sm.sets}</b>${tr('sets')}</span>` : nothing}${sm.volume ? html`<span><b>${kg(sm.volume)}</b>${tr('kg lifted')}</span>` : nothing}</div>
        ${prs.map((p: any) => html`<div class="pr"><hxk-icon name="trophy" size="18" tone="warning"></hxk-icon><span class="grow">${p.exercise}: ${p.label}</span><b>${typeof p.value === 'number' ? kg(p.value) : p.value}${p.unit ? ' ' + p.unit : ''}</b></div>`)}
        <h2 style="margin-top:14px">${tr('Anything to tell me?')}</h2><div class="chips">${Object.entries(FEEDBACK_TAGS).map(([k, v]) => html`<button class="chip" @click=${() => this.feedback(r.id, k)}>${v}</button>`)}</div>
        <div class="acts" style="margin-top:16px"><hxk-button @click=${() => this.host.navigate('history/' + r.id)}>${tr('See the details')}</hxk-button></div></div>
      <hxk-say placeholder=${tr('Next time I would like…')} .hints=${{ page: 'workout finished', session_id: r.id }}></hxk-say>`;
  }

  private feedback(sessionId: string, tag: string) {
    this.L.put('feedback', uuid(), { session_id: sessionId, tags: [tag], at: nowIso(), text: '' });
    this.host.toast(tr("Noted: {0}. The coach will take it into account.", FEEDBACK_TAGS[tag]), 'success');
  }
}

function parseDuration(raw: string): number | null {
  if (!raw) return null;
  const parts = raw.split(':').map(x => parseNum(x));
  if (parts.some(p => p === null)) return null;
  return parts.length === 1 ? parts[0]! : parts.reduce((t, p) => t! * 60 + p!, 0)!;
}
function fmtDuration(s: number | null): string { return s ? dur(s) : ''; }
