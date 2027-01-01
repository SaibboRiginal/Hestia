# Hestia-Hercules 🏋️

**Role:** Gym coach — exercises, workout templates, live sessions (offline), records, progress, goals, adaptation;
light outdoor activities (run, bike, walk) planned with the weather
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · WebUI plugin bundle (Lit, `ui/`)
**Port:** 19019 · Dossier: `docs/work/2026-10-17-coach-module/`

---

## Responsibility

- Gym / weights; outdoor activities only as light intentions and a done/not-done log (no GPS, pace or heart
  rate: Garmin stays the tracker). See «Outdoor activities» below.
- Owns the training logic: catalog (115 seeded exercises, Italian names, muscles, joints, equipment, pattern),
  templates (workout types) with progression rules, programs (weekly or rotation), live sessions, sets,
  measurements, goals, check-ins, feedback, adaptations, day plans (skip / move).
- Computes everything derived: e1RM (Epley/Brzycki), PRs, volume per muscle/group, progression suggestions
  (double, linear, rpe), stalls and deload hint, goal progress and streak, warm-ups, plate maths.
  Bodyweight exercises plan what you type (extra load, assistance), never the bodyweight-based load the records use:
  `bodyweight_reps` and `assisted_bodyweight` progress by reps only, `weighted_bodyweight` adds kilos to the ballast.
- **Adaptation is a conversation**: the assistant calls `fitness_adapt_today` with what Marko says (pain,
  energy, time, missing equipment, intent); Hercules applies its rules and returns the plan + trace; nothing is
  applied until `fitness_apply_adaptation`; `fitness_restore_today` goes back. No Hermes proposal cards.
- Does not call models (Oracle is the brain) and has no database (Archive `hercules-store`).

## Storage and offline sync

- Archive `/api/hercules-store/records`: one table `hercules_records (kind, id)` with `data` JSONB,
  `parent_id`, `ref_id`, `at`, `updated_at`, `deleted` tombstone, `seq` (global sequence = sync cursor).
  Writes are last-write-wins by `updated_at`; older writes come back in `stale`.
- Hercules keeps an in-memory mirror pulled by cursor. Archive away → reads keep working on the mirror
  (`[🔄] event=hercules_mirror_refresh_failed`), writes answer 503.
- Archive data epoch: store answers carry `epoch`; when it changes (a backup rollback swapped the database) the mirror is dropped and reloaded from zero (`[🔄] event=hercules_mirror_reset reason=data_epoch`), so no stale row is written back.
- Clients: `GET /api/hercules/bootstrap` once, then the outbox goes to `POST /api/hercules/sync`
  `{device_id, cursor, ops:[{op_id, kind, id, action: upsert|delete, fields, updated_at}]}` →
  `{applied, rejected, stale, changes, cursor, suggestions}`. Ops are idempotent (replay safe); ids are client UUIDs.

## Assistant

- Tools (`fitness` domain via `module_tool_domains`, REST path `/api/hercules/tools/<name>`): `fitness_summary`,
  `next_workout`, `history`, `exercise_stats`, `search_exercises`, `templates`, `start_session`, `log_sets`
  (natural text: "panca 80x8, 80x8; trazioni 8, 7"), `finish_session`, `checkin`, `adapt_today`,
  `apply_adaptation`, `restore_today`, `skip_day`, `postpone`, `feedback`, `edit_template`, `undo_template`,
  `log_measurement`, `set_goal`, `plan_activity`, `confirm_activity`, `log_activity`, `activities`,
  `activity_outcome`, `cancel_activity` (all prefixed `fitness_`).
- `GET /api/module/context?budget=&topic=`: short lines (next workout, week vs goal, recent PRs, stalls, feedback to
  discuss). With `topic=<signal key>` the text explains that signal (`stall:<exercise>` → last 4 exposures,
  `pr:<exercise>` → records of the last 14 days, `deload` → the low check-ins,
  `week_goal` → goal hint and days left); an unknown topic answers the normal line. Same shape `{module, domain,
  updated_at, text}`, cut to `budget`.
- `GET /api/module/recap?day=&next=`: piece «Training» of the daily recap (sessions with sets/minutes, records, next
  workout, goal note; a planned day without a workout is not told) plus outdoor lines: activities done, slots planned tomorrow (`Activities.recap`). Plain facts, capability `recap_endpoint`.
