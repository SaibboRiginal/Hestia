# Hestia-Demeter 🥗

**Role:** Nutrition («Nutrition») — diet, meals, supplements and intakes; a coach of the weekly plan
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · `hestia_common.module_kit`
**Port:** 19026 · Dossier: `docs/work/2026-10-24-whole-cindy-brainstorm/` (W5, brainstorm A5)

---

## Responsibility

- Archive `food-store`: `diet` (one row `current`: kcal and protein per day, target weight, intolerances, foods that are fine / with care / never, rules in plain words, notes), `meal`
  (date, slot colazione/pranzo/cena/spuntino, text, kcal, protein, `estimated`), `supplement` (see below), `intake` (one per supplement,
  day and moment), `intake_group` (the group was told with one tap).
- A meal logged without numbers is estimated in the background by the assistant (Oracle use case `demeter.estimate`,
  answer JSON `{kcal, protein}`, marked `estimated`); the owner's numbers always win (`PUT` clears `estimated`).
  Oracle offline → the meal stays without numbers and the day says how many are missing.
- **The table** (`app/core/table.py`): `plan` rows (one dish per day and part of the day: text, `out`, people, kcal, protein, `buy`), `idea`
  (up to three for one meal, kept until that meal), `proposal` (dishes for the empty meals of a week, waiting for a yes), `shop` (what the
  owner added, what was bought and until which day it covers). The shopping list is computed, never stored. Use case `demeter.menu`;
  without the model the pages still plan and count, they only have no ideas. `GET /today` asks Chronos whether there is a workout
  (unknown → every supplement shows).
- **Coach** (Hub tag `coach`, `/api/coach/*`): every group of supplements is one `slot` need per day in its part of the day;
  «only on training days» → `with: {tag: workout, relation: same_day}` so the plan puts it next to the workout.
  Taking one reports `done` to the planner; any change of diet or supplements reports `changed`.
- Hygieia keeps the products in the cabinet (stock, purchases); Demeter decides what is taken and when.
- Recap piece «Nutrition» (yesterday's meals and kcal, today's supplements). Export/import sections `diet`,
  `meals`, `supplements`.

## API (`/api/food`)

`GET /today?day=` · `GET/POST /meals` · `PUT/DELETE /meals/{id}` · `GET/PUT /diet` · `GET/POST /supplements` ·
`PUT/DELETE /supplements/{id}` · `POST/DELETE /supplements/{id}/take` · `GET /supplements/groups` · `POST/DELETE /supplements/groups/take` · `GET/POST/DELETE /supplements/{id}/photo` ·
`GET /week?start=` · `POST /week/ideas` `{start, wish}` · `POST /week/answer` `{start, yes}` · `PUT/DELETE /plan` · `POST /plan/eaten` ·
`POST /ideas` `{date, slot, wish, again}` · `GET/POST /shopping` · `PUT/DELETE /shopping/{id}` · `GET /history?days=` · coach contract `/api/coach/needs|fit|placed|review`.

## Tools (Telegram area «Nutrition»)

`food_today`, `food_meal`, `food_meals`, `food_meal_delete`, `food_diet`, `food_supplements`, `food_supplement`,
`food_taken`, `food_supplement_delete`, `food_week`, `food_plan`, `food_ideas`, `food_week_ideas`, `food_week_accept`, `food_shopping`,
`food_shopping_add`, `food_bought`. `food_diet` without arguments only shows the diet and answers
`unchanged: true` (the chat shows no «Done»).

## WebUI plugin

Pages `today`, `week`, `supplements`, `diet`, `history` (`ui/src/today.ts`, `week.ts`, `supplements.ts`, `more.ts`), windows `demeter-meal` and `demeter-dish`
(`windows.ts`), one side bar drawn by `foodSide` (`util.ts`); widget «Today's nutrition». Built from `ui/` in the image.

## Supplements (2027-01-01, dossier `docs/work/2027-01-01-day-food-training`)

`app/core/supplements.py`, the part of `Nutrition` about them.
- **Groups**: by moment (`morning`, `midday`, `afternoon`, `evening`, `any`) or with the owner's own name (`group`). One call takes the whole group, `skip` leaves
  some out, each one can be corrected later. The same groups are in the page of the day, on the path, on the home, in the notices and on Telegram.
- **Fields**: brand, dose, one or more moments, `as_needed`, weekdays, only on training days, with food, `size` / `unit` / `per_dose` / `left` (goes down with every
  intake; `days_left` is computed), `expires_at`, `price` and `prices` (history), `shop`, `url`, `links`, photo, `notes`.
- **States** `active` · `paused` · `spare` · `finished` · `removed`, with `periods` (from/to) kept for ever: what was taken stays in the history. `start_after` =
  it waits in the cabinet and starts by itself the day the other one is finished.
- The moment is advice: a supplement can be marked at any hour and on any day.

## Tests

`Hestia-Demeter/tests/test_demeter.py` and `tests/test_webui_plugin.py` (FakeArchive with a fake model answer).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions, the module manual and the meal estimate prompt are English. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): a menu idea whose number comes back as text (`"1"`) is read like the number.

### Names and new supplements (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

`food_supplement` creates the supplement when it does not exist yet, whichever field its name comes in; dishes, foods and
supplements are found in the owner's words. `food_ideas` and `food_week_ideas` are read-only: a question gets them.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): amounts are read as people write them, a goal can be cleared, the estimate reads the meal again after the model and is redone when the text changes, the review counts only the supplements due.

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers; a meal, water and the other marks of the day can be done without network and leave later (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`); what waits is drawn as done.

### The dishes he eats (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
`app/core/dishes.py`, page `eat` (`ui/src/eat.ts`). A dish told once stays that dish, also per restaurant (`dish` rows in the store): name, place, rough
kcal and protein, how often in each part of the day. One tap on it is a meal (`POST /eat`, id made on the device: twice = once). The numbers come from the first
estimate until he says others; never grams. A photo is only an extra (`demeter.dish_photo`), nothing is saved from it without a tap.
`GET /usual?slot=&place=` the choices, `PUT/DELETE /dishes/{id}`, `GET /tile` the calories of today, steps of the table on the path of the day
(a meal written down later than its hours has no hour). Tool `food_usual`.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute»; an idea that does not come says it, with a ready one to start from.

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): what the module answers in chat says the page of the site where it lives (`display` `open`), opened by the button under the answer.

**2027-01-01, the meals** (dossier `docs/work/2027-01-01-day-food-training` §3.6). A meal told in two words becomes a standard entry: short name, normal portion, rough kcal and protein, one of the
icons in `service.ICONS`; his own words stay in `said` and are an alias of the dish. Written numbers more than twice or less than half the usual ones are kept and
get a `hint` (`POST /api/food/meals/{mid}/normal` takes the usual ones). Grams are never asked. Breakfast is always in the day and in the week («The usual» = the one he has most often,
`dishes.habit`), the snack only when it is planned or eaten, between lunch and dinner. A snack written late in the evening stays a snack. «Set a goal» opens on the page of today.
The day knows from Hercules (`api/module/day`) whether he trained: the words of the page and the supplements «only when I train» follow it.

**2027-01-01, the groups as he chose them** (dossier `docs/work/2027-01-01-day-food-training` §3.1, picture A with the single ticks of C). One tap for the whole group, or a tap on the picture of each supplement: it is written at once. `done` = at least one of the group taken: he does not always take everything, so the rest is not asked again (path, notices, «still to take») and can still be ticked. A moment without supplements is not shown.
