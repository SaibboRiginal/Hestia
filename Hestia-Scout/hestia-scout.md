# Hestia-Scout 🏠

**Role:** Domain Module — House Hunting
**Node:** Main PC (High-Power)
**Stack:** Python · FastAPI · Docker

---

## Responsibility

Finds, extracts, and evaluates real estate listings from email alerts. Owns the `real_estate` domain in Archive. Scout is the first domain module and serves as the reference implementation for future modules.

Scout is also an event producer for proactive workflows: when entities are created/updated, Scout emits generic domain events for Hermes.

---

## Pipeline

```
[Hecate watcher → Iris dispatch]  ← push: Iris stores listing mails in Archive, rings /api/scout/mail
        │  raw emails (Archive, real_estate, unevaluated)
        ▼
[Scout: pre_parser.py]          ← URL extraction, zero LLM calls
        │  url→record_id map
        ▼
[Archive: get_all_entity_ids]   ← known URL deduplication
        │
        ├─ known entities ──► [StatusUpdater]  ← keyword status scan only
        │
        └─ new entities  ──► [select_representative_records]
                                     │  minimal email set covering all new URLs
                                     ▼
                             [Extractor: LLM batches]
                                     │  structured listing + listing_status
                                     ▼
                             [Archive: real_estate domain]
                                     │
                                     ▼
                             [Hermes: entity.upserted event]
```

1. **Startup:** Scout subscribes to Iris (`MailClient("scout")`, key `listings`, rules from `scout.mail.*`) and runs one cycle on the mails that arrived while it was down.
2. **Push:** Hecate's watcher sees new mail, Iris stores the matching ones in Archive (`real_estate`, `reference_id = mail:real_estate:<gmail id>`) and calls `POST /api/scout/mail` → the cycle runs on the unevaluated records. Scout never polls mail.
3. **Pre-parse (no LLM):** `pre_parser.py` strips HTML, extracts `[PROPERTY_LINK: url]` markers from every record. Builds a `url → record_id` map and a `record_id → clean_text` map.
4. **Deduplication:** `archive_client.get_all_entity_ids()` fetches all known property URLs from Archive. New vs. existing URLs are classified without any LLM call.
5. **Status update path (existing):** For known entities whose URL appeared in the new emails, `StatusUpdater` runs a regex keyword scan on the email text to detect `listing_status` changes (`available → in_negotiation → sold` etc.). If the status changed, only the `listing_status` field is patched in Archive — no full LLM extraction.
6. **Representative record selection (new):** `select_representative_records()` picks the richest (longest-text) email per new URL, producing a minimal set that covers all new URLs.
7. **LLM extraction (new entities only):** The minimal representative set is passed to the LLM extractor in batches. The LLM extracts structured property data including `listing_status`.
8. **Storage:** Structured listings are saved to Archive under the `real_estate` domain.
9. **Event emission:** Scout publishes `entity.upserted` event to Hermes (via Hub routing).
10. **Mark parsed:** All processed mail records are marked parsed regardless of which path handled them.
11. **Availability:** Oracle queries module tools / Archive for `real_estate` data.
12. **Shutdown:** nothing to stop (no polling; mails arriving meanwhile wait in Archive).

---

## LLM Extractor (via Oracle)

Extraction calls Oracle `POST /api/llm/generate` through Hub (`evaluators/oracle_evaluator.py`) with
`{"prompt", "use_case": "scout.listings"}`: Oracle owns provider keys **and the model choice**. Scout declares the use
case in its Hub registration (`capabilities.llm_usecases`, `hestia_common.oracle_usecases`, suggested chain `fast`);
Marko picks its chain in the page Models. A model out of quota (429) is skipped and the next step of the
chain answers (the old `SCOUT_LLM_MODELS` hop). People read the use as «House hunt · …». No Scout env var for the model.

Per-call timeout = central setting `scout.llm.timeout` (default 120 s, live).

Provider keys live only in Oracle (`ORACLE_KEY_<NAME>`). (Previously Scout embedded its own Gemini client and key; the unused
`OllamaEvaluator` was removed.)

## Data Model: `real_estate` Listing

