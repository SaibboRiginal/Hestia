# Hestia-Hermes 📨

**Role:** Generic Proactive Dispatch Core
**Node:** Raspberry Pi (Always-On)
**Stack:** Python · FastAPI · Docker

---

`payload.files` [{blob_id, name, mime}] of an event reaches the clients as it is: Telegram sends the files under the message (2026-12-22, «Send it to me on Telegram» of Documents).

## Responsibility

Hermes receives generic domain events, matches them against active subscriptions, and delivers each
notification to **every client** of the user (Telegram, WebUI, future ones). It is the only outbound
messenger to the user's clients.

Hermes is core and generic: no domain-specific rules are implemented in Hermes.

---

## Event Flow

1. Domain module emits event (example: `entity.upserted`).
2. Hermes loads active subscriptions from Archive.
3. Hermes performs generic matching + dedupe checks.
4. Hermes dispatches alert via channel adapter.
5. Hermes writes delivery outcome to Archive dispatch log.

### Deduplication

Hermes deduplicates outbound events by `dedupe_key` (compound of event type, domain,
entity ID, and subscription ID). Only events in an "active" lifecycle state
(`created`, `queued`, `delivered`, `seen`, `answered`) block re-delivery.

**Time-based expiry for recurring events:** For event types listed in the setting
`hermes.dedupe.recurring_types` (default: `service.action_required`, `service.health`),
delivered events older than `hermes.dedupe.recurring_max_age` (default 3600 s)
are treated as stale and do NOT block re-delivery. This prevents persistent issues
like auth failures from being permanently silenced while still suppressing spam
within the cooldown window.

**Price drop (batched listings):** a listing already told to a subscription is told again only when its price
falls below the last price told (the lowest live row of that `dedupe_key`); the entity then carries
`previous_price` and the message says it is cheaper now. Same or higher price, or a batch still `queued`, stays
deduped (core review 2026-11-27 §4.5).

---

## Global notifications (2026-10-10, dossier `docs/work/2026-10-10-hermes-global-notifications`)

- **Clients** = Hub services with topology tag `layer:client` and `capabilities.notify_endpoint`
  (`modules/clients.py`, cached, reloaded on registry revision change). No client is hardcoded.
- **One notification** = one `outbound_events` row (`channel = "notification"`, id = `notification_id`) with
  `payload.notification` (title, message, level, source, audience, origin, actions), `payload.deliveries`
  (`{client: {state, attempts, ref, retracted}}`), `payload.read`, `payload.answer` (`modules/notifications.py`).
  One notification per event, whatever the number of matching subscriptions.
