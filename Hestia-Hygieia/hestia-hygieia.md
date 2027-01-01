# Hestia-Hygieia 🧴

**Role:** Self care — products (face, hair, body, beard, teeth…), routines as ordered steps, what to do today,
usage over time, history of changes, optional diary per body area
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · WebUI plugin bundle (Lit, `ui/`)
**Port:** 19018 · Dossier: `docs/work/2026-10-17-selfcare-module/`

---

## Responsibility

- Owns the self care domain: products with their life (wishlist → stock → in use → finished / thrown away,
  level, expiry after opening, price, rating, "lo ricompro"), routines with ordered steps, logs of what was
  done, the optional diary, lists of values (areas, categories, actives, journal metrics, conflict rules).
- Computes everything derived: plan of the day, goal progress and streaks, adherence, product uses and cost per
  use, finish prediction (past bottles, or level), expiry alerts, shopping list, compatibility notes, timeline,
  "what was I using on…".
- **Goals, not calendars**: a routine (and optionally a single step) has a cadence — `daily`, `fixed_days`,
  `target` (at least N times per week/month), `as_needed`. The planner proposes, the user decides.
- **Conflicts are advisory**: active families (retinoid, aha, bha, vitc, bpo…) with seeded rules. Routines whose
  core steps conflict never land on the same day; steps with their own cadence alternate (the most behind wins,
  the other shows "non oggi: X"). A step already done today is a fact and is placed first, so after a retinol
  evening the acid step says "non oggi: <retinolo>" instead of coming back as suggested; when the clash comes from
  another routine done today, X is the product that clashes. Paused steps (`paused_until`) are skipped with their reason.
- Does not call models directly (Oracle is the brain; one use, `selfcare.photo`: reading a pack) and has no database (Archive `selfcare-store`).

## Storage

Archive `/api/selfcare-store/records`: table `selfcare_records (kind, id)` with `data` JSONB, `parent_id`,
`ref_id`, `at`, `updated_at`, `deleted` tombstone, `seq` cursor — same protocol as `hercules-store`.
Kinds: product, event (product history), routine, version (immutable steps per change, with reason and diff),
log, journal, option (user list values), reminder (chain state), alert (last sent).
Hygieia keeps an in-memory mirror pulled by cursor. Archive away → reads keep working
(`[🔄] event=hygieia_mirror_refresh_failed`), writes answer 503.
Archive data epoch: store answers carry `epoch`; when it changes (a backup rollback swapped the database) the mirror is dropped and reloaded from zero (`[🔄] event=hygieia_mirror_reset reason=data_epoch`), so no stale row is written back.

## Planner states

`done` · `due` (behind the goal or a fixed day) · `suggested` (on track, good day for it) · `wait` (too soon after
the last time) · `ok` (goal met this period) · `off` (not a fixed day) · `rest` (as needed) · `blocked` (conflict
with something already done or due today) · `paused`. A target routine is behind when
`remaining*2-1 >= days_left`; spacing between times is `period_days // times`.

## Assistant

- Tools (`selfcare` domain via `module_tool_domains`, REST path `/api/selfcare/tools/<name>`, JSON-RPC `POST /mcp`):
  `selfcare_summary`, `today`, `log`, `products`, `product_get`, `product_add`, `product_update`, `routines`,
  `routine_get`, `routine_create`, `routine_edit` (add / remove / step cadence / pause N days / routine cadence /
  status / reminder / favorite, always with a reason), `undo_routine`, `journal_add`,
  `stats`, `timeline`, `period`, `check`, `shopping` (all prefixed `selfcare_`).
- `GET /api/module/context?budget=&topic=`: short caveman lines (left today, goals behind, alerts). With
  `topic=<signal key>` the text explains that signal (`adherence_drop` → this week per routine done/needed
  and the 4 weeks before; `goal:<routine>` / `streak:<routine>` → hint, last done, streak,
  adherence and the last 4 periods); an unknown topic answers the normal line. Same shape, cut to `budget`.
- `GET /api/module/recap?day=&next=`: piece «Self care» of the daily recap (routines done, products used, due next; alerts as note). Capability `recap_endpoint`.
- Every step change keeps a version; `POST /routines/{id}/undo` goes back.