```json
{
  "id": "uuid",
  "source": "gmail",
  "raw_email_id": "string",
  "fetched_at": "datetime",
  "processed_at": "datetime",
  "price": "number | null",
  "location": "string | null",
  "size_sqm": "number | null",
  "rooms": "number | null",
  "features": ["string"],
  "url": "string | null",
  "summary": "string",
  "score": "number | null",
  "raw_text": "string",
  "listing_status": "available | in_negotiation | investment_occupied | sold | unknown"
}
```

### Listing Status (`listing_status`)

`ListingStatus` is a standardized enum (`domain/listing_status.py`).

| Value | Meaning |
|---|---|
| `available` | Actively on market |
| `in_negotiation` | Offer made / under contract |
| `investment_occupied` | Sold as investment, tenant still occupying |
| `sold` | Transaction closed |
| `unknown` | Not yet determined |

- **New entities:** the LLM extractor outputs `listing_status` as part of its JSON; `coerce_listing_status()` maps LLM strings safely to the enum.
- **Existing entities:** `StatusUpdater` runs a priority-ordered regex keyword scan on the raw email text. If a higher-priority status is detected and differs from the stored value, only `listing_status` is patched — no full LLM call.

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Service health |
| `GET` | `/api/module-tools/domains` | Lists domains exposed by this module |
| `POST` | `/api/module-tools/query` | Generic module-tool query contract (domain + query + constraints) |
| `GET` | `/api/tools` | Optional module-local tool listing |
| `POST` | `/api/tools/real_estate/search` | Optional direct domain endpoint (internal/debug use) |
| `POST` | `/api/module/maintenance/reconcile` | Run standardized module maintenance reconcile |
| `POST` | `/api/maintenance/reconcile` | Compatibility alias for module maintenance reconcile |
| `GET` | `/api/module/recap` | Daily recap piece «Houses»: new listings of the day as `handled` (found by the assistant) (`?day=&next=`, capability `recap_endpoint`) |
| `POST` | `/api/scout/cycle` | Run the email → listings cycle `{trigger, wait}` (default async; one cycle at a time, `busy` otherwise) |
| `GET` | `/api/scout/cycle` | Cycle state: running, last start/finish/trigger/error, `mail: push`, subscription `scout:listings` |
| `POST` | `/api/scout/mail` | Iris doorbell `{owner, key, domain, count, reference_ids, source}` → runs the cycle (async) on the pending records |
| `POST` | `/api/scout/check` | «Check emails»: Iris backfill of the last day + cycle (MCP tool `scout_fetch`) |
| `GET` | `/api/ui/manifest` | WebUI plugin manifest (`hestia_common.plugin_client`) |
| `GET` | `/ui/webui/scout.js` | Plugin bundle (built in the image from `ui/`) |
| `GET` | `/api/ui/listings` | Listings for the plugin: `q, city, status, flag (''=to evaluate, favorite, visit, outside, discarded, all), price_min/max, rooms_min, surface_min, days, sort (best, new, price_asc, price_desc, ppm2, surface), offset, limit` → `{total, items, cities, statuses}` |
| `GET` | `/api/ui/listings/{key}` | One listing with photos, features, summary (`key` = 12 hex of sha1(entity_id)) |
| `PATCH` | `/api/ui/listings/{key}` | `{flag?: favorite\|discarded\|'', status?: ListingStatus}` |
| `GET` | `/api/ui/overview` | Numbers of the side bar, what the owner looks for, their places |
| `PUT` | `/api/ui/wish` | What the owner looks for: `{towns, price_max, rooms_min, surface_min, must}` → settings `scout.wish.*` |
| `POST/DELETE` | `/api/ui/listings/{key}/visit` | `{at}`: the visit on the house and in the calendar (agenda event `scout.visit.<key>`); DELETE removes both. Once past, the page says «The visit was on…» and offers a new one |
| `POST/DELETE` | `/api/ui/pins`, `/api/ui/pins/{id}` | The owner's pins (their saved places): name, emoji, address or a point touched on the map |
| `POST` | `/api/scout/pins`, `/api/scout/pins/remove` | The same for the assistant: MCP tools `scout_pin_set`, `scout_pin_remove` |
| `PUT` | `/api/ui/roads` | `{on}`: real distances (setting `scout.roads.enabled`) |
| `GET` | `/api/ui/listings/{key}/roads` | The real way to the pins and to the nearest important services: `state` ok, off, no_position, error |
| `PUT` | `/api/ui/tastes` | What counts for the owner: `{about, side}` with side plus, minus, neutral, or empty to forget. The assistant: `POST /api/scout/tastes`, MCP tool `scout_taste` |
| `GET` | `/api/ui/listings/{key}/opinion` | The assistant's opinion: `state` ok, thinking (ask again), error |
| `POST` | `/api/scout/unread-pages` | Agenda, every half hour: pages left behind are read when Atlas answers again |
| `POST` | `/api/scout/opened-page` | A listing the owner opened in their own browser (`{url, html}`, from Atlas): read as it is, no page is opened. A known house is completed, another one joins the list without a notice, a rental is left out (the contract decides; without one, the price and the title) and the answer says so |
| `POST` | `/api/scout/mark` | MCP tool `scout_mark`: `{house, mark?, visit_at?, note?}`; `note` = what the owner says of that house (`owner_note`) |
| `POST` | `/api/scout/house` | MCP tool `scout_house`: `{house}` → every fact, the text, the owner's note, the kept opinion |
| `POST/DELETE` | `/api/ui/listings/{key}/favorite` | Quick action "Preferita" and its undo |
| `GET` | `/api/ui/stats?city=` | KPI, new per week (8), by status, price by city, cities |
| `GET` | `/api/ui/quick/new` | Home chips: newest listings not yet marked |
| `POST/GET` | `/api/ui/cycle` | POST = same as `/api/scout/check` (backfill + cycle); GET = cycle state, for the plugin |

