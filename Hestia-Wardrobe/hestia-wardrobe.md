# Hestia-Wardrobe 👕

**Role:** Wardrobe — every garment, shoe and accessory, outfits, «What should I wear», laundry, packing lists, stats
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Pillow · Docker · WebUI plugin bundle (Lit, `ui/`)
**Port:** 19017 · Dossier: `docs/work/2026-10-17-wardrobe-module/`

---

## Responsibility

- Owns the wardrobe: pieces (kind garment | shoes | accessory, category/subcategory, colours, pattern, materials,
  size, measures in cm, fit, seasons, styles, occasions, warmth/formality 1–5, rain, care, purchase with the link of the shop,
  prices seen in the shop, the item it replaces, status, location, photos),
  outfits (pieces by slot base/top/mid/outer/bottom/onepiece/shoes/accessory, occasions, styles, seasons, rating,
  favourite, worn photos), «Worn» marks, collections (capsule, packing list, shopping list) and the user's own
  vocabularies (categories with default slot, styles, occasions, colours with hex, patterns, fits, places).
  Styles and occasions typed as labels («Office», «Formal», from chat or the UI) are stored as their vocabulary
  key (`office`, `formal`); unknown words stay free tags. Suggestions and packing map them the same way.
- Status is the daily tool: Nell'armadio · In lavanderia · Prestato · Messo via · Da riparare · Da donare · Donato ·
  Venduto · Rimandato indietro · Desiderato · Archiviato. Only «In the wardrobe» pieces are suggested.
- «Worn» is **occasional**, never assumed daily: usage numbers (most worn, cost per wear, forgotten) are hints.
  Optional goal `wardrobe.tracking.goal_times` per day/week/month; one mark per outfit per day.
- «What should I wear» is deterministic (no LLM): saved outfits + combinations generated from available pieces, filtered by
  season and weather (warmth band of the upper layers, rain), scored on occasion/formality, style, colour harmony
  (≤ 1 accent colour), pattern clash, recently worn (`suggest.exclude_recent_days`), rotation of forgotten pieces,
  favourites and rating. Every result carries its reasons. The assistant adds taste on top.
- Photos: orientation fixed, metadata (GPS) dropped by re-encoding, three sizes (original JPEG/WebP, medium 768,
  thumb 256 WebP). «Recognise with AI» sends the medium photo to Oracle `/api/llm/chat` (use case `wardrobe.photo`, declared in the Hub registration; its chain, which must see images, is chosen in the page Models)
  and only **proposes** fields; the user saves.
- Does not call models directly, has no database: rows in Archive `wardrobe-store`, bytes in Archive `blobs`.

## Storage

- Archive `/api/wardrobe-store/records`: one table `wardrobe_records (kind, id)` with `data` JSONB, `parent_id`,
  `ref_id`, `at`, `updated_at`, `deleted`, `seq` (same pattern as Hercules: last write wins, cursor). Kinds: piece,
  outfit, wear, taxonomy, collection, reminder, photo.
- Archive `/api/blobs`: photo bytes (`owner_module=wardrobe`, deduplicated by sha256). A `photo` row groups the blob ids
  `{original, medium, thumb}`; removing the photo deletes the blobs no other photo uses.
- In-memory mirror refreshed by cursor: reads and stats are instant; Archive away → reads keep working
  (`[🔄] event=wardrobe_mirror_refresh_failed`), writes answer 503.
- Archive data epoch: store answers carry `epoch`; when it changes (a backup rollback swapped the database) the mirror is dropped and reloaded from zero (`[🔄] event=wardrobe_mirror_reset reason=data_epoch`), so no stale row is written back.

## Assistant

- Tools (`wardrobe` domain via `module_tool_domains`, REST `/api/wardrobe/tools/<name>`): `wardrobe_summary`,
  `wardrobe_search`, `wardrobe_piece`, `wardrobe_add`, `wardrobe_update` (status: laundry, lent…),
  `wardrobe_outfits`, `wardrobe_create_outfit`, `wardrobe_suggest`, `wardrobe_log_worn`,
  `wardrobe_washed` (one, some or all clean again), `wardrobe_stats`, `wardrobe_packing`, `wardrobe_delete`. Pieces and outfits are found by name.
- **Weather**: `wardrobe_suggest` and `wardrobe_packing` take `place`; when temperature/rain are left empty they use
  the Hecate forecast (today, or the trip dates; max temperature, rainy days) through `hestia_common.weather_client`.
  The UI rain toggle is three-state (sì / no / «Use the forecast») and shows the forecast line used.