- **Audience**: `global` (default) or `origin` — `payload._origin: {client, session_id}`, a subscription channel
  `{"type": "client", "client": X, "target": session}`, or a direct send with a concrete target on a named
  client (Forge requester's chat). Origin-only notifications reach the other clients with `silent: true`
  (inbox only; Telegram skips them). Legacy channel `{"type": "telegram"}` = global.
- **Event payload keys**: `_message` (HTML; without it Hermes narrates once via Oracle for every client),
  `_title`, `_level` (info/success/warning/error; `service.action_required`/`service.health` → warning),
  `_source` (module label/filter), `_actions`, `_origin`, `dedupe_key`; `closes: <dedupe_key>` + `decision` +
  `outcome_text` closes an earlier notification (e.g. Themis `settings.proposal_closed`) without subscriptions.
  `_optional: true`: the buttons are only an offer (e.g. «Block it» under «A device entered»), so the notice is not
  counted among those waiting for an answer and is not recalled.
- **Link** `_link: {module, page, params?}` (client plugins): stored as `notification.link`, sent to clients and in
  the inbox view; the WebUI shows "Apri" → `/p/<module>/<page>`. Batched domains: one entity → its link; several from
  one module with `_link.list` → that list page.
- **Actions** `{id ≤ 20 chars, label|text, style, service, method, path, body}`: the client calls
  `POST /api/notifications/{id}/answer`; Hermes claims it with an Archive compare-and-set (first answer wins,
  late ones get `409 already_handled`), routes the action to the module via Hub (`"<client>"` in body =
  answering client), then sends `update` to every client. Module error → claim released (502). Legacy
  `{text, command}` → the client runs the Hub command and reports `/answer/outcome`.
- **Read state is global**: `/seen` and `/seen-all` (Telegram: any user message in the chat) → `update` to the
  other clients (Telegram replaces the buttons with "✓ Vista su WebUI" / "✅ Approva · da WebUI").
- **Retract**: agenda job `hermes.notifications.retract` (hourly) → `POST /api/notifications/retract-stale` asks
  clients to drop messages seen/handled more than `hermes.retract.after` hours ago (default 6; window 47 h,
  Telegram deletes only < 48 h; never while still waiting for an answer).
- **Retry**: per client — only the clients that failed are retried (`hermes.delivery.max_attempts`), then `dead`.
- Client contract (`kind: notification | update | retract`): see `Hestia-Swagger/swagger.yml` `ClientNotifyRequest`.

## One live reminder per thing (2026-10-17, dossier `docs/work/2026-10-17-hermes-repeat-notifications`)

- A module that nudges about the same thing again sends `replaces: "<key>"` in the event payload (alias
  `_replaces`; the key names the thing, e.g. `selfcare.reminder.<routine_id>`). The key is the row's `dedupe_key`;
  such events are **never deduped**.
- Hermes reads the latest row with that key: every still-open occurrence becomes `superseded` (compare-and-set,
  a concurrent answer wins) and every client gets `update {state: "superseded", superseded_by}` (Telegram deletes
  the message, over 48 h «↻ Replaced»; WebUI removes it). A late answer on it → `409 already_handled`.
- Counter in `payload.notification.repeat {count, skipped, since}`: previous not resolved → +1 / +1, else
  fresh. Clients get `repeat: {count, skipped, since, text}` from the 2nd occurrence («Saltato 2 volte · dal 12 ott»,
  readable aloud). The module's own text never counts skips.
- The chain ends (`payload.repeat_resolved`) when the user answers with an action flagged `resolves: true`
  («Done») or the module sends `closes: <key>` with `decision` `done`/`resolved`. Other answers («Skip») count
  as skipped. A chain idle longer than `hermes.repeat.reset_after_days` starts from zero.
- The inbox lists every state but `superseded`: only the live occurrence is shown.
- When to nudge stays with the module (e.g. Self care max 2/week).

## Notifications also as voice (2026-10-20, dossier `docs/work/2026-10-20-voice-module` §7.3)

- The module decides with its own setting `<module>.notifications.voice` (`hestia_common.reminders.voice_setting`) and puts
  `_voice: true` in the event payload (`reminder_event(voice=…)`; batched domains keep the flag for the batch).
- Hermes publishes the written notification as always, then in the background asks Echo (`VoiceClient.speak`, use
  `hermes.notification` declared in `voice_usecases`, `ogg_opus`, kept as class `notification`), stores
  `payload.voice {blob_id, duration_s, mime_type}` and sends every client an `update {voice: {blob_id, duration_s,
  mime_type, audio_b64}}`: Telegram sends a voice message replying to the notification; the WebUI inbox shows
  «Ascolta» (`view.voice`, bytes via `GET /api/ui/inbox/{id}/voice`).
- Echo down → `[🔄]`, the text stays the only form. Superseded (or superseded before the audio is ready) → the audio is
  dropped in Echo (`forget`).

## Da decidere, active client, secret form, Web Push (dossier `docs/work/2026-10-24-whole-cindy-brainstorm` W2)

- **«To decide»** (Cindy 5): agenda job `hermes.notifications.remind_pending` (hourly) → `POST
  /api/notifications/remind-pending`. Notifications still waiting for an answer after `hermes.wait.recall_hours`
  (default 4 h) get ONE grouped reminder «Da decidere: N» (repeat chain `hermes.pending_reminder`, so the previous
  reminder is replaced), each notification recalled once (`reminded_at`). The link opens the inbox filter `pending`.
- **Rings only where the owner is** (Cindy 20): if the presence says the owner used a client (`last_interaction_client`)
  within `hermes.delivery.client_active_minutes` (default 10, 0 = everywhere), the other clients get the notification
  `silent` (inbox only). Urgent ones (`_urgent`) and `origin` notifications keep their own rule; an unknown client
  (one Hermes does not deliver to) rings everywhere.
- **Secret form** (Cindy 4): an event with `_secret: {service, path, fields: [{name, label, type password|text|token}]}`
  shows a form (WebUI; Telegram gets an «Insert» Mini App button, never asks in the chat). `POST
  /api/notifications/{id}/secret {client, values}` claims it (first answer wins) and forwards `{values, client}` to
  the module through the Hub. Hermes never stores or logs the values (only the field names); clients see only the
  fields (`secret: {fields}`). A secret notification counts as pending.
- **Web Push** (C15, `src/modules/webpush.py`): the WebUI's browsers subscribe with `POST /api/push/subscribe
  {subscription, device}` (`GET /api/push/key` gives the VAPID public key; `DELETE /api/push/subscribe {endpoint}`).
  Subscriptions are rows of Archive `/api/hermes-store` (kind `push`). Every notification that rings on the WebUI is
  also pushed (title, plain text ≤ 300, link, id; never form values); 404/410 subscriptions are dropped. The VAPID pair is made by Hermes itself on the first start (`webpush.ensure_keys`, P-256), used at once and
  saved through Hephaestus as `HERMES_KEY_VAPID_PUBLIC` / `HERMES_KEY_VAPID_PRIVATE` in `src/.env` (retried in the
  background until saved; nothing to type, nothing to edit by hand). `POST /api/connections/reload-keys` re-reads
  `HERMES_KEY_*` (names only in the answer); they are also read at start, before `ensure_keys`: the container does not
  have them after a restart, and a new pair would silence every browser already subscribed.

## Questions (dossier `docs/work/2026-10-30-questions-in-notifications`)

- An event with `_question: {kind, options, allow_other, service, path, method?, body?}` asks like the chat card:
  `kind` = `confirm` (Sì/No by default) · `single_choice` · `multi_choice` (2–8 options, labels or `{value,
  label}`) · `free_text`; `allow_other` adds «Other…». Malformed = ignored (`normalize_question`).
- Stored as `notification.question`; clients get only `{kind, options, allow_other}` (`question` in the client body
  and the inbox view). It counts as pending: «To decide», the grouped reminder, never retracted while open, never
  held by presence.
- `POST /api/notifications/{id}/reply {client, answer}` (plugin door `/api/ui/inbox/{id}/reply`): text, or one value
  per line / a list for multiple choice; a value outside the options needs `allow_other` (else 400). Claimed with
  compare-and-set like an action (409 `already_handled` with the winning answer), routed to the module with
  `{...body, answer, answers, client, notification_id}`, then `update answered` to every client with the answer shown
  as labels. Module 409 → already handled; module error → claim released (502).
- WebUI inbox: the same card as a chat question (buttons, toggles + «Send», field for free text / «Other…»).
  Telegram: the chat-question keyboard, free text only after «Rispondi…»/«Other…» or as a reply to the message.
- First producer: Chronos routines (the assistant's questions during a routine). Any module: `reminder_event(question=)`.

## Notification style «Hestia's sentence» (dossier `docs/work/2026-11-06-living-hestia` F5)

Setting `hermes.notifications.style`: `card` (default, unchanged) or `sentence`. With `sentence`, before publishing,
`conversational_message()` asks Oracle (`/api/llm/generate` via `narrate`) to say an informative notification as
one short sentence of Hestia, like in chat. Warnings, errors, `service.action_required` / `service.health`, and
events with `_actions`, `_question` or `_secret` stay cards. Oracle down or empty answer → the card text as is.
The prompt speaks with the chosen name and gender (`hestia_common.identity`; Hermes follows the personal settings).

## Messages of the conversation (`_chat`, dossier `docs/work/2026-11-12-identity-and-proactivity`)

An event whose payload has `_chat: true` is a message the assistant wrote on her own (Athena «talks to you»,
`kind: athena.talk`): delivered like any notification (presence and quiet hours hold), but clients show it as chat
text and it is **never retracted** from Telegram. The inbox view and `GET /api/notifications` items carry `kind`
(the event payload's `kind`), which Oracle's awareness reads.

## API (MVP)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/events/ingest` | Ingest one event and evaluate subscriptions |
| `POST` | `/api/dispatch/send` | Legacy direct send: `owner` → every client; concrete target + client name → that client; `metadata.quiet` → inbox only, no push (e.g. an external AI's write, Hestia-MCP) |
| `GET` | `/api/notifications` | Inbox (`filter` all/unread/pending, `source`, `before`, `limit`, `client`) |
| `GET` | `/api/notifications/counts` · `/clients` | Unread/pending counters · discovered clients |
| `POST` | `/api/notifications/{id}/seen` · `/seen-all` | Global read state |
| `POST` | `/api/notifications/{id}/answer` · `/answer/outcome` | First answer wins, routed to the asking module |
| `POST` | `/api/notifications/retract-stale` | Agenda job: retract handled messages from clients |
| `POST` | `/api/notifications/remind-pending` | Agenda job: one grouped «To decide» reminder (Cindy 5) |
| `POST` | `/api/notifications/{id}/reply` | Answer to a notification question `{client, answer}` → forwarded to the module, first answer wins |
| `POST` | `/api/notifications/{id}/secret` | Secret form `{client, values}` → forwarded to the module, never stored (Cindy 4) |
| `GET` · `POST` · `DELETE` | `/api/push/key` · `/api/push/subscribe` | Web Push: VAPID public key · browser subscription on/off (C15) |
| `POST` | `/api/ui/deliveries/retry` | «Try again now»: failed deliveries sent again now (same pass as the retry loop) |
| `GET` | `/api/ui/deliveries` | Delivery log for the plugin page *Consegne* (rows carry `area {key, label, icon}`, title HTML-stripped) (`since`, `before` cursor, `limit` ≤200, `flag` held/quiet/retracted/failed/answered/superseded/pending, `client`, `source`) → `{items, summary, next_before}`; every row: per-client `{state, at, attempts, retracted, detail}`, flags, answer, message preview (no event payload). 502 = Archive down |
| `GET` | `/api/ui/subscriptions` · `/api/ui/clients` | Active subscriptions (domain, event type, filters, channels) · clients reached now |
| `GET` | `/api/ui/inbox` · `/api/ui/inbox/counts` | Plugin page *Notifiche*: same as `/api/notifications` · `/counts` with `client=webui` by default; `counts` is the sidebar badge source |
| `GET` | `/api/ui/inbox/{id}/voice?format=mp3` | Audio of a notification sent also as voice (from Echo): `{mime_type, audio_b64, blob_id, duration_s}`; 404 without voice |
| `POST` | `/api/ui/inbox/{id}/seen` · `/api/ui/inbox/seen-all` · `/api/ui/inbox/{id}/answer` | Same logic as the `/api/notifications/*` actions (body `client` optional, default `webui`; answer body `{action_id}`, 409 = already handled) |
| `POST` | `/api/ui/inbox/{id}/reply` | Plugin door of a notification question: same as `/api/notifications/{id}/reply` (body `{answer, client?}`) |
| `POST` | `/api/ui/inbox/{id}/secret` | Plugin door of the secret form: same as `/api/notifications/{id}/secret` (body `{values, client?}`; values never logged, the log has only how many fields) |
| `GET` · `POST` · `DELETE` | `/api/ui/push/key` · `/api/ui/push/subscribe` | Plugin doors of Web Push for the WebUI shell (Impostazioni → Personali → Messaggi): same as `/api/push/*` |
| `GET` | `/api/ui/manifest` · `/ui/webui/hermes.js` | WebUI plugin manifest + bundle (plugin contract) |
| `GET` | `/api/module/recap` | Daily recap piece «Notifications»: how many today, the important ones (warning/error), those still waiting for an answer; the recap itself (`replaces: athena.recap`) is excluded. Capability `recap_endpoint` |

Every `service.action_required` uses it, whatever the domain of the module that asks. System subscription (`service.action_required`) is bootstrapped at startup for the user (`owner`,
channel `{"type": "all"}` = every client; Telegram resolves `owner` to its `ALLOWED_USER_ID`); older `sys-action-required-<chat id>` subscriptions are
deactivated so alerts are not sent twice.
| `GET` | `/health` | Hermes health |

---

## WebUI plugin — inside view (2026-10-18, dossier `docs/work/2026-10-18-core-modules-and-external-mcp` §A2)

Icons, never emoji (DESIGN-SYSTEM rule, `docs/work/2026-10-20-icons-in-clients`): `<hxk-icon name tone>`. The inbox shows the level icon and hides the emoji that module texts carry for Telegram.

Core module (`kind: "core"`, order 140; its page **Notifiche** is `place="notifications"`, the rail bell since 2026-11-27), `api_prefix` `/api/ui/` (Hermes' own routes
are spread over `/api/notifications`, `/api/events`…, so the pages use small `/api/ui/*` doors instead):
- page **Notifiche** (`hermes-inbox`, order 140, P6 — ported from the WebUI built-in page, which redirects here):
  the inbox shared by every client (read here = read on Telegram). Filters *Da leggere · N* / *Da rispondere · N* /
  *Tutte*, module, *Anche da altri client*; grouped by day (Oggi, Ieri, …); level icon, repeat badge (↻), origin
  client, unread dot, title, message (Telegram-style HTML, sanitised: only b/i/u/s/code/pre/a(http)/br/blockquote);
  *Apri* on the module page of `_link` (marks it seen); the notification's buttons (first answer wins, 409 →
  «Already handled by …»), the outcome or *Scaduta*, «Vista su Telegram»; *Segna tutte lette*; *Carica altre* (40 per
  page, `before` cursor). Items shown in a visible tab for 1.5 s are marked seen. While visible the page polls
  `/api/ui/inbox/counts` every 20 s and reloads when the counters move (no SignalR in plugins). Sidebar **badge**
  = page badge `{source: /api/ui/inbox/counts, field: unread}`. Deep link `?filter=unread|pending|all&source=`.
  `filter=pending` reads up to 200 open notices and then applies `limit`: old ones still waiting are never hidden by newer ones.
  The live toasts stay in the WebUI shell (it is the client); the page's *Avvisi a comparsa* select writes the
  shell's own preference (`localStorage` `hestia_notification_prefs`, same origin) and fires the window event
  `hestia:notification-prefs` `{toast}`. «Reply»/«Open» on a toast opens `?focus=<id>`: filter «All», that
  notification first under «This one», highlighted and scrolled into view (a filter change drops it).
  Since W7 (dossier 2026-10-24-whole-cindy-brainstorm) the *Da rispondere* filter reads **Da decidere**; a secret
  notification shows its form in the card (password fields masked, *Invia* → `/api/ui/inbox/{id}/secret`, the
  values leave the page and are never kept); a button whose answer is `{execute: "command", command}` opens that tool
  on the *Comandi* page (`/p/mcp/commands?command=…`). An action with `connection: "<module>.<id>"` is not answered on the
  site: it opens that card in Connections and starts the sign-in; the notice stays until its module `closes` it.
- sub-page **Consegne** (`hermes-deliveries`, order 141, parent `notifiche`; rebuilt 2026-11-18, dossier
  `docs/work/2026-11-18-real-test-problems` F): grouped by day; each row = the icon of its area (`area` from
  `hestia_common.areas`, never a module name), the title without HTML and ONE sentence on what happened (delivered
  where · held back while you were busy · only in the list · not delivered: the reason in plain words + «Try again
  now» → `POST /api/ui/deliveries/retry` · waiting for your answer · your answer); the technical details (per-client
  state, attempts, raw error, type, id) only under «Details». Count tiles filter the list; filters by state and,
  with more than one device, by device; «How notifications are chosen» (subscriptions) is a closed section.
  Read-only apart from the retry: the inbox to read and answer is the **Notifiche** page above.
- widget **Consegne oggi** (`hermes-today-widget`, s/m, auto): today's notifications, failed, held, waiting.
- Hermes down → the page shows «Hermes not reachable» (SDK `hxk-state offline`).

Bundle: `ui/` (Lit, `@hestia/webui-sdk`) built in the Dockerfile Node stage →
`/ui/dist/webui/hermes.js` (outside `/code`: the compose dev mount of `src/` must not hide it; env
`HERMES_UI_DIST`, infrastructure). The manifest keys (`ui_manifest`, `ui_version`) go in the Hub registration.

## Hub registration

Registers at startup (retries) and re-registers every 60 s from a daemon thread (`hub-keepalive`), whatever the
first result: the Hub shows a service offline after 180 s without it and forgets it on restart. Until 2026-10-19 the
thread started only when every first attempt failed, so a healthy Hermes looked offline on *Mappa* (found by the
cloud test bench; regression test `TestHubKeepalive`).

## Constraints

- No domain-specific ranking logic.
- No DB access outside Archive APIs.
- No chat orchestration (Oracle responsibility).
- No connector/data-fetching logic (Hecate/module responsibility).


## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## Delivery semantics (dedupe + retry)

- **Dedupe key:** `payload.dedupe_key` → `question_id`/`brief_id` → for pre-formatted messages (`_message`)
  `event_type:domain:entity_id:<hash of text>` → else `event_type:domain:entity_id`.
  Before, a fixed `entity_id` (e.g. Argus `argus-batch`) deduped every later alert against the first delivered one.
- **Retry (rule 7):** failed client deliveries are retried every `hermes.delivery.retry_interval` (120 s) up to
  `hermes.delivery.max_attempts` (6) per client, then that client is marked `dead` (the row is `dead` only if
  no client got it). Attempts are stored in `payload.deliveries`.
- **Batches (real_estate):** a failed batch is re-queued with exponential backoff (`hermes.batch.max_attempts`, 6; settling window `hermes.batch.window`, 30 s),
  merged with entities that arrived meanwhile. Each queued entity has an Archive row (channel `batch`, `queued`, with
  its audience and filters): `delivered` once the batch is published, `failed` when Hermes gives up (so the next
  upsert of that entity can notify again), and at startup the rows still `queued` are put back in their batch — a
  restart during the settling window loses nothing (before 2026-11-27 such a listing was never notified).
- **Compare-and-set everywhere**: the «to decide» reminder mark, the release of held notifications, the voice copy
  and the retract pass patch a row only if it is still in the state they read, so an answer that arrives meanwhile is
  never reopened.
- Confirm questions without options are `yes` / `no` (values in English, labels translated).
- **Narration** uses Oracle `/api/llm/generate` (plain generation), not the full `/api/chat` pipeline. The call carries `voice: true`: Oracle writes as the assistant (name, she/he, style) in the personal «Language»; the prompt here holds only what to say, the data and the format, never a language (rule 13 of `docs/ARCHITECTURE.md`).

## Central settings (Themis)

Declared in `src/modules/hermes_settings.py` (`SettingsClient("hermes")`, router `GET /api/settings/effective`,
`POST /api/settings/reload`). All are `apply=live` (read at use time); Themis down → defaults with a `[🔄]` log.

| Key | Type / default | Effect |
|---|---|---|
| `hermes.delivery.max_attempts` | int 6 | Delivery attempts per client before that client is `dead` |
| `hermes.delivery.retry_interval` | int 120 s (min 15) | Pause between retry passes of failed deliveries |
| `hermes.dedupe.recurring_max_age` | int 3600 s | After this age a delivered recurring alert no longer blocks a new one |
| `hermes.dedupe.recurring_types` | list `service.action_required`, `service.health` | Event types with time-limited dedupe |
| `hermes.batch.window` | int 30 s | Settling window for batched entity alerts (also backoff base) |
| `hermes.batch.max_attempts` | int 6 | Attempts for a failed batch before giving up |
| `hermes.retract.after` | int 6 h (1–46) | Handled notifications are retracted from Telegram after this delay |
| `hermes.repeat.reset_after_days` | int 30 days (1–365) | A repeat chain idle longer than this starts again from zero |
| `hermes.notifications.style` | enum `card` (default) · `sentence` | `sentence` = informative notifications said as one sentence of Hestia (see below) |
| `hermes.log.level` | enum (boot = `LOG_LEVEL`) | Log verbosity |

Env keeps only infrastructure: `HUB_API_URL`, `ARCHIVE_API_URL`, `HERMES_SERVICE_BASE_URL`,
`HERMES_SERVICE_VERSION`, `HERMES_HUB_REGISTER_RETRIES`, `HERMES_HUB_REGISTER_RETRY_DELAY`,
`STARTUP_WAIT_TIMEOUT_SECONDS`, `LOG_LEVEL` (boot default only).

## Assistant presence

Notifications below the presence `notify.level` (all/important/urgent) are **held**: stored, delivered silently, marked `held`. When the level relaxes Chronos calls `POST /api/notifications/release-held` and Hermes sends one digest «While I was resting». Each digest line (`digest_line`) is the plain title — or the first real line of the message — with HTML stripped and cut on a word with «…»; the source module is never shown, nor ids in `<code>`/`<pre>` (also for notices stored before 2026-11-19). `important` holds info/success without actions; `urgent` lets through only errors and events flagged `_urgent`.

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Notifications»; deliveries subtitle «What was sent, to whom and how it went»; agenda title «Clean the notifications already handled».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): a web push without a title is signed with the assistant's chosen name; the inbox uses it for messages with no source. The «frase» style is called «{assistant}'s sentence».