- Template edits by the assistant keep the previous revision (`POST /templates/{id}/undo`).

## Reflection signals (`app/core/signals.py`, docs/work/2026-10-20-layered-reflection)

Deterministic facts published to Archive `signals-store` through `hestia_common.signals_client` (module `hercules`,
domain `fitness`); texts say «Training» things, never the module name. No LLM, no new judging logic.

| Key | Kind · severity | When | Page |
|---|---|---|---|
| `stall:<exercise_id>` | trend · attenzione | `progression.stall` (setting `hercules.stall.exposures`), exercise trained in the last 30 days | `exercises/<id>` |
| `deload` | trend · attenzione | ≥ 3 check-ins with energy ≤ 2 in 7 days | `training` |
| `pr:<exercise_id>` | milestone · info, ttl 3 days | `records.recent_prs` of the last 3 days | `exercises/<id>` |
| `week_goal` | goal · attenzione | a weekly goal `behind` with ≤ 2 days left | `progress` |

Weekly metrics (last 12 ISO weeks, current included; weeks before the first workout left out): `fitness.sessions`
«Workouts», `fitness.volume` «Volume (kg)», `fitness.energy` «Average energy» (only weeks with check-ins).

When: `signals.changed()` (debounced re-evaluation) after sync with ops, session finish/delete, set delete, check-in,
quick done/undo, import, the MCP finish/check-in tools and once after warm-up; agenda job `hercules.signals` (daily
17:30, editable in the agenda) → `POST /api/hercules/signals/run` → `{written, retracted, signals, metrics}`.

## Reminders (off by default)

Agenda job `hercules.reminder` (daily 18:30, editable in the agenda) → `POST /api/hercules/reminder/check`.
Sends only when enabled, a goal is behind, nothing done or skipped today, no live session, and under
`hercules.reminder.max_per_week`. Hermes `service.action_required` with `replaces: hercules.reminder`
(one live reminder) and actions **Segna fatto** (`resolves: true`) / **Salta oggi**; target `owner`;
`_link` opens the plugin page `training`.

## Client UI (plugin contract)

Icons, never emoji (DESIGN-SYSTEM rule, `docs/work/2026-10-20-icons-in-clients`): `<hxk-icon name tone>`. Favourites star (warning), streaks flame, records trophy, rest timer; energy 1–5 as numbers (1 with battery-low).

Bundle `ui/src/index.ts` → `/ui/webui/hercules.js` (built in the Dockerfile). Pages: training (the week, `week.ts`), live (one
exercise at a time, `live.ts`), plans, plans/:id, exercises, exercises/:id, history, history/:id, progress, body; the plugin draws the side bar
(`trainSide`), `adapt.ts` is the «How is the day?» window of both. Widgets: prossimo (name always visible; exercise list only in size l), settimana,
fatto, record, esercizio, muscoli, peso, live (settimana also shows «Corsa 1/2» per open intention). Quick actions:
fatto (one tap per template, undo), inizia, peso, corsa («I went running», km optional, undo), salta.
A UI change needs `up-all.bat --build hercules`.

## Settings (Themis, `hercules.*`)

units, rest.default_seconds, bar_weight, plates, warmup.scheme, increment.{barbell,dumbbell,machine,cable},
e1rm_formula, stall.exposures, adapt.low_energy, adapt.weight_cut_pct, skip_mode, reminder.enabled (false),
reminder.max_per_week (2) and notifiche.voce (true: the reminder also arrives as a voice message / «Ascolta») from
`hestia_common.reminders`. Week start is the personal setting
`themis.personal.week_start` (shared by every module).

## API (via Hub `/route/hercules/...`)

See `Hestia-Swagger/swagger.yml` tag *Hercules*. Main groups: bootstrap/sync, exercises, templates (+undo),
programs, next, sessions (start, start-next, log-text, sets, finish, discard), week (the page: days, activities, loads), plans/days (skip, postpone: a busy day changes place),
checkin, feedback, adapt (+apply, restore), measurements, stats, records, goals, summary, quick (Home chips),
import (Strong/Hevy CSV preview + commit, idempotent), export (csv/json), reminder/check, activities (week,
propose, `{plan}/confirm`, `{plan}/slots` (+`/{slot}/done|missed|moved|ask`), `{plan}/keep`, `DELETE {plan}`, log,
`DELETE log/{id}`, quick-run, morning, sync-calendar), signals/run.