### WebUI plugin (2026-10-17, dossier `docs/work/2026-10-17-client-plugins/`)

Icons, never emoji (DESIGN-SYSTEM rule, `docs/work/2026-10-20-icons-in-clients`): `<hxk-icon name tone>`. Favourite badge text «favourite»; address map-pin.

`app/ui_api.py` declares the plugin and serves its data; `ui/src/` is the Lit bundle (built with the shared SDK in
the Node stage of the Dockerfile; `ui/dist/` is git-ignored). The image keeps the bundle in `/ui/dist`
(`SCOUT_UI_DIST`), outside `/code`, because compose mounts `Hestia-Scout/app` over `/code`.
- Pages: **Ricerca casa** (`/p/scout/houses`: KPI, search, città, ordinamento, Da valutare/Preferite/Scartate/Tutte, prezzo
  max, locali, stato; cards with ☆ Preferita and Scarta + Annulla), **Annuncio** (`case/:key`: photos, facts,
  features, description, map link, "Apri annuncio", "Chiedi a Hestia", status correction), **Statistiche case**.
- Widgets: *Case in numeri* and *Nuove case* (param città, giorni) on the automatic Home; *Case preferite*,
  *Prezzi per città*. Quick actions: "Controlla email annunci", and the newest unmarked listings as chips (tap =
  Preferita, Annulla in the toast).
- Writes only `user_flag` (`favorite`/`discarded`, cleared as `none` because Archive keeps old values on empty)
  and `listing_status` in the Archive payload. Reads `GET /api/entities/records?include_embedding=false`, cached 30 s.
- `entity.upserted` events carry `_link: {module: scout, page: case/<key>, list: case}`; the WebUI notification gets
  an "Apri" button (several listings in one batch → the list page).

### Mail by push (Iris subscription, 2026-10-19)

Scout has **no mail polling job**. At boot it subscribes to Iris (`hestia_common.mail_client`, subscription
`scout:listings`, path `/api/scout/mail`, domain `real_estate`; senders from `scout.mail.senders`, or the Gmail queries
of `scout.mail.filter_queries` when set), re-asserted hourly and refreshed at once when those settings change. A new
or changed rule gets a 7-day backfill from Iris. One cycle runs at boot for mails that waited in Archive.
The old 30-minute agenda job `scout.email_cycle` is retired on existing installs (`AgendaClient.retire`), and the
setting `scout.cycle.interval`, the agenda template `extra_check` and the fallback loop are gone.
«Check now» (plugin quick action, `scout_fetch`) = Iris backfill (last day) + cycle. Reconcile/enrichment keep
their own cadence (`scout.reconcile.every_cycles` counts cycles, now one per push).