## Reflection signals (`app/core/signals.py`, docs/work/2026-10-20-layered-reflection)

Deterministic facts published to Archive `signals-store` through `hestia_common.signals_client` (module `hygieia`,
domain `selfcare`); texts speak of «Self care» things, never the module name. Expiry / restock alerts are reminders,
not facts about the user: they are not signals.

| Key | Kind · severity | When | Page |
|---|---|---|---|
| `adherence_drop` | trend · attenzione | weekly adherence this week ≥ 20 points under the mean of the previous 4 weeks | `stats` |
| `goal:<routine_id>` | goal · attenzione | a target routine `behind` its goal and `due` today (planner `goal_state`) | `routine/<id>` |
| `streak:<routine_id>` | milestone · info | `routine_stats` streak reaches 4, 8, 12, 26 or 52 periods | `routine/<id>` |
| `diary` | trend · info (2 days) | today's spoken diary «Day» exists (first 200 chars; `topic=diario` gives it all) | `diary` |

Weekly adherence = Σ min(done, needed) / Σ needed over active routines with a goal (daily = days, fixed days =
matching days, target = times prorated on the days of the week; the open week counts until today; a routine counts
from its first version or first log). Weekly metrics (last 12 ISO weeks): `selfcare.adherence` «Routine rispettate
%» (weeks with something to meet) and `selfcare.journal.<area>.<metric>` «Diario <Area> · <Metrica>» (average of the
journal scores, only weeks with entries; area in the name because metrics like `irritation` exist in several areas).

When: `signals.changed()` (debounced re-evaluation) after routine done / undone / skip, quick routine and its undo,
log delete, journal add / delete, the MCP `log` / `journal_add` tools and once after warm-up; agenda job
`hygieia.signals` (daily 17:30, editable in the agenda) → `POST /api/selfcare/signals/run` →
`{written, retracted, signals, metrics}`.

## Reminders and alerts (few, never piling up)

- Agenda job `hygieia.planner` (daily 20:30, editable in the agenda) → `POST /api/selfcare/reminders/run`.
  Only when the common switch `hygieia.reminder.enabled` is on (off by default), and only routines with their
  own reminder switched on, state `due`, not silenced, not already sent today, and under
  `hygieia.reminder.max_per_week` per routine. Event built by `hestia_common.reminders.reminder_event`. Hermes `service.action_required` with
  `replaces: selfcare.reminder.<routine_id>` (one live reminder, Hermes adds the skip counter); target `owner`.
  Actions: **Fatto** (resolves → `quick/routine/{id}`), **Salta** (`routines/{id}/skip`), **Non questa
  settimana** (resolves → `routines/{id}/snooze`).
- Agenda job `hygieia.alerts` (daily 10:00) → `POST /api/selfcare/alerts/run`: expiring / running out / finished
  but still in a routine, at most once a week per product (`replaces: selfcare.alert.<type>.<product_id>`),
  actions **Buttato** / **Ricomprato**.
- Every notification carries `_link` to its plugin page (`routine/<id>` for reminders, `products/<id>` for alerts).
- Texts are short plain Italian, readable aloud as-is (future audio client).

## Client UI (plugin contract)

Icons, never emoji (DESIGN-SYSTEM rule, `docs/work/2026-10-20-icons-in-clients`): `<hxk-icon name tone>`. Slots sun/moon/sparkle, events (bag, unlock, trend-down, check, trash, star, repeat, note, book), alerts hourglass/cart/alert; body areas are labels only.

Bundle `ui/src/index.ts` → `/ui/webui/hygieia.js` (built in the Dockerfile). One entry in the menu; `careSide` (`ui/src/care.ts`) draws the
side bar on every page: today, products (+ `:id`), routine (+ `:id`), groceries, works («What works on me»), diary, stats.
Widgets: today (quick chips, counts only: the frame draws the title), next, products (alerts), week.
Quick actions: done (routines to do today + favorites, undo), use (favorite products, undo).
A UI change needs `up-all.bat --build hygieia`.

## Settings (Themis, `hygieia.*`)