## Export and import (`/api/transfer/*`, dossier `docs/work/2026-10-20-import-export`)

Sections (hestia_common.transfer over `hercules-store`): `exercises` (exercise) · `plans` (template, program) ·
`sessions` (session + its sets) · `measures` (measurement) · `goals` (goal, plan) · `feedback` (checkin, feedback).
Choosing a session pulls its template and exercises. Reminder and adaptation rows are runtime state: never exported.
Settings travel through Themis.

## Configuration (infrastructure only)

`SERVICE_NAME`, `SERVICE_BASE_URL`, `HUB_API_URL`, `TZ` (local day for goals/streaks), `HERCULES_UI_DIST`.

## Tests

`python -m pytest -q -m "unit or api" Hestia-Hercules/tests` (fake Archive in memory, no network; `test_signals.py`
mocks the signals transport).


## Coach of the weekly plan (dossier `docs/work/2026-10-20-coach-of-every-kind` §7.1)

Hub tag `coach`; `app/core/coach.py` mounted with `hestia_common.coach.CoachRouter`.
- **Needs**: a weekly program → one `workout.<weekday>` block per program day still to do this week; otherwise an
  "N a settimana" goal → one `workout` block with `count` = what is left. Tags `workout`, `effort:N`, muscle groups;
  deload suggested → lower effort and a note. No goal and no weekly program → no need.
- **Fit**: the adaptation engine's time-limit rule (short version of the day's workout).
- **Placed**: kept in memory; the summary says «Nel piano: giovedì 18:30» and the reminder gives the time.
- **Reports** (`CoachClient`, background): done on finish/quick done/sync, skipped on skip day, changed on postpone
  and on goal/program save. **Review**: sessions done vs the weekly goal, deload/stall flags.
- Settings: `hercules.coach.time_of_day` (evening), `hercules.coach.min_minutes` (30), group «Weekly plan».


## Outdoor activities (dossier `docs/work/2026-10-20-weather-hecate` §3.8)

`app/core/activities.py`. «Ho voglia di correre 2 volte questa settimana» → `fitness_plan_activity` picks the best
slots of the week (pure `score_hour`/`best_of_day`/`pick_slots`): dry, daylight, comfortable temperature, little wind,
free in Marko's calendars (Hecate events) and not on top of another planned slot; back-to-back days avoided when
there is a choice. Weather = Hecate forecast at the place (saved place name, city, or Casa). Nothing reaches the
calendar before `fitness_confirm_activity` (all slots, some by number, or times Marko chose).
- **Calendar «Workouts»** (Google, ensured through Hecate `calendars`): one event per confirmed slot (30' reminder),
  each finished gym session and each logged activity → training history. Marko's other events are never touched.
  Done/missed shows as ✓/✗ in the Google title (Google has no icons). Links in store kind `calendar_link`.
- **«L'hai fatto?»**: agenda task `hercules.activity.<slot>` 30' after the slot → Hermes (key = the task key)
  with Fatto / Non fatto / Spostato (moved = the best slot left this week or the given time). Answering in chat or
  the plugin closes the live question (Hermes `closes`).
- **Morning coach** agenda job `hercules.activity_morning` (daily 07:30, editable): only with an open intention
  still behind; rain on today's slot → «Pioggia alle 19:00 per la corsa: meglio alle 11:00?» (Sposta / Tengo);
  otherwise a good window today → «Ottimo giorno per la corsa: 18:00–18:45, 16°, Sereno · Corsa 0/2» (Pianifica /
  Non oggi). At most one message a day (`activity_nudge`).
- **Weekly plan**: open intentions with times neither done nor planned are coach needs `activity.<plan>` (block,
  tag `outdoor`, priority `could`); the planner keeps them out of rainy/dark hours. A log reports `done`.
- Store kinds `activity_plan`, `activity` (written by the server only; refused from the offline sync),
  `calendar_link`, `activity_nudge`.

## From the watch (feed `wearable.daily`, dossier `docs/work/2026-10-24-whole-cindy-brainstorm` W4 B10)

Hecate pushes each day read from Garmin to `POST /api/hercules/wearable` (`hestia_common.feeds`, declared as
`capabilities.feeds`). Outdoor activities (corsa, bici, camminata, nuoto) become done activities like «I went running»
(`activities.log(..., ext="garmin:<id>")`: a planned slot that day is closed); each device activity is logged once,
and one the owner deleted never comes back. Strength workouts stay with the gym sessions. Today's sleep score and
morning body battery (or training readiness), 0–100 → 1–5, become the day's check-in (`source: device`) only when
there is no check-in made by hand; the adaptation of today's workout reads it like any check-in.

## Telegram card (`display`)
`GET /api/hercules/summary` (tool `fitness_summary`) also lists the week's logged activities (runs, walks, rides:
line «Activity: …», field `activities_week`), not only gym sessions.
`GET /api/hercules/summary` and `GET /api/hercules/next` (tools `fitness_summary`, `fitness_next_workout`) return a `display` card: the week lines with Inizia / Come mi sento (or Registra serie / Concludi during a session); the next workout with exercises, sets and suggested weight, buttons Inizia (preset template) / Adatta a come sto / Sposta / Salta oggi. Built with `hestia_common.display`; Hestia-MCP keeps it only for Telegram (docs/work/2026-10-23-telegram-from-scratch §6).

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Counts through the SDK `plural()` («1 esercizio», «1 allenamento»); templates offline text «Open Training…».


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.
**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; English texts in `Hestia-Shared/hestia_common/locales/en/messages.json`.