### Worker batching policy
- `scout.batch.min_size=1` (no hard wait for 5 items)
- debounce window (`scout.batch.debounce`, 45 s) before processing to accumulate near-simultaneous mails
- `scout.batch.max_size=5` per model call
- cooldown between batches (`scout.batch.cooldown`, 15 s) for quota safety

## Internal Architecture (SoC)

- `main.py`: thin composition and API wiring.
- `worker/runner.py`: ingest/evaluation cycle orchestration (7-phase pipeline).
- `worker/pre_parser.py`: zero-LLM URL extraction from email HTML; produces `url→record_id` and `record_id→clean_text` maps.
- `worker/status_updater.py`: keyword-based `listing_status` scan for existing entities; patches Archive without LLM.
- `worker/extractor.py`: email sanitization, LLM extraction, payload enrichment (geocoding, Atlas page scrape).
- `domain/listing_status.py`: `ListingStatus` enum, `detect_listing_status()` regex scanner, `coerce_listing_status()` safe mapper.
- `domain/house_entity.py`: `HouseEntity` and `HousePayload` Pydantic models.
- `core/archive_client.py`: Archive API client including `get_entity_map()` (`entity_id → record`, one call) and `get_all_entity_ids()`.
- `tools/retrieval.py`: module query translation + scoring/filtering.
- `tools/geocoding.py`: geocoding + distance calculations.
- `tools/schemas.py`: Pydantic request contracts.

---

## Enrichment Pipeline

After AI extraction, each entity goes through a multi-stage enrichment:

1. **Geolocation**: expanded candidate queries with ", Italia" fallback, city-only last resort.
2. **Page retrieval**: shared `Hestia-Atlas` via Hub route (`/api/route/atlas/api/fetch/html`) as the standard fetch path.
3. **Data Extraction** from page (in priority order):
   - JSON-LD structured data
   - Embedded JSON in script tags
   - OpenGraph / meta description tags
   - Visible page content (CSS selectors for description containers)
   - Address from page headings/selectors
4. **Summary Quality**: truncated summaries (ending in "...") are penalized heavily; page extraction is re-attempted if summary is truncated or too short.
5. **Normalization**: short truncated-only summaries are stripped entirely.

---

## Logging Contract

All extraction and enrichment steps log with tagged prefixes:
- `[AI-RAW]`: raw data from LLM extraction (summary length, truncation flag)
- `[ENRICH]`: pre/post enrichment state (fetch method, summary length, address, truncation)
- `[EXTRACT]`: per-stage extraction progress (JSON-LD count, summary length at each step)
- `[ENTITY]`: final entity state before upsert (address, geo, summary quality)

Truncation warnings are always logged when a summary still ends with "..." after enrichment.

## Geolocation Strategy

- Scout enriches extracted entities with coordinates (`payload.location.lat/lon`) using geocoding of address text.
- Nearby search is distance-based using stored coordinates and a configurable radius (no hardcoded city-neighbor map).

---

## Central settings (Themis)

Declared in `app/core/scout_settings.py` (owner `scout`), all `apply=live` (read at the point of use);
`GET /api/settings/effective` and `POST /api/settings/reload` are mounted for Themis.