default_pao_months (12), reminder.enabled (false) and reminder.max_per_week (2) from
`hestia_common.reminders.reminder_settings` (same two settings in every module; each routine still chooses its own
reminder), notifiche.voce (true: notifications also as voice, `voice_setting`), alerts.enabled (true), alerts.expiry_days (30), alerts.restock_days (14). The diary has no switch: it is
there and used only when wanted. Week start and currency are the personal settings `themis.personal.week_start` /
`themis.personal.currency` (owner Themis, read with `follow_personal()`), never a module copy.

## Spoken evening diary and the watch (W4, dossier `docs/work/2026-10-24-whole-cindy-brainstorm`)

- **Diario a voce** (B9): the evening recap piece carries the button «Tell me about your day» (`recap.piece(...,
  actions=)`, a `command` action that opens the tool `selfcare_diary_voice`) until today has a «Day» entry.
  Telegram asks for a voice note; `POST /api/selfcare/journal/voice {audio:{data_b64, mime}|audio_b64, date?}` →
  Echo transcribes it (use `hygieia.diary`, declared in the Hub registration, recording kept) → journal entry
  area `day`, note = transcript, tag `voice`, source `voice`, `audio_id`. Reflection reads it (signal `diary`).
- **Sleep from the watch** (B10): Hecate pushes feed `wearable.daily` (`hestia_common.feeds`) to
  `POST /api/selfcare/wearable`; the night becomes one diary entry area `sleep` per date (id `device-sleep-<date>`,
  quality 1–5 from the sleep score, duration and deep sleep in the note, source `device`). A night the owner deleted
  never comes back.

## API (via Hub `/route/hygieia/...`)

See `Hestia-Swagger/swagger.yml` tag *Hygieia*. Groups: meta/options, products (+status, level, repurchase,
use), routines (+undo, plan, done, skip, snooze), today, logs, journal (+voice), wearable, stats, timeline, period, alerts,
shopping, check, summary, overview, export, quick (Home chips), reminders/run, alerts/run, signals/run.

## Export and import (`/api/transfer/*`, dossier `docs/work/2026-10-20-import-export`)

Sections over `selfcare-store`: `products` (product + its history events) · `routine` (routine + versions) ·
`log` (log) · `diary` (journal) · `lists` (option). A routine pulls its products and options. Reminder chain
state and alerts are never exported. Settings travel through Themis.

## Configuration (infrastructure only)

`SERVICE_NAME`, `SERVICE_BASE_URL`, `HUB_API_URL`, `TZ` (local day for goals and reminders), `HYGIEIA_UI_DIST`.

## Tests

`python -m pytest -q -m "unit or api" Hestia-Hygieia/tests` (fake Archive in memory, no network; `test_signals.py`
mocks the signals transport).


## Coach of the weekly plan (dossier `docs/work/2026-10-20-coach-of-every-kind` §7.2)

Hub tag `coach`; `app/core/coach.py` mounted with `hestia_common.coach.CoachRouter` (needs + review).
- **Needs**: each active routine → a `slot` (`routine.<id>`) with its cadence, part of day, `not_same_day` from the
  known conflicts and `not_same_day_as`, and `with {tag, same_day}` from the routine's new field `plan_with`
  (e.g. a mask the same day as the scrub). Supplements (category `supplement`) are information only: the summary
  lists them, no plan item.
- **Reports**: routine logged → done/skipped for `routine.<id>`; cadence/status/slot/conflict/`plan_with` change →
  changed (re-plan). Tool `selfcare_routine_edit` takes `plan_with`.

## Telegram card (`display`)
`GET /api/selfcare/today` and `GET /api/selfcare/overview` (tools `selfcare_today`, `selfcare_summary`) return a `display` card: routines with state (da fare in orange, fatta in green), the steps of today, a «Fatta: <routine>» button for the first one due; the overview with alerts, products in use, routines and Oggi / Prodotti / Statistiche. Built with `hestia_common.display`; Hestia-MCP keeps it only for Telegram (docs/work/2026-10-23-telegram-from-scratch §6).

`selfcare_today` also gives the assistant `products_used`: what was really used that day, in a routine or on its own.

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Page pattern (2026-11-28)

The pages use the shared header; the in-page nav row of Today and the back link of the journal are gone (sub-pages are shell tabs). Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

