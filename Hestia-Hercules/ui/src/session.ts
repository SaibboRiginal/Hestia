/** What the pages share about a workout: starting one (local first, so it works in the gym without network) and the plan of its sets. */
import { tr } from '@hestia/webui-sdk';
import type { HestiaHost } from '@hestia/webui-sdk';
import { Local, nowIso, uuid } from './data';
import { localDay, today } from './util';

/** Rest timer shared by the live page and its widget (module scope survives navigation). */
export const rest = { until: 0, total: 0, label: '', notified: false };

export function planFor(L: Local, t: any): any[] {
  return (t.items || []).map((it: any) => {
    const sug = L.suggestions[it.id];
    const planned = (sug?.sets || it.sets || []).map((p: any) => ({
      type: p.type || 'normal', reps_min: p.reps_min ?? null, reps_max: p.reps_max ?? null, weight_kg: p.weight_kg ?? null,
      rpe: p.rpe ?? null, duration_s: p.duration_s ?? null, distance_m: p.distance_m ?? null, reps_target: p.reps ?? p.reps_target ?? p.reps_max ?? null,
    }));
    return { id: uuid(), exercise_id: it.exercise_id, superset: it.superset ?? null, rest_seconds: it.rest_seconds ?? null,
             notes: it.notes || '', template_item_id: it.id, planned, skipped: false, replaced_from: null };
  });
}

export function todayCheckin(L: Local): any {
  const rows = L.list('checkin').filter(c => c.at && localDay(c.at) === today()).sort((a, b) => a.at.localeCompare(b.at));
  return rows[rows.length - 1] ?? null;
}

/** Start a plan (null = free workout) and open the live page; one in progress is never replaced. */
export function start(host: HestiaHost, L: Local, t: any | null): void {
  if (L.activeSession()) host.toast(tr('A workout is already in progress'), 'warning');
  else {
    const c = todayCheckin(L);
    L.put('session', uuid(), {
      name: t ? t.name : tr('Free workout'), status: 'active', started_at: nowIso(), template_id: t?.id ?? null, program_id: null,
      exercises: t ? planFor(L, t) : [], readiness: c ? { energy: c.energy, sleep: c.sleep, pain_areas: c.pain_areas, time_minutes: c.time_minutes } : {},
      source: 'live', notes: '', adaptation_id: null,
    });
  }
  host.navigate('live');
}

/** Planned sets of a block that are not warm-ups. */
export const working = (b: any) => (b.planned || b.sets || []).filter((p: any) => p.type !== 'warmup');