| Key | Type | Default | Effect |
|---|---|---|---|
| `scout.mail.senders` | list | `nonrispondere@idealista.it`, `noreply@notifiche.immobiliare.it` | Portal senders (addresses or domains) → `senders` of the Iris subscription |
| `scout.mail.filter_queries` | list | `[]` | Explicit Gmail queries (advanced, `queries` of the subscription); non-empty → senders ignored |
| `scout.wish.towns` · `.price_max` · `.rooms_min` · `.surface_min` · `.must` | list · int · int · int · list | nothing | What the owner looks for (`domain/wish.py`); `must`: balcony, lift, parking, upstairs |
| `scout.batch.min_size` | int | `1` | Min new emails before extraction |
| `scout.batch.max_size` | int | `5` | Emails per model call |
| `scout.batch.debounce` | int (s) | `45` | Wait to gather near-simultaneous mails (0 = none) |
| `scout.batch.cooldown` | int (s) | `15` | Pause between model batches (quota) |
| `scout.llm.timeout` | int (s) | `120` | Per-call timeout of the Oracle extraction call |
| `scout.retry.first` | int (min) | `30` | Emails the model did not answer for are read again after this long (doubling) |
| `scout.retry.max` | int (min) | `360` | Longest wait between two new tries |
| `scout.reconcile.every_cycles` | int | `1` | Reconcile stored entities every N cycles (0 = never) |
| `scout.discarded.keep_days` | int | `30` | After this many days a discarded house becomes `inactive`: off the page, and not new again with the next emails. 0 = never |
| `scout.enrichment.enabled` | bool | `true` | Listing-page enrichment + retry of pending enrichments |
| `scout.notifications.voice` | bool | `false` | New-listing notifications also as voice (event `_voice`, Hermes adds the audio from Echo) |
| `scout.log.level` | enum | boot `LOG_LEVEL` | Log verbosity (live) |

## Export and import (`/api/transfer/*`, dossier `docs/work/2026-10-20-import-export`)

One section `listings`: the active listings of Scout's domain in Archive (payload with the user's marks
`user_flag`, `listing_status`). Import upserts through Archive's entity merge; «Replace» never deletes (the
mail cycle brings listings back anyway). Settings travel through Themis.

## Configuration (env: infrastructure only)

| Variable | Description |
|---|---|
| `HUB_API_URL` / `ARCHIVE_API_URL` | Hub / Archive base URLs |
| `SCOUT_SERVICE_BASE_URL` / `SCOUT_TOOLS_PORT` / `SCOUT_SERVICE_VERSION` | Hub registration + listening port |
| `STARTUP_WAIT_TIMEOUT_SECONDS` | Startup wait for Hub/dependencies (0 = forever) |
| `LOG_LEVEL` | Boot log level only (live value = `scout.log.level`) |
| `SCOUT_DEBUG_*` | Only for the `scout_debug.py` developer CLI (output paths/print toggles), not the service |

---

## Constraints

- Scout never accesses the database directly — all reads/writes go through Archive.
- Scout calls Oracle only for the extraction (`/api/llm/generate`, use case `scout.listings`); it never holds a model key or choice.
- Scout never processes data that isn't in the `real_estate` domain.
- LLM evaluator is internal to Scout and not shared with other services.
- Scout emits generic events only (`event_type`, `domain`, `entity_id`, `payload`) without notification channel logic.


## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## Telegram card (`display`)
`scout_stats` counts up to 100 listings (request limit 50 × 5; it used to ask 100 and fail on the limit ≤ 50); the
search tools called with no arguments get the body `{}` and list the latest houses (2026-10-30).
`POST /api/tools/real_estate/search` (tool `scout_search`, named `scout.search` until 2026-11-27; `scout_listings` was its double and was removed on 2026-11-14) and `scout_stats` return a `display` card: one line per house (title linked to the listing, price, surface, rooms, address) and counts by listing status, with Cerca / Controlla email. Built with `hestia_common.display`; Hestia-MCP keeps it only for Telegram (docs/work/2026-10-23-telegram-from-scratch §6).

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Houses».


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions, the module manual and the extraction prompt are English. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-14 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the module follows the personal setting «Language» (`settings.follow_personal()`), so the fixed texts it shows go out in the owner's language through `hestia_common.i18n.t`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.
**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; English texts in `Hestia-Shared/hestia_common/locales/en/messages.json`.

**2026-11-16** (dossier `docs/work/2026-11-16-name-everywhere`): the fixed texts of this module that speak of the assistant
as a person (pages, help, agenda titles, notes) write `{assistant}` and say the name the owner chose; texts about the
app keep «Hestia».

## House-hunt review (2026-11-27, dossier `docs/work/2026-11-27-scout-house-hunt-review`)
- **Links**: `worker/extractor.listing_link()` keeps every portal link that is a listing (Idealista `immobile…`,
  Immobiliare `/annunci/`), also behind a tracking redirect (`?url=…`). Before, only Idealista links survived the
  cleaning, so the Immobiliare alerts gave no house.