Page review (2026-11-28, `docs/work/2026-11-28-page-by-page-review` group 3): diary tags carry people's labels (`catalog.JOURNAL_TAG_LABELS`, `tag::Little sleep`…, translated at the edge); the stored values stay the same; past entries show the labels too.

### Plain errors in the plugin (2026-11-28)

The plugin decides «offline» / «not available» on `r.status` (the host now gives `r.error` as a sentence for people, not a code). Dossier `docs/work/2026-11-28-real-test-webui-fixes`.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: help on «Deadline alert».

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
The timeline names areas and scores of the diary in the owner's language, scores as «n/5»; the form shows the units translated.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

- «Already marked» is said with the name and the day; the notes of the week rules and the category shown by the widget are in the owner's language.
- The buttons of the widgets keep their size when the widget is short of room.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign`)**: the page's sheets have an opaque background (`--surface-float`).

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: the care reminders and the product notices: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

## Pages of 2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.12)

- `POST /routines/{id}/tick {step_id, done, date?}` (`"*"` = every step of the day): the log of the day is created with the first tick
  (`partial`), becomes `done` when every needed step is ticked (only then the weekly plan is told) and is deleted with the last one. The plan of
  a routine says `complete`, `done_at`, `skipped_id`. Logging «done» after some ticks completes the rest.
- `finish_estimate` = `{left, days_left, date, basis, guess}`; `level_at` is the day the owner said the level. `guess` = from the uses and
  `catalog.PER_USE`, needs a size in ml or g and three uses.
- Photos: `POST|GET|DELETE /products/{id}/photo` (`size=thumb|medium|original`), three sizes in Archive blobs (`hestia_common.photos`), kept by a
  repurchase and dropped when no pack shows them. `POST /read-photo` proposes the fields, saves nothing. `POST /attachments`: a chat photo whose
  caption has a word of `selfcare.attachment_hint` (`words.json`). Without a word too, when Oracle
  sees the pack of a product (`about`); `undo` = the new product, or only the picture when the product was already there.
- `PUT /skin {feel: good|dry|irritated|null}`: one diary entry a day (`skin-<date>`). `GET /works` (tool `selfcare_works`): before and after.
- A clash with `apart` (`catalog.CONFLICTS`) counts only at the same time of day.

**2026-12-23** (dossier `docs/work/2026-12-23-typed-numbers`): the price, size and scores of a product is read as a person writes it («82,5», «1.250», «1.250,50 €») with `hestia_common.typed_numbers`.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). A photo from the chat that no longer exists is a 404. words of the owner are read as keys (areas, types, actives, levels, states); names keep letters of every alphabet; a deleted product leaves its step by name; a new routine is judged from the day it was born; the first days of a week raise no «drop»; the diary page shows the day told by voice and the sleep. A mirror never loaded answers 503 instead of «nothing», and a silent archive is not waited for at every call (5 s pause). The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. Products and diary are exported also without «Include photos», pictures aside. `Hub.ok` raises `HubError(503)` when nobody answers, handled like the other errors of a service.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

Products and routines are found in the owner's words (`hestia_common.search.named`).

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers without prices and budget; routines and diary can be marked without network and leave later (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`); what waits is drawn as done.

### On the home and on the path of the day (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
`app/core/day.py`: `GET /tile` (steps of this part of the day on a ring) and one step per routine (`GET /api/module/day`), the face before everything else, done in one tap.
The recap no longer says what was not done or skipped.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute». Every product (with its picture), routine and diary area is taken for use without network (`on_device(each=…)`).

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): what the module answers in chat says the page of the site where it lives (`display` `open`), opened by the button under the answer.

- **What is open, for the assistant** (2027-01-01): the pages tell the site the product or the routine open (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.

**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`): a product keeps every price (`prices`), more shops (`links`), its `role` (`main` / `spare`: the spare one is never
taken before the main one) and the state `returned`, which like `finished` stays in the history.

**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`): the evening face step has a rank of +200 minutes in its part of the day, so it comes after dinner on the path.

**2027-01-01, same shape as the supplements** (dossier `docs/work/2027-01-01-day-food-training`): a routine is a card with its products as pictures (`product.photo` in the steps of the plan), each one ticked with a tap, or «All done». The reason of a step that is not for today stays under it.
