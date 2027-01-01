# Hestia-Psyche 🙂

**Role:** How the owner feels over time («Mood») — mood, energy and stress check-ins, written down by a tap or
quietly by the assistant when he says how he feels in chat; trend, insights and signals like a coach
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · `hestia_common.module_kit`
**Port:** 19029 · Dossier: `docs/work/2026-10-30-mood-diary/` (SPEC v2.0)

---

## Responsibility

- Check-ins in Archive `mood-store`, kind `mood` (`ref_id` = local date): `mood` 1–5 (required), `energy` and
  `stress` 1–5, `labels` (stanco, carico, sereno, contento, motivato, annoiato, nervoso, ansioso, triste, giù,
  arrabbiato, malato), `causes` (lavoro, sonno, persone, salute, sport, soldi, casa, tempo libero, meteo), `note`,
  `quote` (the owner's own words when it came from chat), `source` (`chat | tap | webui | telegram | external |
  checkin`). Words outside the vocabulary are dropped; future dates refused.
- **Quiet capture** (capability `mood_capture_endpoint` = `/api/mood/capture`): Oracle sends what it understood from
  a chat message after the answer, with no confirmation (Marko 2026-10-30: «l'assistente deve essere
  intelligente»). A capture within `psyche.capture.merge_minutes` (default 120) of today's previous chat capture
  updates it (labels and causes joined, quotes joined) instead of adding a row. `POST /api/mood/capture/undo`
  («non segnarlo») removes today's last chat capture; taps and manual entries are never touched by it.
- Everything derived is computed here, deterministically (no model): day summary (the last check-in of the day
  wins, plus min/max and every label), history, insights in plain sentences (30 days vs the 30 before, energy, best
  and worst weekday over 90 days, frequent words, causes that come back on bad and good days — «sembra», never a
  cause; fewer than `psyche.insights.min_days`, default 7, days → it says how many are missing).
- **Patterns** (`Psyche.patterns`): a cause marked at least 3 times in 60 days, on days that are heavy (≤ 2) or good (≥ 4) at least 60% of the
  times and 25 points more than the days without it. «It is not so» (`PUT /patterns/{key}`, tool `mood_not_so`, kind `refused`) hides it for good.
- A chat capture keeps `seen: false` until the owner reads it on the page (`captured` in `GET /today`).
- **Reflection** (`signals_client`, module `psyche`, domain `mood`): signals `mood_drop` (7-day mean ≥ 1 under the
  3 weeks before), `low_streak` (3+ days mood ≤ 2), `energy_low` (3+ days energy ≤ 2), `good_streak` (5+ days ≥ 4,
  milestone); weekly metrics `mood.avg` «Average mood» and `mood.energy` «Average energy». Athena links them with the
  other domains' weekly series (sleep, training, spending…): Psyche never reads another module's data.
- **Recap** piece «Mood» (order 28, `private`: never in the title sentence of «Today»): today's mood and words; a gentle line when energy or mood has been low for 3+
  days; action «How are you?» (opens `mood_log`) while today has nothing.
- **Check-in**: agenda job `psyche.checkin` (20:30, the owner moves or pauses it in the agenda) sends one Hermes
  question «How did today go?» with «Down / So so / Good» only when `psyche.reminder.enabled` (shared
  `hestia_common.reminders`, off by default) and today has no check-in. Agenda job `psyche.signals` (17:30).
- Context contract (tag `context`): `GET /api/module/context` = the last 7 days in one line (`topic=insights` →
  the insights sentences).
- Export/import section `mood`.

## Settings (Themis)

`psyche.capture.merge_minutes` (120), `psyche.insights.min_days` (7), `psyche.reminder.enabled` (false),
`psyche.reminder.max_per_week` (7).

## API (`/api/mood`)

`GET/POST /api/mood` (`days`) · `POST /tap` · `GET /today` (`date`) · `GET /trend` · `PUT /patterns/{key}` · `GET /history` · `GET /insights` · `GET /options` ·
`POST /capture` · `POST /capture/undo` · `POST /signals/run` (agenda) · `POST /checkin` (agenda) ·
`PUT/DELETE /{id}` · `GET /api/module/context` · `GET /api/module/recap`.

## Tools (Telegram area «Mood»)

`mood_log` (only when the owner asks; chat phrases are captured on their own), `mood_today`, `mood_history`,
`mood_insights`, `mood_not_so`, `mood_delete` (`id` or `last=true`). Clients `telegram`, `ui`, `external`.

## WebUI plugin

Pages **Mood** (`psyche-mood`, «Today»: five faces, one touch writes; words, causes, two lines, energy and stress; `?data=` = a day of the past),
**How I'm doing** (`trend`: five weeks, days of the week, one pattern) and **My diary** (`diary`), with one side bar (`moodSide`). Widget «Mood» (`psyche-widget`, s/m): today's face or the five one-tap faces, the last
7 days. Quick action «How are you?» (`POST /api/mood/tap`). Icons `frown`, `meh`, `smile`, `laugh` (no emoji).

## Tests

`Hestia-Psyche/tests/test_psyche.py` and `tests/test_webui_plugin.py` (FakeArchive, no network). The capture gate
and prompt are tested in `Hestia-Oracle/tests/test_mood_capture.py`.


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Mascot reactions (2026-11-28)

After a mood is saved (face tap or «Details»), the page tells the WebUI `host.event("mood_logged", {score})`: a low mood gets a gentle offer to talk, a good one a cheer. Dossier `docs/work/2026-11-27-webui-rethink` piece 4.

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
The average mood is written with the decimal mark of the owner's language (`display.number`).

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: the evening question: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

### Words of a captured mood (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

`capture` answers `words`, the feelings in the owner's language, for the notice under the chat answer.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a quiet capture without a note keeps the note already written; «inf» is refused as any wrong number.

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers; mood and diary can be written without network and leave later (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`); what waits is drawn as done.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): an unknown error of the page says its cause (the sentence of `host.api`).

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): what the module answers in chat says the page of the site where it lives (`display` `open`), opened by the button under the answer.

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): the blocks of the page today and trend sit on the WebUI's shared grid (`<hx-board>`): the owner moves and resizes them with «Arrange the blocks».