- **No mail lost**: when the model does not answer (out of quota, offline, timeout) the emails of that batch and
  the following ones stay unread in Archive and come back at the next cycle; an answer that is not valid JSON is
  retried 3 times (`MAX_UNREADABLE_ATTEMPTS`), then the email is marked read. No more `debug_broken_batch_*.txt`
  in the working folder (the answer start goes to the log).
- **Status of known houses**: scanned only on the part of the email about that house (`pre_parser.listing_segments`),
  not on the whole alert; the known records come from one Archive call (`get_entity_map`, the old
  `GET /api/entities/{id}` does not exist). Status words are narrow (`scout.status.*`, `scout.page.sold`): bare
  «venduto», «trattativa», «trattativa riservata» (= price on request), «affittato», «investimento immobiliare»
  are gone; the page check reads the visible text, not scripts and menus; a bot-check page is retried later.
- **Reconcile**: deletes only rows without `url` (coordinates were required: every house the map service could not
  place was deleted); each page recheck is stamped (`_last_url_check_ts`) so a page is opened at most once a day,
  and 3 failed fetches in a row stop the round; `pending_steps` is kept in `HousePayload`, so a page not read the
  first time is retried.
- **Prices**: «€ 250.000» → 250000 (`_to_int_or_none` read 250).
- **Search** (`scout_search` / `POST /api/tools/real_estate/search`): flat parameters `query, city, nearby,
  radius_km, price_min, price_max, rooms_min, surface_min, limit`; the old `filters`/`filters_gt`/`filters_lt` dicts
  are mapped on them (they were ignored: nothing was filtered). Bounds inclusive; a city keeps the houses that name
  it (or, with `nearby`, the ones within `radius_km`); discarded houses never come back. The MCP handler returns the
  same `{text, count, total, display}` as the REST path: up to 50 houses (no filter = the whole list), `total` = how many
  match, and each line says what the listing has (balcony, lift, parking, not on the ground floor, energy class, monthly fees).
- **Alerts**: the `entity.upserted` payload also carries `city`, `rooms`, `surface_m2`, `bedrooms`, `bathrooms` at top
  level, so Hermes subscription filters like `city`, `min_rooms`, `max_price`, `min_surface_m2` match.
- **Texts**: `scout_stats` counts every active listing (not the 100 newest) and names the states with the plugin's
  labels in the owner's language; status labels of the plugin API go through `tr`; «1 room» translated; tool
  summaries in `locales/*/tools.json` without module names.
- **New try of waiting emails** (v1.1, Marko's go 2026-11-27): when a cycle leaves emails waiting, Scout plans a
  one-off agenda task `scout.retry_waiting` (`POST /api/scout/cycle {trigger: retry}`) after `scout.retry.first`
  minutes, doubling up to `scout.retry.max`; a cycle with nothing waiting closes it. `POST /api/scout/cycle` with
  `wait: true` returns `waiting` too.
- **Tool name**: `scout.search` → `scout_search` (rule `<domain>_<verb>`, like `scout_fetch`/`scout_stats`); the
  stored routines that pre-check with the old name are renamed by Chronos at boot (`routines.rename_stored_tools`).

### Page pattern (2026-11-28)

The page is «House hunting» with the shared header; Statistics is a tab of the shell, so the in-page Statistics/back buttons are gone. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: mail senders and extraction help without module names.

**2026-12-14 settings cleanup step 2 (`docs/work/2026-12-14-settings-cleanup`)**: the developer knobs of this module (internal limits, caches, timeouts, log level) are `technical`: off the Settings page, in Settings › Technical settings.

## Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
- **One identity per house** (`domain/listing_url.py`): `http`/`https`, `www`, a language prefix, a page behind the
  listing and tracking parameters all give the same address; each spelling used to be another house.
- **Town** (`domain/places.py`, words `address.*`): `city_of` reads the town whatever the order of the address;
  `in_place` keeps «Via Roma, Milano» out of a search for Roma. When the map does not answer, `nearby` falls back to the
  houses named in that town, never to those of everywhere.
- **No house forgotten**: a link of the alert the model leaves out, or invents, is stored from the words of the email
  (`payload_from_text`) and completed by its page.
- **Prices**: each amount of an alert goes to its own house (`pre_parser.listing_amounts`: price above or below the link);
  the page price is read every time. A price between half and double the known one is a change: it is stored with the
  price per m² and a drop is told through Hermes («Price drop»), never for a discarded or sold house.
- **Known houses**: a new reading never erases what is known (`only_known`), and the maintenance writes only the keys it
  changed (`_save`), so a mark or a state given meanwhile stays. A favourite that is sold stays among the favourites and
  leaves counts and averages.
- `scout_stats` counts like the page: a sold favourite is among the states, not in the total.
- **An alert that arrives during a check** makes the cycle run once more at the end (`main._again`); it used to wait for the
  next alert.

## Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

The counters of the houses page agree in number («1 house followed»).
A listing without an address stays without a position until the address is known: the missing value used to be looked up as the word «None», a town
near Turin, so the house fell out of the searches by distance and never came back. Positions already stored that way are put right by the next
check of the houses (`has_position`).

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.4)**: the new listings in the recap piece carry `at`, `why`, `page` for the assistant's diary.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: the new houses (new setting `scout.notifications.enabled`: off = no notice, the houses are still collected): a sentence of «Notices and planned things» (`tells=` on the agenda rule).