**2026-11-16** (dossier `docs/work/2026-11-16-name-everywhere`): the fixed texts of this module that speak of the assistant
as a person (pages, help, agenda titles, notes) write `{assistant}` and say the name the owner chose; texts about the
app keep «Hestia».

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): texts and page descriptions that spoke of «Hestia» as the assistant use the chosen name (`{assistant}`).

**2026-11-17 (fix while merging the LLM bus, dossier `docs/work/2026-11-16-bus-llm`)**: the morning coach line has one phrase per activity (`GOOD_DAY` in `core/activities.py`), so each language puts its own article («Ottimo giorno per la corsa», «per il nuoto»); the English-source change had dropped «la».

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Search everything (2026-11-28)

Provider «Workouts» for the WebUI «Search everything» box: `GET /api/hercules/search/workouts?q=` (plans by name, exercises, muscles; then past workouts; opens the plan or the session). Dossier `docs/work/2026-11-27-webui-rethink` piece 3.

### Mascot reactions (2026-11-28)

When a workout is finished the live page tells the WebUI `host.event("workout_done", {records})` (records = new PRs, first lifts excluded): the mascot cheers, prouder with a record. Dossier `docs/work/2026-11-27-webui-rethink` piece 4.

### Plain errors in the plugin (2026-11-28)

The plugin decides «offline» / «not available» on `r.status` (the host now gives `r.error` as a sentence for people, not a code). Dossier `docs/work/2026-11-28-real-test-webui-fixes`.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: help on bar weight, increments, max formula (Epley vs Brzycki) and load reduction.

### Applying a proposed adaptation (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
`POST /api/hercules/adapt/apply` without an id applies the latest proposal of the last 18 hours, so «apply it» works from
every client. An exercise is found by name or by id.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

- The live workout does not stop on a warm-up set without a load; a plan still being written no longer asks for a workout that does not exist.
- Names of the records are in the owner's language.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: the workout reminder and the outdoor advice: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): sets written by hand and imported exercise names are read without patterns that slow down on long text; ids made by the page come from the browser's secure generator.

**2026-12-23** (dossier `docs/work/2026-12-23-typed-numbers`): in the sets written by hand a weight can have the comma: «squat 82,5x8, 80x8» or «82,5x8,80x8»; «8,7,6» is still three sets of repetitions, and «80 kg x 8» can have the spaces.

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): in the running workout a weight typed but not confirmed follows its set when warm-ups are added or removed, and is dropped when the exercise is replaced; weights are written with the language's decimal separator.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is refused before anything is saved (a run with a wrong date was saved and then failed); a file that is neither Strong nor Hevy answers with the reason instead of an error. Review before 1.1.0 (docs/work/2026-12-23-three-review-rounds): weights go up from the one really used, a light one never becomes zero; the watch counts one check-in a day; pain days counted once; unknown pain words are said; «Skip» undone gives back a workout moved there; on a rest day «Move» takes the next workout from its own day; an adaptation applies once; imports in pounds and with the new Strong columns; a finished or removed workout reaches the calendar from every client; one unreadable row never blocks the phone; an archive never read answers 503. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. `Hub.ok` raises `HubError(503)` when nobody answers, handled like the other errors of a service. Export and import carry the activities (runs, swims, walks) and their weekly plans.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

