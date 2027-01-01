# Hestia-Kairos ⏳

**Role:** Deadlines («Deadlines») — bills, insurance, car tax, inspection, servicing, documents, subscriptions, taxes:
due day, amount, recurrence, lead time and a practical advice
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · `hestia_common.module_kit`
**Port:** 19028 · Dossier: `docs/work/2026-10-24-whole-cindy-brainstorm/` (W5, brainstorm B7)

---

## Responsibility

- Deadlines in Archive `deadlines-store` (kind `deadline`, status `open | proposed | done | dismissed`).
- Categories with a default lead time and advice (`GET /api/deadlines/categories`); the category is guessed from the
  title when not given. A better advice is written on request by the assistant (Oracle use case
  `kairos.advice`, chain `fast`; offline → the category advice stays).
- **Recurrence** (`monthly … biennial`): «Done» rolls the deadline to the next due day (end of month safe); one-off
  deadlines close.
- Every open deadline is mirrored in the calendar as an agenda event `kairos.<id>` (09:00 of the day), updated on
  change, marked done or cancelled with it.
- **Mail by push** (Iris subscription `kairos:mail`, subject words = Themis setting `kairos.mail.words`): a mail
  that talks about a deadline **and** names a clear future date becomes a `proposed` deadline and a Hermes card
  «New deadline?» with «Add» / «no». Nothing enters the calendar before the owner confirms. Each mail once.
- Agenda job `kairos.daily` (08:30): one notice at the lead time and one on the day, with «Done» and
  «In 3 days» (snooze: reminds again after the pause); a stage is notified once per due day.
- Recap piece «Deadlines» (next 7 days). Export/import section `deadlines`.

## API (`/api/deadlines`)

`GET/POST /api/deadlines` (`status`, `days`, `category`) · `GET /categories` · `GET/PUT/DELETE /{id}` ·
`POST /{id}/done|snooze|confirm|dismiss` · `POST /daily` (agenda) · `POST /mail` (Iris doorbell).

## Tools (Telegram area «Deadlines»)

`deadlines_list`, `deadlines_get`, `deadlines_add`, `deadlines_update`, `deadlines_done`, `deadlines_snooze`,
`deadlines_delete`, `deadlines_advice`.

## WebUI plugin

Pages **Scadenze** (place `agenda`: in the Agenda panel; `kairos-list`: proposals from mail to confirm or dismiss, next 30 days, later, done; «Done», «After», new deadline) and **Scadenza** (`deadline/:id`: edit, advice, delete); widget «Deadlines» (only the deadlines: title and link to the page are the frame's). Built from `ui/` in the image (`hestia_common.module_kit` `kit.webui`).

## Tests

`Hestia-Kairos/tests/test_kairos.py` and `tests/test_webui_plugin.py` (FakeArchive + fake agenda, no network).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: The Scadenze widget calls `markEmpty()` when there is no deadline, so the Home cell shrinks.


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions, the module manual and the advice prompt are English; the advice is written in the owner's language. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

Page review (2026-11-28, group 3): on the phone a deadline row wraps its buttons under the title instead of squeezing it; an unknown recurrence never prints «undefined»; the done badge is translated.

### Search everything (2026-11-28)

Provider «Deadlines» for the WebUI «Search everything» box: `GET /api/deadlines/search/items?q=` (open and done deadlines by title, notes, category; opens the deadline). Dossier `docs/work/2026-11-27-webui-rethink` piece 3.

### Mascot reactions (2026-11-28)

«Done» on a deadline tells the WebUI `host.event("deadline_done")`: the mascot cheers. Dossier `docs/work/2026-11-27-webui-rethink` piece 4.

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
Amounts are written with `display.money`, in the owner's format, in cards, notices and calendar entries.

### In the owner's calendar (2026-12-22, dossier `docs/work/2026-12-22-pages-redesign` §3.3)

The agenda event of a deadline declares `params.calendar` (layer `deadlines`, title, amount, its page); the daily job writes it again for every open deadline.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: the deadline notices: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). The inspection of the car is no longer called a «review». amounts are read as people type them («82,50», «1.250 €», «1,250.50») and anything else is refused with words; a monthly deadline of the 31st comes back to the 31st after February (``day``); a notice Hermes did not take is told again the next day; the tip and the recurrence are in the owner's language everywhere.

### Names (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

A deadline is found in the owner's words («il bollo dell'auto» → «Bollo auto»); two that match are listed back. «Done» and «later»
answer the title of what they changed.

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers without amounts; what can be marked without network leaves later (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`).

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): the month and each deadline are taken for use without network (`on_device(each=…)`).

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): what the module answers in chat says the page of the site where it lives (`display` `open`), opened by the button under the answer.

- **What is open, for the assistant** (2027-01-01): the pages tell the site the deadline open (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.

**2027-01-01** (dossier `docs/work/2027-01-01-mail-and-expenses`): each mail is told to Iris as read or not, with the reason; a deadline found in an email opens it from its page (`mail_ref`).