## Module agent (Oracle operating mode «agents», 2026-11-17)
The Hub registration declares `when_to_use`, `manual` and `title`: in Oracle's operating mode `agents` they are this module's agent (job area, rules, label in the clients), which works only with this module's tools. Dossier `docs/work/2026-11-06-modules-as-agents`.

**2026-11-19 (unified connections, dossier `docs/work/2026-11-19-unified-connections`)**: Web Push keys are generated and saved by Hestia (`HERMES_KEY_VAPID_*`); `HERMES_VAPID_*` env and compose entries are gone.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: «Ring only where you are using me» help speaks of time, not minutes (the site shows it as a duration).

**2026-12-14 settings cleanup step 2 (`docs/work/2026-12-14-settings-cleanup`)**: the developer knobs of this module (internal limits, caches, timeouts, log level) are `technical`: off the Settings page, in Settings › Technical settings.

## Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
- A batch of houses whose price went down is titled «Price drop», not «New real estate listing»
  (`entity_batch_dispatcher._header`, from `previous_price`).
- Every house of a batch is in the message: the ones the model did not link follow as a list (`_compact_lines`), prices in
  figures. `oracle_client.message_html` turns page tags (`<p>`, lists, headings) into lines: Telegram refuses them.
- Local times in notices follow `TZ` (compose, default `Europe/Rome`).

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: the reminder of what waits for an answer: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): last words of the notifications page left in Italian now go through `tr`.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). A notification that Hermes was still delivering when it stopped is delivered by the retry pass; one already read on a client no longer rings later on another; speech and browser pushes run on their own threads so they never hold back the deliveries. An event that arrives while the storage is away answers 503 (it used to answer «nobody interested»), and the permanent «something needs you» subscription is tried until it is there. The reminder of what waits is not counted as «skipped», and a free answer keeps all its lines. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. on the pages the client that answered has a person's name, a late answer of another filter never overwrites the list, a voice notice does not start after leaving the page, the outcomes carry no emoji. `ArchiveClient.get_outbound_events` raises `StorageUnavailable` when the storage does not answer (503 on every route); publishing goes on without the check on duplicates and without the repeat counter.

**Port** (2026-12-24): published on `127.0.0.1` only. It answers to Hestia's containers and to the computer where it runs, never to the home network (`docs/ARCHITECTURE.md`, «Ports»).

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`).

**2026-12-24** (dossier `docs/work/2026-12-24-app-on-phone-and-tablet`): `POST /api/push/send` {title, message, link} → {sent}: one push to every subscribed device outside the list of notifications, for what a device must get by itself (the new address of the way from outside home).

**2026-12-25** (dossier `docs/work/2026-12-24-real-test-fixes`): the text of a phone notice loses its tags with a linear regex.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute»; the code asked by a notice stays in its field (`hxk-secret`) until it is accepted.