- `wardrobe_delete` without `confirmed` asks through Hermes with **Elimina / Archivia / Tieni**; in the chat Oracle asks on its
  own card (typed «yes» works) and sends `confirmed` after the yes (2026-12-24).
- Search filters take the owner's words for colour, style and occasion; names are found with an article or a plural
  (`hestia_common.search.named`). `wardrobe_packing` answers the outfit of each day and says how many days have none.
- `GET /api/module/context?budget=` → `{module, domain, updated_at, text}`: one caveman line (counts, style, laundry,
  forgotten, last outfit, goal). Hub capability `context_endpoint`, tag `context`. `&topic=<signal key>`
  (`forgotten`, `laundry_backlog`, `to_repair`) → the detail behind that signal (names, days); unknown topic → the
  normal line.
- `GET /api/module/recap?day=&next=`: piece «Wardrobe» of the daily recap (what was worn; laundry as note).
  Capability `recap_endpoint`.

## Reflection signals (`hestia_common.signals_client`, dossier `docs/work/2026-10-20-layered-reflection`)

Deterministic, no LLM; texts say «Wardrobe», never the module name. Stored in Archive `signals-store` through
`Signals("wardrobe", "wardrobe").sync()` (only changes written, signals gone are retracted).

| Key | Severity | When | Page |
|---|---|---|---|
| `forgotten` | info | active pieces not worn for 60+ days (`stats.forgotten`; only once something was ever marked) | statistiche |
| `laundry_backlog` | attenzione | ≥ 3 pieces in laundry unchanged for 7+ days | capi |
| `to_repair` | info | pieces with status or condition «To repair» | capi |

Weekly metric (12 ISO weeks, current included): `wardrobe.worn` «Items worn» = number of «Worn» marks per
week. Re-evaluated after every mark / piece change (`signals.changed()`, debounced), once after warm-up and by the
agenda job `wardrobe.signals` (daily 17:30, editable) → `POST /api/wardrobe/signals/run`.

## Notifications (both off by default, through Hermes, target `owner`)

- Agenda job `wardrobe.reminder` (daily 08:30, time editable in the agenda) → `POST /api/wardrobe/reminder/check`.
  Sends only when `wardrobe.reminder.enabled`, a goal exists, nothing marked today, the goal is behind (or daily) and
  under `wardrobe.reminder.max_per_week`. One live reminder (`replaces: wardrobe.reminder`), actions = favourite
  outfits (`resolves: true`) + **Salta**. Marking from anywhere closes it (`closes` + decision done).
  "Sent today" and "this week" use the local day of the stored UTC timestamps (2026-10-18 fix: near midnight the UTC date is another day).
- Agenda job `wardrobe.review` (first Sunday of the month 10:00) → `POST /api/wardrobe/review/run` when
  `wardrobe.review.enabled`: forgotten, to repair, long in laundry, outfits to review.

## Client UI (plugin contract)

Icons, never emoji (DESIGN-SYSTEM rule, `docs/work/2026-10-20-icons-in-clients`): `<hxk-icon name tone>`. Seasons leaf/sun/leaf/snowflake, favourites and rating star, rain umbrella, done check.

Bundle `ui/src/index.ts` → `/ui/webui/wardrobe.js` (built in the Dockerfile). Pages: start (the wardrobe's page: touch
an item → every outfit that uses it, whole pictures; season filters, occasion only orders, both in the address),
outfit, outfit/:id, pieces, pieces/:id, accessories, what-to-wear, stats, lists, lists/:id, vocabularies (all under `start`
in the side bar). Widgets: oggi (auto, one-tap
«Worn» chips), suggerito, lavanderia, dimenticati (auto), numeri (auto), ultimi. Quick action `worn`
(chips = favourite outfits + today's idea, undo). Multi-select on Guardaroba: In lavanderia / Nell'armadio /
Crea outfit / Da donare. A UI change needs `up-all.bat --build wardrobe`.

## Settings (Themis, `wardrobe.*`)

forgotten_days (180), photo.max_mb (10), suggest.count (3), suggest.exclude_recent_days (4),
tracking.goal_times (0 = no goal), tracking.goal_per (week), reminder.enabled (false), reminder.max_per_week (2),
review.enabled (false), notifiche.voce (true: notifications also as voice). Reminder and voice settings come from
`hestia_common.reminders`; currency and
week start (weekly goal) are the personal settings `themis.personal.*`.

## API (via Hub `/route/wardrobe/...`)

See `Hestia-Swagger/swagger.yml` tag *Wardrobe*. Groups: meta, vocabularies, pieces (+bulk, photos, cover),
files/{photo_id} (`{mime, data_b64}`), outfits (+photos, worn), wears, suggest (+save), stats, summary,
collections (+packing, check), describe-photo, from-link, pieces/{id}/read-link, links (+read), attachments, export/import (JSON), quick (Home chips), reminder/check,
reminder/skip, review/run, signals/run.

## Photo sent in chat («aggiungi al guardaroba»)

A photo (jpeg/png/webp) sent on Telegram or in the WebUI chat with «guardaroba», «Wardrobe» or «New garment» in the
caption reaches `POST /api/wardrobe/attachments {blob_id}` through Oracle's attachment hand-off (capability
`attachment_handlers`).
Without a word too, when Oracle sees one garment (`about`); the answer carries `undo` (hard delete of the piece).
The piece is recognised with `describe-photo` and saved right away with the photo as cover;
the reply names it and carries `[capo <id>]` so «no, è nera» edits it. Not recognised (AI away, unknown category) →
nothing is saved and the reply asks what it is. Dossier `docs/work/2026-10-30-open-items`.