## What the owner looks for (2026-12-22)

`domain/wish.py` compares every listing with `scout.wish.*`, without a model: a check is `yes`, `no` or `ask` (the listing does not say).
Town, price, rooms and surface decide `fits` (else the house is «left out», flag `outside`); the things in `must` only order. `ui_api.compare`
adds the average €/m² of the similar homes of the town (three or more, `domain/kinds.py: alike`)
and the one line of the card. Price changes are kept in `payload.price_history` (`worker.runner.with_history`). Events to Hermes carry
`wanted`; `core/alert.py` keeps the alert `scout-wish` (filter `wanted = true`) in step when the settings change, never at start.
Plugin: `listings.ts` (grid/map), `map.ts` (own small map, OpenStreetMap tiles), `listing.ts` (one house), `wish.ts` (sentence, window, side bar).

**2026-12-23** (`hestia_common.errors.why`, dossier `docs/work/2026-12-23-github-notices`): a cycle that fails keeps in its state the message of an error raised on purpose, or only its kind; the whole text is in the log.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). `ArchiveDown` = Archive did not answer (HTTP 502 on the page and in the search; the cycle keeps the emails waiting and plans a retry). `_process_llm_batch` also answers `not_stored`. `worker/sites/base.py` has the only readers of amounts and numbers of the pages (`money_in`, `number_in`). Prices are written by `domain.wish.money` in the owner's language. Search leaves out sold houses. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. the standalone compose of the module builds again (from the repository: the shared code lives outside its folder).

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