`fitness_adapt_today` is read-only: it proposes, `fitness_apply_adaptation` changes the workout.

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers (a live session keeps its own copy, as before) (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`); what waits is drawn as done.

### How did it go? (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
For who trains with the gym's own app and types nothing there. `app/core/after.py`, page `done` (`ui/src/done.ts`):
- which workout (any plan, any day, the likely one first) or an activity (run, walk, stretching…), the weights of the last time, «All the same» or what
  changed by buttons or words («bench 62.5, rows 4x10, the rest the same»), then easy · right · hard. Repeated spaces in the words count as one. No model: it works without the brain and without network.
- `POST /done` carries the id made on the device (twice = once) and `at`, the time it was really done; the answer says records and the weights for next time.
- Exercises of a past day without a plan («yesterday bench 4x8 with 60»): `fitness_log_sets` / `POST /sessions/log-text` with `date`
  save a finished workout of that day (`After.sets_done`); told in more messages they end in the same one.
- Sets written the other way round («4x8 60kg», «60 kg 4x8», «4x8x60») are read as weight x reps x sets (`weight_first`); a
  sentence with bare numbers («4 sets of 8 with 60») is given back as not understood, never saved as repetitions.
- Short names mean the common exercise («bench», «row», «curl», «rematore»: `hercules.exercise.<slug>` in `words.json`, read at
  every search, also for a store seeded before); only then the closest name.
- A set logged wrong: `fitness_fix_set` / `POST /sessions/fix-set` (`exercise`, `number` from 1 or empty = the last, `weight`, `reps`,
  `remove`), in the workout in progress or in the last one done. Both answers carry `sets_now`, every set as it stands.
- Chat and Telegram: tool `fitness_log_done`, the assistant asks the few questions by herself.
- The plan of the gym comes in from a screenshot (`/plan-photo`, or a photo in chat): read by Oracle `hercules.plan_photo`, looked at, then saved.
- `GET /tile`: the workouts of the week as dots. `GET /api/module/day`: today's workout, the activity slots, what was done.
- Week page, summary, recap and signals no longer say what was not done (`missed_streak` is gone).

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute». Every template, exercise and past session of the lists is taken for use without network (`on_device(each=…)`).

- **What is open, for the assistant** (2027-01-01): the pages tell the site the plan, the exercise, the workout open (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.
**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`):
- **Physical limits** (`limit`: area of the body, `avoid` or `careful`, note, until; page «My body», tool `fitness_limits`, `/limits`): every adaptation replaces what
  loads an area to avoid (reason `limit`) and says with what to take care; the plan shows it under the exercise.
- **How a set is done**: `per_side`, `tempo` (seconds down-pause-up-pause) and `hold_s`, in the plan, in the live workout and in what was done.
- An exercise **replaced** keeps what it was (`replaced_from`) and why (`replaced_reason`: pain, limit, equipment, choice or his words).
- An activity keeps `hr_avg` and `hr_max` (his words or the watch); the pace per km is computed.

**2027-01-01, what do I train today** (dossier `docs/work/2027-01-01-day-food-training` §3.7, `app/core/advice.py`). Without a programme and without a day chosen by him, `next_workout` is advice from the last 14 days:
a muscle group with at least 3 hard sets today or yesterday rests, a workout that is mostly on one of his limits (`avoid`) waits, then comes the one whose muscles have been still the longest. Four days in a row,
or already trained today: rest. Pure rules, each answer has its `reason`, `rest_day` and `choices[{id, name, why, ok}]`; `GET /next?wish=legs` (tool `fitness_next_workout`, `wish`) starts from the muscles he wants.
The week page shows the reason and the other workouts, one tap to start; the step of the day says «if you like», and is not there on a rest day. A programme or a day he chose always wins.

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): the blocks of the page progress sit on the WebUI's shared grid (`<hx-board>`): the owner moves and resizes them with «Arrange the blocks».