## Export and import (`/api/transfer/*`, dossier `docs/work/2026-10-20-import-export`)

Sections over `wardrobe-store`: `pieces` (piece) · `outfit` · `worn` (wear) · `lists` (collection) · `vocabularies`
(taxonomy) · `photos` (photo rows + their Archive blobs, only with «Include photos» or chosen by hand). On import the
blobs are uploaded first (`POST /api/transfer/files`, owner `wardrobe`) and the photo rows get the new blob ids.
Reminder rows are never exported. Settings travel through Themis.

## Configuration (infrastructure only)

`SERVICE_NAME`, `SERVICE_BASE_URL`, `HUB_API_URL`, `TZ` (local day for marks and goal), `WARDROBE_UI_DIST`.

## Tests

`python -m pytest -q -m "unit or api or format" Hestia-Wardrobe/tests` (fake Hub with Archive store and blobs in memory).

## An item from the link of a shop (2027-01-01, dossier `docs/work/2027-01-01-wardrobe-items-and-links` §3.2)

- «Add» → «Paste the link of the shop» (any shop), `wardrobe_add` with `link` from the chat and Telegram, «Read the shop page» on an item.
- Atlas opens the page in the owner's browser (`/api/fetch/html` with `pictures`); `hestia_common/product_page.py` reads what the page
  declares (JSON-LD, meta, title); `app/core/shop.py` finds materials with their percentages, degrees and what the label forbids; Oracle
  (use case `wardrobe.link`) chooses category, colours and style among the owner's lists. What the page declares wins over the model.
  Oracle away → words of the page (`wardrobe.also.<category>` in `words.json`: «maglietta», «pullover»…).
- A maker that sells on its own site seldom writes the brand: it is taken from the title when it is also the name of the site.
- Nothing filled by the owner is overwritten. The form saves nothing by itself; the price of the shop goes in `prices`, never in what was paid.
- Page not read because the computer that opens pages is off: the link is kept and the agenda job `wardrobe.links` (daily 12:30) reads it.
  A page gone or a shop that refuses is told as such and not tried again every day. Items «Wished for» get their price once a week.

## Clean, worn, to wash (2027-01-01, same dossier §3.3)

- `app/core/wash.py`: an item is used once for every «Worn» mark after its last wash; at its limit it is «To wash». Limits: the item's own
  `wash_after`, else its category's (page «Categories, colours and more»), else `TIMES` (shirt 1, jeans 6…); 0 = never asked. Nothing is
  guessed from the calendar: an item never marked stays clean; marks older than 30 days without a wash on record do not count.
- «Washed» on the item, «All washed» on the filter «To wash», the home widget, and `wardrobe_washed` from the chat and Telegram; each can be
  undone. Leaving «In the laundry» for «In the wardrobe» is a wash too. What is to wash is still suggested, after the rest, with the reason.

## Items in the place of others, brand first (2027-01-01, same dossier §3.4 and §3.5)

- An outfit keeps `alternatives [{for, piece_id}]`: the page shows them under the item, a tap says which one is worn and «I'll wear this»
  marks that one. The item in the place of another counts that outfit as its own (`instead_of`).
- An item in no outfit whose same brand and model exists in another colour shows the outfits of that one (`twins`) with «Put it here too».
- Everywhere an item is named with its brand first, then the description, and is a real link: a tap opens it, a long press or the middle
  button opens it in another tab.