`scout_fetch` is read-only for the chat (it checks the alerts now, it changes nothing of the owner's).

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers, prices of the houses included (not the owner's money) (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`).

### On the home and on the path of the day (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
`GET /api/ui/tile` (new houses not marked yet) and one step «Look at the new houses» when there are some.

**2026-12-31 (all the data of a listing, dossier `docs/work/2026-12-31-all-listing-data`)**:

- `worker/sites/immobiliare.py` reads the page's own data (`__NEXT_DATA__`), which wins over the drawn page; new builds
  give their homes as `surfaces`. `worker/sites/idealista.py` reads the energy class from its icon (`ENERGY_ICONS`) and
  photos and plans from the gallery script.
- `worker/mail_links.py`: the photo of each house in an alert email, and the listing behind `clicks.immobiliare.it`.
  Only a link around a house photo is asked (another one switches the alert off) and the redirect is not followed. If
  the site does not answer, the email waits (`event=scout_mail_links_unreadable`).
- The position given by the site is never replaced by one searched by address.
- A captcha of a site is not bypassed: the house keeps the data of the email and its page says so (`page_read`).
- A discarded house keeps `flagged_at`; the reconcile makes it `inactive` after `scout.discarded.keep_days`.

**2026-12-31 (same dossier, v1.1)**: `scout_search` answers with `total` beside `count` and says when it shows only some of the houses; each line has the energy class and the monthly fees; its description tells the model how to list them all. Since 2027-01-01 a line also says «among the favourites» and «visit on dd/mm HH:MM».

**2026-12-31 (same dossier, v2.0)**: at the start Scout asks Archive to reopen the emails an older reader went through (`MAIL_READER`, raise it when a change finds more in an email). From those only photos and missing houses are taken, without notices, unless a new email holds the house too. The stop after three failed pages counts for each site (`event=atlas_circuit_breaker site=…`).

## The page of one house (2026-12-31, dossier `docs/work/2026-12-31-all-listing-data` §8)

- Facts first, each once and with its name (`domain/kinds.py: not_shown_yet`): no «Other» row. Photos open large. The text of the
  listing is short, the whole of it on request.
- `domain/kinds.py` tells a flat from a house. Prices are compared only between homes of the same kind, state and size, never
  with an auction. 35% under the others is a question, not a bargain. A house on its own is not asked about lift or fees.
- The ways (`roads`) are real ways by car and on foot from Hecate, never a straight line; a listing that gives only its town
  has none. Off until the owner switches them on, because positions leave the home. The pins are rounded to about 100 metres.
- Every site gives the same facts (`domain/house_facts.py`): its data, then its lines, then its text. The text is read once by
  a model (`worker/text_facts.py`, use case `scout.listing_text`, ten houses a round, newest first); a value whose words are not
  in the text is thrown away. `read` = field and words, `missing` = what nobody says.
- Tastes (`scout.tastes.plus`, `.minus`, `.neutral`) move the reasons of the kept opinion when it is shown (`opinion.settled`) and are
  given to the model for the next one. They change the opinion of every house, so each is written again when opened.
- The opinion (`domain/opinion.py`, use case `scout.opinion`, list «Strong») comes after the facts: reasons for and against,
  contradictions between data and text, what to ask. The model works beside the page (`OpinionWriter.think`), one call for
  each house, kept in `payload.opinion` until a fact changes. Two different areas of land are found without a model.
- `PAGE_READER` in `worker/extractor.py`: a page read by an older reader is read once more by itself.

**2026-12-31**, listings the owner opens (same dossier, §10): the list «To complete» (`flag=to_complete`) has the houses known only from
their email; there a touch opens the listing in the owner's browser, and the extension of Atlas hands the page over. A site that
answers Atlas with its check is left alone for six hours (`REFUSED_SECONDS`), the houses stay planned.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute». «Check emails» is a `LongJob`: `GET /api/ui/cycle` tells the step, how many emails out of how many, the new houses found, why it did not work and when it tries again; the page «Houses» draws it with `<hxk-job>` instead of a message that disappears. Each house of the lists is taken for use without network (`on_device(each=…)`).

**In the page (2027-01-01)**: «Hide» on every card, row and listing, «Hidden» to see them again; closed sections show their main facts;
«Let's talk about this house» is the site's chat (`host.chat`) with one conversation for each house; on the map a touch on a shop or a pin
opens Google Maps, and the chosen house has its own button. A touch on a house of the map (or of the list beside it) asks `/api/ui/listings/{key}/roads` and shows its pins and
nearest places; the second touch opens it.
Balcony and parking come from `domain/house_facts.py` (`things_of`, `specs_of`): specs, rows and text together; «No» is an answer, silence is a question.

**Houses that are deleted (2027-01-01)**: hidden ones after `scout.discarded.keep_days`; the ones whose listing answers 404/410 (`gone_at`,
`_unavailable_http_status`) twice, a day apart (`_forget_gone`); words on the page only hide. When the owner opens one and the site answers so, it is hidden first
(`gone_opened`). Favourites, visits and notes (`keeps`) stay on the page, marked as gone. The record becomes `forgotten`: address and date only.

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): the houses told in chat carry `open` (the page of that house) and their picture, for the button under the answer.

- **What is open, for the assistant** (2027-01-01): the pages tell the site the house open, or picked on the map (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): the blocks of the page statistics sit on the WebUI's shared grid (`<hx-board>`): the owner moves and resizes them with «Arrange the blocks».

**2027-01-01** (dossier `docs/work/2027-01-01-mail-and-expenses`): links and photos are read from the mail as it was made (`html`), the text from the clean one; each mail is told to Iris as read or not, with the reason; a house keeps the email it was first seen in (`from_mail`, button on its page).
