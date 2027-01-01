# Hestia-Hera 👥

**Role:** Important people («People») — a card per person: relation, birthday and other dates, likes and dislikes,
gift ideas, notes, last contact and how often to hear from them
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · `hestia_common.module_kit`
**Port:** 19025 · Dossier: `docs/work/2026-10-24-whole-cindy-brainstorm/` (W5, brainstorm A4)

---

## Responsibility

- Cards in Archive `people-store` (kinds `person`, `interaction`). Search by id or by name (exact, then partial;
  more than one match → a clear «several people match: » error).
- Every date of a card becomes a yearly **special event** in the calendar: `POST /route/chronos/api/special` with the
  stable key `hera-<person id>-<date id>` (older dates keep the number they had) and `by: "hera"`, so the owner's edits in the calendar win. Lead time per date
  (default 7 days); the calendar sends the lead notice and the greeting.
- On the day the calendar pushes `special_moment` (capability `special_moment_endpoint` = `/api/people/moment`):
  Hera answers with a Hermes notice of the gift ideas still open («Idee per Anna»).
- `contact_every_days`: the agenda job `hera.daily` (18:00, user-editable in the agenda) sends one «Senti …?»
  notice per person due a call, with the action «Talked» (`POST /api/people/{id}/contact`); `replaces` keeps one.
- The assistant saves what it hears in conversations: `people_gift_idea`, `people_like` (dedup case-insensitive).
- Recap piece «People» (dates of the next days). Export/import sections `people`, `contacts`.
- Things to remember (`facts`), gifts with a state `idea → planned → given`: planned = a reminder in the calendar (`POST api/agenda/calendar/reminder`),
  removed when the gift is given, goes back to an idea or is deleted. `suggestion` = one gift thought of by Oracle (use case `hera.gift`) from
  tastes, facts and past gifts; kept as a proposal, the refused ones are not proposed again.
- Never talks to the owner directly (Hermes). Knows only what the owner tells: no messages are read.

## API (`/api/people`)

`GET/POST /api/people` · `GET /upcoming?days=` · `GET/PUT/DELETE /{id}` · `POST /{id}/contact {note?, date?}` ·
`POST /moment` (calendar push) · `POST /daily` (agenda job). Tools also as REST under `/api/people/tools/<name>`. For the WebUI page:
`POST /{id}/gift {idea}` · `POST /{id}/gift/{gift_id}/done` · `POST /{id}/like {text, dislike?}` · `PUT /{id}/gift/{gift_id} {state}` · `POST /{id}/fact {text}` ·
`DELETE /{id}/item/{fact|like|dislike|gift|date}?ref=` · `POST /{id}/suggest {again?}` · `POST /{id}/suggest/take`.

## Tools (Telegram area «People»)

`people_list`, `people_get`, `people_add`, `people_update` (`date_label` + `date_day` add a date), `people_delete`,
`people_gift_idea`, `people_like`, `people_contact`, `people_upcoming`, `people_remember`, `people_forget`, `people_gift_state`, `people_gift_suggest`. Dates: `GG/MM`, `GG/MM/AAAA`, `AAAA-MM-GG`;
a day that does not exist (31/02) is refused; 29/02 falls on 28/02 in common years.

## WebUI plugin

Pages **People** (`hera-people`: who matters at the left, the chosen person at the right), **Person** (`person/:id`, the same on a phone), **Special dates** (`dates`, by month) and **Gift ideas** (`gifts`: to get, ideas, given), with one side bar (`peopleSide`); widget «Upcoming dates» (only the dates: title and link to the page are the frame's). Built from `ui/` in the image (`hestia_common.module_kit` `kit.webui`).

## Tests

`Hestia-Hera/tests/test_hera.py` and `tests/test_webui_plugin.py` (FakeArchive, no network).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: The Persone widget calls `markEmpty()` when there is nothing coming up, so the Home cell shrinks.


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Search everything (2026-11-28)

Provider «People» for the WebUI «Search everything» box: `GET /api/people/search/items?q=` (name, relation, notes, tastes, gift ideas; opens the person). Dossier `docs/work/2026-11-27-webui-rethink` piece 3.

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
Near dates are said as «today», «tomorrow», «in N days» in the cards.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: «who you have not heard from»: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): deleting a person also removes from the calendar the reminders of the gifts planned for them.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

A person is found in the owner's words (`hestia_common.search.named`).

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): the date of a contact is checked and an older one never replaces a newer; with «hear from them every N days» and no contact yet the days count from when it was asked (``contact_since``); the same date label is changed, not added twice; a deleted person takes along their contacts.

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers; what is done in the house can be marked without network and leaves later (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`).

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): an unknown error of the page says its cause (the sentence of `host.api`).

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): what the module answers in chat says the page of the site where it lives (`display` `open`), opened by the button under the answer.

- **What is open, for the assistant** (2027-01-01): the pages tell the site the person open (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.