- «Vocabularies» is now «Categories, colours and more», opened from «All items» and out of the side bar; «Suitcases and lists» says what it is for.

## First page and categories (2027-01-01, same dossier §3.6 and §3.8)

- «Which item do you start from?»: a sliding row of categories with a picture, then the items; a tap on an item is only for its outfits, a
  small link opens its own page. Computer and tablet: two rows always in sight, its outfits and the other ones by season. Phone: the
  outfits come up in the shared window (`hxk-dialog`) over the whole screen.
- Clothes are grouped by subcategory, shoes and accessories by category. The owner creates and edits them in «Categories, colours and more»;
  `picture` of a category = the item whose photo stands for it, empty = the item whose name says the category best (`picture()` in `util.ts`).
  «All items» → «Select» → «Move to a category» moves many at once (`POST /pieces/bulk` with `category`).

## Telegram card (`display`)
Tools `wardrobe_summary` and `wardrobe_suggest` return a `display` card: the summary lines with laundry and forgotten pieces; outfit ideas (pieces and the first reason) with one «Metto …» button per idea (`wardrobe_log_worn` with the outfit or its pieces) and «More ideas». Built with `hestia_common.display`; Hestia-MCP keeps it only for Telegram (docs/work/2026-10-23-telegram-from-scratch §6).

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Counts through the SDK `plural()` («1 capo»).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions, the module manual and the photo prompt are English; the clothing name is asked in the owner's language. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge. Chat words for occasions/styles match English labels, the owner's language and Italian.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

Page review (2026-11-28, group 3): Vocabularies rows wrap on the phone, the name field keeps its room.

### Search everything (2026-11-28)

Provider «Clothes» for the WebUI «Search everything» box: `GET /api/wardrobe/search/clothes?q=` (the wardrobe's own item search, then outfits). Dossier `docs/work/2026-11-27-webui-rethink` piece 3.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: help on photo size, suggested outfits and goal period.

### Search in the owner's words (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
The search text of a garment and of an outfit holds the codes, the English labels and the labels in the owner's language
(category, colour, style, occasion, season, state).

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

Seasons are shown in the owner's language in statistics and suggestions, and the same colour said in two ways (`COLOR_ALIASES`) is counted once.

### Start from an item (2026-12-22, dossier `docs/work/2026-12-22-pages-redesign` §3.1)

- An outfit has `look` = {elegance, comfort, impact} 1–5 (`domain.LOOK`), next to `weather` {min_c, max_c, rain_ok}.
- `GET /outfits?piece=<id>` and the tool `wardrobe_outfits` (`piece`, by name) answer «what do I wear with this».
- `GET /outfits/{id}` adds `near`: the outfits with at least half of the same items that differ by one or two.
- The outfit's own photo is its cover everywhere; without one the pictures of its items are put together. Clothes are never drawn.
- Small sizes of a product photo on a plain light background are trimmed and squared (`photos.frame`); real photos and originals are untouched.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: «what are you wearing» and the monthly review: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

**2026-12-23**: the treatment of photos (`photos.py`) moved to `hestia_common.photos`, shared with self care.

**2026-12-23** (dossier `docs/work/2026-12-23-typed-numbers`): the price of a garment is read as a person writes it («82,5», «1.250», «1.250,50 €») with `hestia_common.typed_numbers`.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). A photo from the chat that no longer exists is a 404. words of the owner («camicia», «azzurro») are read as the keys of the lists in every filter and field; the same garment marked twice in a day is one mark; an outfit with a deleted garment can still be changed; a broken row of an imported file is skipped, not kept. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403.

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers without prices, cost per wear and budget; what was worn can be marked without network and leaves later (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`); what waits is drawn as done.

### Get dressed (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
Page `today` (`ui/src/dress.ts`, `GET /dress`): the three ideas of today as big pictures, one tap on «I wear this»; then what is worn, «I changed», «I am not wearing it».
`app/core/day.py`: the ideas are kept until the hour, the clothes or the marks change; `GET /tile` (the picture of the idea, or of what is worn) and the step
«Get dressed» of the path, after the face.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute». Every piece and outfit, with its photos, is taken for use without network (`on_device(each=…)`): an outfit never opened opens too. What could not be read is told as missing, never as an empty wardrobe.

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): what the module answers in chat says the page of the site where it lives (`display` `open`), opened by the button under the answer.

- **What is open, for the assistant** (2027-01-01): the pages tell the site the item, the outfit or the list open (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): the blocks of the page statistics sit on the WebUI's shared grid (`<hx-board>`): the owner moves and resizes them with «Arrange the blocks».
