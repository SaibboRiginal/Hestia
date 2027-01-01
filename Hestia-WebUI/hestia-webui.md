# Hestia-WebUI 🌐

Web-based chat interface for Project Hestia — the second client alongside Telegram.

## Status

**Phase 1: Backend Core** — DONE
**Phase 2: Angular Frontend** — DONE
**Phase 3: File Upload** — DONE (base64 inline via Hub routing)
**Phase 4: Settings + Commands** — DONE
**Phase 5: Chain of Thought** — DONE
**Phase 6: Feedback + Documents** — DONE
**Phase 7: Polish** — PENDING
**Phase 8: Docker + Deploy** — DONE
**Phase 9: Telegram Integration** — PENDING

## Stack

- **Backend**: .NET 9 / ASP.NET Core + SignalR
- **Frontend**: Angular 19 (standalone components)
- **Real-time**: SignalR WebSocket (Oracle NDJSON → typed JSON bridge)
- **UI**: Gemini + Mistral Le Chat inspired dark theme

## Architecture

```
Browser (Angular SPA)
    ↓ SignalR WebSocket + REST
WebUI Backend (ASP.NET Core :19015)
    ├── SignalR Hub /hubs/chat  →  Hub /api/route/oracle/api/chat → Oracle (NDJSON stream)
    ├── REST /api/webui/*       →  Hub /api/route/{service}/{path}
    └── TokenAuthMiddleware on EVERY request
```

**Critical: ALL inter-service calls go through Hub routing.** The WebUI backend NEVER calls Oracle directly.
Chat messages are sent to `{HUB}/api/route/oracle/api/chat` with `stream: true`. Hub forwards the request to
Oracle and streams the NDJSON response back with proper line delimiters (Hub adds `\n` after each line since
`requests.iter_lines()` strips them).

## Key Design Decisions

1. **Backend as security gateway** — frontend NEVER talks directly to internal services
2. **SignalR for real-time** — native reconnection, typed messages, cancellation support
3. **Single-token auth** — generated via Telegram, URL-based, one active at a time; **not asked on the home
   network** (LAN/localhost), always asked through the Cloudflare tunnel (see Security → Local access)
4. **Mistral-style CoT** — numbered reasoning steps, expand/collapse, tinted container
5. **Same app/ structure** — mirrors all other Hestia services
6. **OracleStreamService as typed HttpClient** — uses `AddHttpClient<T>` for managed HttpClient lifecycle (NOT singleton + manual HttpClient)

## Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| WS | `/hubs/chat?access_token=...` | SignalR chat streaming (Oracle NDJSON bridge). Message `context` (drawer packet) is appended to that turn's client instructions |
| POST | `/api/webui/auth/login` | Validate access token |
| POST | `/api/webui/auth/telegram` | Mini App login: `{initData}` (Telegram's signed launch data) → Telegram verifies it via Hub (`/api/webapp/verify`, owner only, ≤ 24 h) → `{status, token, expiresInSeconds}` (12-hour session token next to the main token; no token needed to call it) |
| GET | `/api/webui/auth/status` | Token status |
| GET | `/api/webui/auth/access` | `{local, tokenRequired, deviceNeeded}` — asked by the browser at start, no token needed |
| GET | `/api/webui/plugins/catalog` | Client plugins (Hub catalog `client=webui`), 15 s cache |
| GET | `/api/webui/plugins/{module}/bundle/{file}` | Module WebUI bundle file (via Hub) |
| ANY | `/api/webui/plugins/{module}/call/{path}` | Plugin → its own module; 403 outside its `api_prefix` (the prefix without its last `/` is allowed) |
| GET | `/api/ai/widgets?q=` · `/api/ai/dashboards` | Assistant tools `webui_widgets` / `webui_dashboards` (internal, via Hub) |
| POST | `/api/ai/mcp` | Same tools as MCP JSON-RPC (`capabilities.mcp_endpoint`, domains system/settings); was `/mcp` before 2026-10-18 |
| POST | `/api/webui/devices/ask` · `ask/{id}` | A new device asks to enter `{name, kind, client, key?}` → `{request_id, number, claim}`; then looks at its request `{claim, code?}` → `waiting` / `refused` / `code` (approved, the authenticator's code is missing) / `approved` + token. The only two open to whoever is not recognised |
| POST | `/api/devices/answer/{id}` · `/api/devices/block/{id}` | The buttons of the notices (Hermes, through the Hub; internal network only): `{word, number}` answers a request, empty number = «It is not me»; block a device that entered |
| GET · POST · PUT · DELETE | `/api/webui/devices…` | Devices and access: list, `first`, `waiting/{id}/approve\|refuse`, rename, `{id}/block`, `{id}/unblock`, remove, `telegram/resume`, `ticket`, `authenticator`, `authenticator/confirm` (see «Devices and access») |
| POST | `/mcp` | **Public MCP door for external AIs** (`McpDoorController`): body + `Authorization: Bearer` → Hub → Hestia-MCP `/mcp/external` (token, scope, rate limit there); no WebUI login, always a token, also at home. GET/DELETE → 405 |
| GET | `/.well-known/oauth-protected-resource[/mcp]` · `/.well-known/oauth-authorization-server` | OAuth metadata (`OAuthDoorController` → Hub → Hestia-MCP, with `X-Hestia-Public-Base`) |
| POST | `/oauth/register` · `/oauth/token` · `/oauth/revoke` | OAuth 2.1 for claude.ai / ChatGPT connectors (form or JSON body + `Authorization` forwarded) |
| GET | `/oauth/authorize` | Parks the request on Hestia-MCP → 302 to `/p/mcp/accesses?oauth=<id>` (consent card, behind login); refused client/redirect → plain error page; other errors → 302 to the client's registered redirect |
| GET | `/api/webui/plugins/{module}/image?path=` | Module image as bytes (the query inside `path`, e.g. `?size=medium`, is passed to the module) |
| GET | `/api/webui/transfer/modules` | Modules with the `transfer` capability (Hub registry) — «Export and import» |
| GET · POST | `/api/webui/transfer/{module}/describe` · `/{module}/items|export|import|files` · GET `/{module}/files/{id}` | Forwarded to the module's `/api/transfer/*` (only modules advertising `transfer`) |
| GET · POST · GET · DELETE | `/api/webui/transfer/restore-points[/{id}]` | Restore points: WebUI Archive blobs (gzip JSON, meta `kind: transfer-restore`), newest `webui.transfer.restore_points` kept |
| GET/POST | `/api/settings/effective` · `/api/settings/reload` | WebUI's own Themis settings (internal network only) |
| GET | `/api/webui/sessions/current` | Current session ID |
| POST | `/api/webui/sessions/clear` | New conversation (the one before stays in the history) |
| POST | `/api/webui/sessions/open` | `{sessionId}`: a conversation of the history is on screen, from now on the current one (gauge, «Compact», reactions, reload) |
| GET | `/api/webui/settings` | Get session settings |
| PUT | `/api/webui/settings` | Update settings |
| GET | `/api/webui/central-settings/{modules,items,revision,proposals}` | Impostazioni → Sistema: proxy to Themis (`items?module=&q=`). Below a module's settings the WebUI mounts that module's plugin `settings_panel` elements (catalog type `settings_panel`; e.g. Archivio → «Backup»), hidden while searching |
| GET | `/api/webui/central-settings/key/{key}/{options,history}` | choices for a setting · last changes |
| PUT/DELETE | `/api/webui/central-settings/key/{key}` | change (`{value}`) / reset to default — actor `webui` |
| POST | `/api/webui/central-settings/understand` | the owner's words `{text, local?}` → `{kind: change\|agenda\|none, changes[]}`; nothing saved |
| POST | `/api/webui/central-settings/key/{key}/undo` · `presets/{module}/{id}/apply` | undo · apply a preset |
| POST | `/api/webui/central-settings/proposals/{id}/{approve,reject}` | answer an assistant proposal (`by: webui`, first answer wins) |
| POST | `/api/webui/feedback` | Submit feedback (`interactionId` = the turn's `trace_id` from Oracle's `final` frame, training dataset) |
| POST | `/api/webui/chat/reaction` | The owner's emoji on one of Hestia's messages `{emoji, text}` → Oracle `/api/chat/reaction` of the current chat |
| GET | `/api/webui/chat/pending` | After a reload: open questions of the assistant + messages still queued in the current chat `{session_id, questions, queued}` (oracle-offline v3 G) |
| GET | `/api/webui/chat/context` | Context gauge of the current conversation → Oracle `/api/chat/context` (provider in use, window %, this conversation's tokens) |
| POST | `/api/webui/chat/compact` | Compact the current conversation → Oracle `/api/chat/compact` |
| POST | `/api/webui/chat/document` | Upload file (multipart) → base64 JSON via Hub → Oracle `/api/chat/document/json`, NDJSON streamed back (📎 in the chat bar) |
| POST | `/api/webui/voice/transcribe` · `speak` | Voice → Echo (`VoiceController`): voice message of the chat (use `webui.voice_note`, recording kept with the message `web:<session>:<msg>`) · «Ascolta» under a reply (`webui.listen`, mp3, kept with the reply) |
| POST | `/api/webui/voice/listen` · `say` · `{listen\|say}/{sid}/{chunk\|text\|end}` | Live mode **Parla**: mic stream (partials) and answer spoken sentence by sentence (`webui.live.*`) |
| GET | `/api/webui/voice/live` · `audio-for?ref_id=` · `audio/{id}` | Live settings (`silence_ms`) · kept audio of a message · one kept audio |
| GET | `/api/webui/agenda/feed.ics` · `feed-info` | Read-only ICS feed (→ Chronos `/api/agenda/ics`); auth = token **or** `?key=` = `WEBUI_ICS_KEY` (that path only). The rest of the agenda API moved with the page into Chronos's plugin (2026-10-19) |
| GET | `/api/webui/notifications?filter&source&before&limit` · `counts` | Inbox (→ Hermes `/api/notifications`, `client=webui`); the Notifiche page itself is Hermes' plugin |
| POST | `/api/webui/notifications/{id}/seen` · `seen-all` · `{id}/answer` | Global read state; answer (`{actionId}`, 409 = already handled elsewhere) |
| POST | `/api/notify` | Hermes notification client (`capabilities.notify_endpoint`), **internal network only** (not proxied, private IP): pushes `ReceiveNotification` on SignalR to every open browser; `retract` ignored (the inbox keeps everything); repeat chains: `update superseded` removes the old item from the Notifiche page, `repeat.text` shown as a badge on cards and in the toast |
| GET | `/health` | Health check |
| POST | `/api/webui/admin/generate-token` · `revoke-token` · GET `token-status` · GET/POST `public-url` | Admin (Telegram / tunnel script). **Guarded**: `X-WebUI-Admin-Secret` = `WEBUI_ADMIN_SECRET` when set, else only direct loopback/private-network calls not coming through Cloudflare/proxy |

### Client plugins, Home and dashboards (2026-10-17, `features/plugins/`, dossier `docs/work/2026-10-17-client-plugins/`)

- Modules declare WebUI contributions (pages, widgets, quick actions) with `hestia_common.plugin_client`; the Hub
  catalog lists them. `PluginCatalog` (.NET) caches it 15 s; `PluginsController` serves bundles and proxies each
  plugin's calls only under its own `api_prefix` (no other module, no Hub admin); the prefix without its trailing
  slash counts too (`/api/deadlines` for `/api/deadlines/`: a module's list and create calls on its API root).
- `PluginsService` (Angular): polls the catalog (60 s, on focus, on `online`), fetches each bundle with the token and
  imports it as a blob module; the bundle imports the shared SDK (`/plugins/_sdk/sdk.js`, built from
  `Hestia-Shared/webui-sdk` in the Dockerfile) through the import map in `index.html`. Elements get `host` + `ctx`.
- **Home and My day** (`/today`, where the site and the app open; dossiers `docs/work/2026-12-24-day-in-one-tap`, `2026-12-22-today-page`) = two views side by side,
  always both there: a sideways swipe or the two buttons on top go from one to the other at once (`?view=day` opens the second).
  - *Home* (`features/today/home-view`): the assistant with her sentence and the big button «What do I do today?», then the living cards and
    the small icons of the other pages. A card = `page(tile={source, rank})` of a module (`hestia_common.tiles`), drawn by the site alone.
    Favourites are `webui.look.home`, their place and size `webui.look.boards`; a long press (or right click) opens the quick actions, «Arrange» moves and resizes them on `<hx-board>`.
- **`<hx-board key="…">`** (`ui/board.ts`, cells in `ui/board-layout.ts`, test `tests/board.test.mjs`): the one grid for blocks, 4 columns on a phone, 8 on a tablet, 12 on a computer, rows of 48 px. Children carry `data-block` (name), `data-cells="w h pw ph"`
  (computer, phone), `data-fixed`, `data-name`; while `editing` a block is dragged (on touch after a short hold, so the page still scrolls), pulled by the right or lower border or by the corner, moved with the arrows and resized with Shift + arrows; «Undo», «As it was at first», «Done».
  Saved by width in `webui.look.boards`. A plain custom element: plugin pages use the tag as it is, with `arrange` for a button of its own: progress (training), statistics (wardrobe, houses, expenses), expenses of the month, mood of today and trend, home devices, what was noticed, activity of the models. A block nobody gave a height is measured and takes the rows its content needs, again when the content changes.
  - The card «My day» of the home shows the first three things of the path, in its order; the next one with an hour is always among them.
  - Look of the path (2027-01-01): cards left and right, as wide as their words; the dots leave the side of a card and come down on the next one (`.dots`, pure CSS, no fixed heights); green = done.
  - *My day* (`day-view`): the path. Every step of the modules (`/api/module/day`) and the calendar on one line of time, one tap to do it,
    take it back or say «Not today»; a step that needs a choice opens its page. The past shows only what was really done.
    Without network a tap goes to the module's own call, which waits on the device (`TodayService.act`).
  - `TilesService` and `TodayService` draw at once from a small copy in this browser, written only through `PluginsService.forDevice`
    (what a module hides, and the modules that keep nothing, are never in it; nor is the assistant's sentence), then the true answers come.
  - On a holiday `decor.component` hangs a garland and something on the cards (its glow is two strips faded by the graphics chip, never single pieces of a drawing), the greeting is the one of the day (Aphrodite `decor`, `greeting`).
- **Widgets** (`/home`, listed under Home) = quick-action strip + dashboard grid; until edited it is composed from widgets
  marked `auto` of the domain modules. A ready-made *Sistema* dashboard (`/d/system`) takes the core modules' `auto`
  widgets (hidden while there is none; deleting it leaves a `removed` marker in `webui.dashboards`). Other dashboards at `/d/:id` (listed in the Oggi panel). Edit mode: add, move and resize on `<hx-board>`, configure,
  remove; Oracle-created dashboards carry `created_by: oracle`. The Home header has no Talk / «Write here» button:
  the one door to the assistant is the bubble.
- **Navigation** (2026-11-27, dossier `docs/work/2026-11-27-webui-rethink`): icon rail (Oggi, Chat, Agenda, Spazi, the
  assistant, pins, Cerca, Avvisi, Impostazioni, state dot) + resizable, closable context panel (`layout/nav.service.ts`
  builds every list from the page `place` declared in the manifest: `space` · `agenda` · `assistant` ·
  `notifications` · `system`; default space for domain modules, system for core ones). Sub-pages are in the side bar,
  inset under the open page; inside an open space the side bar lists that space's pages with «All spaces» to go back. `/spaces` = tiles of every space. Phone: bottom bar Oggi · Chat · Agenda ·
  Spazi · Altro. Module pages at `/p/<module>/<page>`; plugin pages may show a `badge` counter (DESIGN-SYSTEM §9).
  **Search everything** (Ctrl/⌘+K or `/`, `features/plugins/command-palette.component.ts`): «Now», quick actions,
  module pages, dashboards, WebUI pages and, while typing, quick maths and dates (`quick-answers.ts`: «12*3»,
  «200 × 15%», «+10», «3/5/2027»), what the modules find in their own data (catalog type `search`: each provider is
  asked through the plugin proxy in parallel, 2.5 s each, and its group appears when it answers) and every setting.
  **Ask on the fly**: Tab or a leading «?» turns the box into a question; `POST /api/webui/chat/quick` streams a short
  Quick-mode answer (the chat's tools) in the browser's «Quick questions» conversation; «Continue in chat» opens it.
- Client config (Themis, scope user, layer `client`): `webui.plugins.hidden`, `webui.plugins.order`,
  `webui.home.quick` (pinned chips), `webui.dashboards` (`{dashboards: [...]}`), `webui.plugins.prefs`,
  `webui.sidebar.pinned` (pages pinned on the rail, in order). Panel open/closed and width are per browser.
  Impostazioni → Personali → "Moduli e Home" toggles each module/contribution.
- PWA: `public/manifest.webmanifest` + `public/sw.js` (registered in production only). Offline the shell, catalog,
  settings and plugin bundles come from cache; plugin calls reject with `offline`; the rail shows an "offline" mark.
  The home-network "no token" answer is remembered for offline starts. Logout clears the data cache.
  The SDK runtime (`/plugins/_sdk/sdk.js`, one URL for every build) is network first: a cached copy is used only
  offline, so an updated module bundle never runs against an old SDK (2026-11-28: «does not provide an export named
  'tr'» after an update; caches renamed v2 to drop the old copies).
- `webui_widgets` with words that match nothing answers the whole list; labels come in the owner's language.
- Dashboards from the chat: Hestia reads `webui_widgets` / `webui_dashboards` and proposes `webui.dashboards`
  (Themis, layer `client:webui`); the confirm card appears in the same chat (ChatHub sends the answer with
  `client: webui`, shows the outcome as a notice) and the WebUI reloads its config (also every 60 s).
  The same card asks before a deletion (2026-12-23): one button per answer, «chat» counts as a yes, the notice shows
  Oracle's `action.message`.
- `hx-page-header` leaves room for the menu button below 860 px by itself: no page repeats it (2026-12-23, on «Spaces» it
  covered the title).
- CSP: `script-src … blob:` (plugin modules), `img-src … https:` (module photos) and `media-src 'self' blob: data:`
  (every sound the site plays is a blob URL: without it «Ascolta», voice messages, Parla and the setup's voice try
  stayed silent, fixed 2026-11-07).
- Icon set (`ui/icon.component.ts`, mirrored by the SDK `hxk-icon`): 2026-10-20 added `bookmark` (Oracle page **Memoria**: what Hestia remembers, from chat or an external AI via `memory_note`); 2026-10-19 added `wallet`, `upload`, `target`,
  `mail`. New plugins that use them: **Spese** (module `plutus`, decade 60: Panoramica, Movimenti, Budget,
  Abbonamenti, Importa, Statistiche, Categorie e regole; widgets *Spese del mese* / *Ultimi movimenti*; quick action
  *Spesa veloce*) and Iris' core page **Email** (subscriptions, deliveries, «Check emails»). No WebUI code: both
  come from the Hub plugin catalog.

### Adesso, Scopri, aspetto, Web Push (2026-10-29, dossier `docs/work/2026-10-24-whole-cindy-brainstorm` W7)

- **Taps** (`services/metis.service.ts`): every page opened (`/p/<module>/<page>` → `<module>.<page>`, WebUI pages
  → `webui.<path>`) and every quick action or suggested tool run is a tap, sent in batches (20 s, 40 max, on tab
  hide) to `POST /api/metis/usage` `{taps:[{client: webui, kind: page|action|tool, ref, label, at}]}` through the
  Metis plugin door. Offline taps wait for the next one.
- **Adesso** (`features/plugins/now-row.component.ts`): Home row above the quick strip, from
  `GET /api/metis/now?client=webui` (up to 6, each with its reason); a tap opens the tool on the *Comandi* page
  (`/p/mcp/commands?command=…&args=…&run=1`: run at once when nothing required is missing). Hidden when empty. The
  Ctrl/⌘+K palette lists the same items first, in the group *Adesso*.
- **Scopri** (`/discover`, `features/discover/`; like «System», its header leaves 56 px for the phone menu button): features never or rarely used (`GET /api/metis/discover?limit=50`),
  grouped by module, search, *Prova* opens the tool like *Adesso*.
- **Aspetto** (`services/appearance.service.ts`, `layout/appearance-layer.component.ts`): `GET /api/appearance/now`
  through the Aphrodite plugin door at start, when the catalog shows the module and when the tab comes back after
  30 min. The profile accents (`accent`, `accent2`) go over the user's own theme (`ThemeService.setPalette`:
  `--accent`, `--accent-hover`, `--accent-soft`, `--accent-2`); the light effect (snow, leaves, petals, confetti,
  hearts, stars, pumpkins, fireworks, sun) is a fixed layer with no pointer events, **behind** the page (`z-index: -1`: the backdrop is painted on `html` alone, never over a card or a word), off with *riduci movimento*. What falls is
  `<hx-effects>` (`layout/effects/`, docs/work/2027-01-01-blocks-effects-speed), one engine for all of them: `engine.ts` (only positions: pieces, wind,
  pointer and finger, what lies on the blocks), `painter.ts` (each piece painted once, then copied), `shapes.ts` (outlines and colours), `flora.ts` (seven leaves and seven petals, painted with veins and light, none symmetric). It falls for as
  long as the home is open, about 26 steps a second, goes out while the owner writes and stops in a hidden tab. A block with `<hx-ledge />` inside lends its upper edge: snow piles up there,
  leaves and petals lie down, a pointer or a finger clears it. With no effect of the day the season's `decor.topping` falls. `EffectsService.falling` is the door for who moves in it: the pet
  leaves a trail, gets covered and shakes it off, jumps at a piece, the assistant pushes it aside and is glad when an edge is cleared. Every year changes amount, size and wind a little (`howOf`).
  A new effect = one entry in `HOW`, one in `ART` and in Aphrodite's. New Year starts with
  `<hx-fireworks>` (`layout/fireworks.component.ts`, one canvas) over `layout/fireworks.ts` (the programme and the way of the sparks), about 11 s, then the season falls. Who lives on
  the site is in «Characters» below. A click on the assistant opens the **mini chat** next to it
  (`layout/mascot-chat.component.ts`, with the page attached: see «The assistant's button» at the end; «Open in chat», Esc closes); on the Chat page a click only makes it wave.
  Holding it (550 ms) starts or stops «Parla». While it is on screen the bottom-right bubble is hidden (one door).
  **Reactions** (`services/mascot.service.ts`, piece 4 of `docs/work/2026-11-27-webui-rethink`): plugin pages call
  `host.event(kind, data)`; fixed rules turn it into `{kind: cheer|proud|comfort|nudge, text?, action?}` (15 s quiet time),
  shown as a bubble by the assistant with its own gesture (5 s, 9 s with a button; the button opens the mini chat with the
  sentence ready), and the pet cheers too. With nobody on screen only reactions with a button become a toast.
  Impostazioni → Personali → Aspetto: «Temi delle feste» (profile of now, link to *Aspetto*), who is the assistant's
  figure, who is the pet (`PUT /api/appearance/choice/webui`) and their size (this browser); also found with Ctrl+K.
- **Characters** (`layout/characters/`, dossier `docs/work/2026-12-22-mascot-game`): the assistant made visible and a pet,
  sprite sheets from `GET /api/appearance/now`. A small game engine moves them, no model; it only reads the page.
  - `world.ts`: the visible top edges of the blocks (buttons, links, titles, pictures, boxes with a border, a colour or a
    shadow; plugin pages too, through their shadow roots) are one-way platforms, plus the floor (on the phone the bottom
    bar). Read again after a DOM change or a page change (at most twice a second, 3 ms a frame) and followed while scrolling.
    While the window is resized ground and blocks are updated at every step (`resize`), the full reading comes when it stops.
    Whoever ends up below the ground is put back at once on the closest block (`Body`): never out of sight.
    The message box and the field in use are never walked on. `data-perch="off"` on an element excludes it and what is in it.
  - `path.ts`: A* on walks, jumps and drops, only the first step is used. `body.ts`: gravity, jumps, being carried and
    thrown. The feet need the whole body on the block, so it never hangs over an edge. `pet-brain.ts`: energy, boredom,
    curiosity and affection score what it can do (explore, look at something new, play near the assistant, wash, rest,
    sleep); the best wins and every choice has a reason, no dice. It rests most of the time: `Pace` (calm by default, lively, wild;
    `localStorage` `hx.characters.pace`) sets how long. No trips while the owner writes, never stops in front of
    something to press, asleep when the assistant's presence is asleep.
  - `sprite.ts`: draws the sheets. Every assistant is 116 px tall and every pet 60 px (`PAGE`), measured on the still body, with
    the same area for the pointer, whoever drew them.
  - `hand.ts`: the pointer as a character sees it. Passing = the pet turns to look; stopped close = a paw (at most every 9 s); stopped
    overhead = a hop; stroked = it purrs; a click = a caress, then a hop, then (6 in 5 s) it sulks and leaves; after a click it runs along with the
    pointer for at most 6 s; a click on an empty place calls it; shaken in the hand it is dizzy; shaken in front of it = it runs after it, and gives up when the game stops. A pointer used for work is never chased.
  - 2027-01-01: no strip at the bottom of `main` is reserved for them (it was an empty band under the chat box): the room is
    `--foot-inset`, inside what scrolls. In the Chat on a phone they are not drawn (`appearance-layer.component.ts`).
  - 2027-01-01: words count too. `World.texts` holds where the letters are: nobody rests in front of them, and when the page changes
    under it the pet takes a few steps to the closest free place, also while the owner writes. With words and buttons everywhere (a
    phone) the assistant looks in from the side of the window, half out. The loop never runs inside Angular, whoever starts it.
  - 2026-12-24, after the owner's test: a menu entry, a title or a button without a box counts as a block only for what
    is written in it (`World.inside`), never for an edge nobody sees; no step is planned beyond the sides of the window
    (`REACH.x1/x2`) and a body that does not advance gives up; on a page made only of cards the pet may stand over a card.
    The assistant goes from home to the seat of a page and back by fading (`moveUnseen`), rides its seat while the page
    scrolls (`carry`) and keeps the place it moved aside to while that is free (`waitingSpot`): flights are for errands.
  - `assistant-brain.ts`: floats, so it can stay anywhere; it keeps the place where the owner drops it
    (`webui.look.characters`, shares of the window). It shows what the assistant is doing (thinking, talking,
    listening, sleeping from presence), never stays on top of
    something to press (it steps aside and comes back), looks at the pet or the pointer and judges what the pet does (9 s between comments).
    It waves to a pointer that comes near after two minutes, likes to be stroked twice, loses its patience at the fourth click in a row.
  - `together.ts`: the scenes of the two, always the same ones in turn: a caress, a trick, a fright, the pet in the assistant's arms
    when the owner leaves it there. `Mark` = the sign over a head (heart, note, `!`, `?`, stars, puff).
  - `characters.component.ts` (`<hx-characters>`): the loop (outside Angular, only with the tab visible; at most about 70 steps
    a second, 12 when nobody moves, 5 when asleep, 1 when nobody is on screen), right click or hold on the pet = menu
    (pace, change the character, hide with undo), hands (tap, hold, drag, throw; only the body takes the pointer, and a click on
    the pet over a button is the button's) and `MascotService.order({who, act,
    where})`, false when nobody can do it. «Riduci movimento» = still poses, still draggable.
  - **Orders of the assistant**: every chat turn carries `stage` (who is on screen, names of the blocks; `ChatHubMessage.Stage`
    → Oracle) and the answer may bring `mascot.stage` signals, done by `MascotService.perform` (each character its own
    orders, one after the other). When the owner is back after 10 minutes, or the assistant writes first, the site asks
    a little scene to `POST /api/appearance/direct` (few a day, limits in the settings). An order that cannot be done is ignored.
  - A change made on the page «Look», or a drawing that arrives there, shows at once: `PluginsService.changed` (every write of a
    plugin page through its host, or `host.event('changed')`) makes `AppearanceService` read `GET /now` again. Characters with
    `scale` < 1 are drawings: they are drawn smooth, not in blocks.
  - Tests of the engine without a browser: `npm test` in `Hestia-WebUI/frontend` (`tests/characters.test.mjs`, also in CI).
- **Web Push** (`services/push.service.ts`, `public/sw.js`): Impostazioni → Personali → Messaggi → *Notifiche su
  questo dispositivo*: VAPID key from `GET /api/ui/push/key` (Hermes door; no key = «Non ancora attive sul
  server»), `pushManager.subscribe`, `POST /api/ui/push/subscribe {subscription, device}` (device = browser + OS
  only); off = `DELETE` + unsubscribe. The worker shows `{title, body}` (tag per notification, pending ones stay
  until touched) and a tap opens the notification's `link` page (or *Notifiche*), focusing an open tab.

### Sidebar, conversations, chat parts, live everywhere (2026-10-29, same dossier W7 part 3b)

- **Sidebar** (`layout/shell.component.ts`): SVG logo; under «Create with Hestia» a visible **Cerca** (opens the Ctrl+K
  palette through the window event `hestia:palette`) and **Parla**; sections *Generale* (now above) · *Fissati* ·
  *Conversazioni* (pinned conversations, else the 3 latest; *Tutte le conversazioni* opens the history) ·
  *Dashboard* · *Moduli*; the system modules' pages are behind one **Sistema** entry at the bottom (sum of their
  counters) → page `/system` (`features/system/`, modules with their pages, pin to *Fissati*, link to the *Sistema*
  dashboard). A pinned system page still shows in *Fissati*. Compact mode = the collapsed sidebar (icons only).
- **History** (`features/chat/chat-history.component.ts`, `services/chats.service.ts`): second sidebar, every
  conversation (pinned first), search in titles and messages, from/to dates, tag filter, *Carica altre*; per
  conversation pin, title, coloured tags (9 fixed hues) and, in the same panel, «Don't use for training»
  (`training_off`: its turns never enter the training dataset and the saved ones are dropped). Opening one loads its messages (`/api/ui/chats/{id}/messages`,
  markdown answers rendered) and sets it as the session the next message goes to. Through the Oracle plugin door.
- **Answer parts** (`features/chat/answer-blocks.component.ts`): ```` ```hestia-ui ```` blocks (also when the answer
  arrived as HTML `<pre><code class=language-hestia-ui>`) become card, stat, table, list, checklist, chart (SVG bars or
  line) and button (sends its text as your message); tone = role colours of the theme.
- **Files** (dossier `docs/work/2026-12-24-photos-to-the-right-place`): several can be chosen, sent one at a time, the words are for all. A file put
  in its area shows «Undo», «Change place» (item `places`) and the next steps (`more`, «Remind me on …»); when the assistant is not sure, the areas are buttons.
- **Ho fatto** (Oracle `changes` frame, Cindy 13; .NET `OracleEvent.items`): the writes of the answer with
  «Cancel» = the inverse tool through Hestia-MCP `POST /api/mcp/ui/tools/call`; undone rows are struck through.
- **Origin** (Cindy 6; `final.origin`, .NET `OracleEvent.origin`): a small label above an answer started by a
  routine, a module or an external AI.
- **Talk everywhere** (`layout/voice-stage.component.ts`): from the writing bar, the sidebar, the Home or Ctrl+Shift+Space the
  whole page becomes the conversation by voice; details under «One writing bar» below.
  A question of the assistant is read with its options («Puoi dire: A, B o C», `spokenOptions`); the spoken answer is
  the next message, which closes the question in Oracle (dossier `docs/work/2026-10-30-questions-in-notifications`). A Hermes notification with
  `question` counts as pending in the shell toast («Reply»); the card is in the Hermes *Notifiche* page.
- **Detta** (chat composer): speak, the text lands in the box to read again; use case `webui.dictation` (declared by
  `VoiceController`), nothing is kept.

### Voce (2026-10-20, dossier `docs/work/2026-10-20-voice-module`)

- Chat composer: with an empty field the send button is a **microphone**. Touch: hold to record, release to send,
  slide left to cancel. Mouse: click to record, then bin or send. The voice message appears at once as an audio
  bubble (play, duration) with «Transcribing…», then its transcript; the text goes to Hestia like a typed message
  (`ChatService.sendVoice`, `services/voice.service.ts`).
- **Ascolta** (volume icon) under every reply: Echo reads it (kept, a second play is not generated again).
- **Parla** (header, waveform icon, `services/live-voice.service.ts`): live conversation by voice with the same chat.
  The browser measures the mic level: speech start opens Echo's `listen` stream (chunks every 800 ms, partial text
  shown), a pause of `echo.live.silence_ms` (1250 ms; with a voiceprint, other voices are muted by Echo first, so the
  TV does not keep the turn open) ends the turn; the answer, while it is written, goes to Echo's `say` stream
  and the sentences play in order; speaking again (or «Stop») stops the voice and the answer. No external live
  service. The panel shows Ti ascolto / Ti sento / Ci penso / Sto parlando. Its turns go to Oracle with
  `spoken: true` (SignalR `chat` message → `ChatHubMessage.Spoken`): short spoken answers, no lists.
- **Name of the assistant** (`services/identity.service.ts`, dossier `docs/work/2026-11-12-identity-and-proactivity`):
  reads/saves the five personal settings (`themis.personal.assistant_name|assistant_gender|owner_name|owner_call|language`)
  through the central-settings door. The chat («Write to …», «Talk to … by voice») and the setup greeting show the
  chosen name; the product stays «Hestia». Guided setup, second step **«You and me»**: your name (needed to go on), how
  to call you, her/his name, a she or a he, «Your language» (notifications and the messages she writes first;
in chat she answers in the language you write) → saved live. Later: Sistema → Impostazioni → Personali.
- **She wrote first**: a Hermes push whose payload has `_chat` (Athena «talks to you») is also added to the open
  chat as a message of hers (it stays in Notifiche too).
- **Reactions** (dossier `docs/work/2026-11-06-living-hestia`): Oracle's `reaction` frame shows Hestia's emoji on the
  owner's bubble; `final.reaction_only` removes the empty answer bubble. Under her messages the smile button opens
  six emoji (👍 ❤️ 😂 😮 😢 🙏); a tap shows it at once and posts `POST /api/webui/chat/reaction` (same emoji again =
  taken away). Chat reactions are real emoji (chat content), the rest of the UI keeps the stroke icons; the list lives in `features/chat/reaction-emoji.ts`, the one file the icon gate (`check_icons.py`) exempts.
- Hub registration declares `voice_usecases` (`webui.voice_note`, `webui.listen`, `webui.live.listening`, `webui.live.voice`).
- Icons `frown`, `meh`, `laugh` (with `smile`: the five mood faces of «Mood», 2026-10-30) in the shared icon set
  (`hx-icon` and the SDK's `hxk-icon`); the chat notice `mood.saved` «Mood noted» needs no client change.
- Icons `mic`, `mic-off`, `volume`, `waveform` in the shared icon set (`hx-icon` and the SDK's `hxk-icon`).

### Notifiche (2026-10-10; since 2026-10-19 Hermes' plugin page `/p/hermes/notifications`, `services/notifications.service.ts`)

The page moved into Hermes (plugin, badge from its own counts); `/notifications` redirects there keeping the query.
The WebUI keeps `NotificationsService`: SignalR pushes, toasts (mode from `webui.look.notices`, shared with the page through localStorage + the
`hestia:notification-prefs` event), seen-on-push while the plugin page is open. As before: Hermes inbox shared by
every client (Archive through Hermes); filters
*Da leggere · Da rispondere · Tutte*, module filter, toggle *Anche da altri client* (notifications that answer
a request made on another client, hidden by default); grouped by day; action buttons or outcome
("Approva · da Telegram · 10:42"). Live: SignalR `ReceiveNotification` (`notification` / `update`), refresh on
reconnect. Seen = shown on the page in a visible tab, or a toast in a focused tab (global: also seen on Telegram).
Toasts (*tutte / solo importanti / nessuno*) are a per-browser preference in the page's menu.

### Frontend structure (rewritten 2026-10-03)

Claude-like design system with themes (`src/app/core/theme`), UI kit (`src/app/ui`), shell with module registry
(`src/app/app.modules.ts`) and lazy feature pages: **Chat**, **Agenda di Hestia** (since 2026-10-19 Chronos's plugin page
`/p/chronos/agenda`, `/calendar` redirects; `Hestia-Chronos/ui/src/agenda.ts` + `ui/src/cal/`; calendar: month/week/day/list — list has an *Adesso* divider and the outcome of past items —
sidebar mini-calendar + layers + module/type filters, popover details, editor with recurrence builder, drag & drop
move/resize, skip/restore, pause, run now, cancel, "only this occurrence" vs "whole series"), **Comandi & MCP**
(tools from Hestia-MCP `tools/list` as client `webui`, run with `tools/call` — `HubClient.McpListToolsAsync` /
`McpCallToolAsync`; arguments come from each tool's JSON schema),
**Sviluppo** (Forge tasks + repository, see below), **Documenti**, **Impostazioni** (themes, tone, reasoning display, instructions, session).
Look (2026-10-29, default changed 2026-11-27 to **Aurora** + **Vetro**, ring logo `<hx-logo>`): 14 colour themes (Aurora, Ardesia, Oceano, Foresta, Lavanda, Cipria, Sabbia and their dark twins,
Mezzanotte; Terracotta retired 2026-11-28, a saved choice moves to Aurora) in one typeface (no serif) × 3 styles (Classico, Vetro, Netto) with knobs for corners, borders, transparency/blur and animations,
per browser (`core/theme/looks.ts`); thin themed scrollbars; the rail shows one state dot (assistant state; the
connection only when it is not «Connected»).
Rules for new UI: **`frontend/DESIGN-SYSTEM.md`**.

### Sviluppo page (2026-10-04; since 2026-10-19 Hephaestus' plugin page `/p/hephaestus/development`)

Moved into Hephaestus (`Hestia-Hephaestus/ui/src/development.ts` + `ui/src/forge/`, adds *Copia per AI*); `/forge`
redirects keeping `?task=` / `?view=`. Same behaviour as described here. Comandi & MCP (`/commands` →
`/p/mcp/commands`) and Documenti (`/documents` → `/p/oracle/documents`) moved the same way; their old WebUI
controllers are gone (chat upload stays in `ChatController`).
Codex / Claude Code style page for Forge, Hestia's self-development engine:
- **Task** mode: left = task list (search, filters Tutti/Aperti/Applicati/Non riusciti, live state dot);
  centre = the engine **conversation** (`forge-transcript`: messages, collapsible reasoning, every tool call with
  input/output, Edit shown as a mini diff, Bash as a command, final result with turns/cost) + engine summary +
  composer **"Chiedi una modifica"** (new task with `parent_task`: same dossier, outcome as context);
  right = context panel **Panoramica · File · Diff · Dossier · Test · Log · Ramo** (timeline, deploy plan,
  cost/turns, file list → diff, dossier markdown, full pytest output, engine/deploy logs, branch/compare).
  Header actions follow the state: Avvia / Avvia ora / Approva e applica / Rifiuta / Rollback / Riprova.
- Page header **Pausa / Riprendi** (2026-10-11): manual pause of Forge (`hephaestus.forge.paused`); while paused a
  banner over the task list says nothing starts on its own; resuming asks confirmation and restarts nothing held.
- Who proposed each task: list rows show *Tu* or the module (Athena, Argus, Riparazioni) and the filter **Dai moduli**;
  the task header says "proposto da …". Proposed/scheduled tasks have an engine picker next to **Avvia**.
- **Repository** mode (`repo-browser`): commit log with branch graph (all branches toggle, file history),
  commit detail (files + diff), file browser at any ref (markdown preview), branches with ahead/behind and Forge
  task links, compare, tags, `docs/work` dossiers with version/status/progress, root CHANGELOG.
- Live: while a task works the page polls every 4 s (task + new transcript events), files every ~12 s;
  the list refreshes every 15 s. Deep link `/forge?task=<id>` (Agenda Forge items: **Apri in Sviluppo** → `/p/hephaestus/development?task=`),
  `/forge?view=repo`.
- Width: ≥1280 px three columns; 861–1279 list + centre with *Conversazione / Dettagli*; ≤860 px one column
  (list → task with back button).

### Impostazioni (2026-10-10, VS Code-like since 2026-10-11, `features/settings/`)

- **Chapters** (2026-12-22, dossier `2026-12-22-pages-redesign` §3.6, `chapters.ts`): the menu is the side bar, the page has none.
  «Per te» = Tu, Avvisi, Voce e risposte, Aspetto, I tuoi spazi; «Sistema» = Come sta, Modelli e consumi, Collegamenti, Aggiornamenti e
  copie, Sviluppo, each with its system pages listed under it while it is open (`NavService.settingsMenu`). A setting goes to the chapter
  whose `keys` start its key, else to its module's; an unlisted space goes to *I tuoi spazi*, an unlisted core module or page to *Sviluppo*.
  `/settings` = a card per chapter with its `main` rows (short help) and the way to the rest; `?chapter=<id>` = one chapter whole, cards in
  two columns (`.hx-cards` in `styles.scss`; a row looks at the width of its card). The search (Ctrl/⌘+F) and *Solo modificate* list the
  matches of every chapter, the words found highlighted (`search-highlight.ts`). *Avanzate* shows where it matters.
- **Asked in words** (`wish.ts`): the box sends the words to Themis (`POST …/central-settings/understand`, with the choices of this browser:
  theme, style, notices, reasoning, characters); old and new are shown and saved only on «Va bene». A matter of hours goes to
  `/api/agenda/planned/understand`; something new opens *Avvisi e cose programmate* already on it (`?say=`).
- Shortcuts: `?key=<key>` · `?module=oracle` · `?section=messages(&row=…)` · `?tab=transfer` · `?level=technical`: they open the chapter, bring
  the row in view and mark it. Module health is not shown here (Come sta › Salute).
- Personali use the same rows as Sistema (`<hx-setting-shell>`); tone and instructions are the profile values in
  Themis (WebUI settings API), any other `scope: user` setting a module declares appears under *Assistente*
  as a normal `<hx-setting>`. User-scope settings are not repeated in the module pages.
- The owner's own data declared by Themis (`themis.personal.*`, `isPersonalKey`) is shown in Personali, never under
  Sistema (2026-12-14 review): *Tu e l'assistente* (names, she/he, language) and *Luoghi e unità* (places, currency,
  week start, birthday with a date picker), mapped by `personalSectionOf` in `personal-rows.ts`. *Istruzioni personali*
  save by themselves after a pause in typing or on leaving the field («Salvo…» / «Salvato»), like every other row.
  *Notifiche su questo dispositivo* not ready on the server offers «Riprova».
- Controls by meaning (2026-12-14, `setting-control.component.ts`): a time setting (declared unit `unit_id` ms, s, min,
  h/hours, days) is a number plus a unit menu, shown in the most readable unit («1 ore», not «3600 s») and stored in
  the declared unit; a float between close limits is a slider with the words of its `ends` (default «Basso / Alto»);
  `editor: date` is a date picker. The HTTP interceptor does not translate `/central-settings/items` again: Themis
  already serves them in the owner's language (a second pass turned «Account» into «Conto»).
- *Moduli e Home* (chapter I tuoi spazi) is one row per module with a count of its pages/widgets/quick actions, opened on click.
- **Technical settings** (2026-12-14, step 2): a setting declared `technical=True` (timeouts, caches, internal limits,
  log level, the WebUI's own sidebar/plugin state) is not on the page; `/settings?level=technical` (under *Sviluppo* in the side bar)
  shows only those, by module, with the same search. `/settings?key=<key>` of a technical key opens that mode.
- **Reminders** of every space (`<module>.reminder.enabled|max_per_week`, `<module>.notifications.voice`, declared by
  `hestia_common.reminders`) are one table in *Notifiche e promemoria* (a row per space: on/off, most a week, by voice),
  not repeated in the module chapters (`isReminderKey`, `reminderRows`).
- Live choices: an `enum` or `list` with `options_source` loads its choices from the module (calendars, voice uses,
  Wi-Fi the phone reported); a `list` with choices is a set of checkboxes (saved values never in the list stay ticked);
  an empty live list says «Ancora niente da scegliere: collegalo prima» with a link to Collegamenti. A `model` field
  is chosen from the live list of its service, by name («Opus 5.6»); it is typed only when the service gives no list. Voice JSON editors (`voice_*`) link to the Voice page, tab Engines.
- A module chapter = its groups; a group with presets shows *Economico / … /
  Personalizzato* (custom = values match no preset). Settings that declare `row` + `column` render as a table.
- Settings with `editor: places` (personal «Places», `themis.personal.places`) use `<hx-places-editor>`
  (`places-editor.component.ts`): inline rows name / address / kind (Casa, Lavoro, Altro; one Casa), add/remove,
  each row shows how Hecate resolved it (options from `hecate:/api/gateway/weather/places`). Weather icons (sun,
  cloud-sun, cloud, fog, drizzle, rain, snow, storm, run) are in the shared icon set.
- `<hx-setting>` (`setting-row.component.ts`): label, help, badges *modificato · riavvio necessario · modulo
  offline · al riavvio · personale*, the control and a clock popover with the last changes, *Annulla ultima*,
  *Ripristina predefinito*. Settings whose `depends_on` is not met are greyed out with "Attiva solo con …".
- `<hx-setting-control>` (`setting-control.component.ts`) picks the input by type (toggle, segmented ≤4 short
  options else dropdown, number + unit, model name with suggestions from `options`, 24h time, text, list one per
  line, JSON). An `object` setting with an `editor` hint (`llm_providers`, `llm_chains`, `llm_usecases`: Oracle's
  providers, chains and use cases) also shows the link to the page
  Models (`/p/oracle/models`); the JSON stays editable. Emits only complete values; Themis validates
  and its Italian error goes to a toast.
  Reusable outside the page (chat quick menu, P4).
- `central-settings.store.ts`: loads every setting once (`items` without filters), reloads what Themis answers after every change (toast with *Annulla*) and polls
  `revision` every 15 s while visible, so changes from Telegram, another browser or an approved proposal show up.
  Pending proposals appear as a banner with *Approva / Rifiuta*.

### Personal chat settings (2026-10-10)
- *Personali → Tono / Istruzioni personali* = your profile defaults in Themis (`oracle.chat.*`, every client);
  `SettingsController` proxies them, only *Ragionamento nelle risposte* stays in the WebUI.
- Chat header ⚙ (`<hx-chat-quick-settings>`): tone and instructions for **this conversation** (scope session,
  id chosen by the backend); *Come predefinito* drops the override. Oracle applies them (`client: "webui"`).

### Mode, reasoning display, context gauge (2026-10-11, `docs/work/2026-10-11-chat-mode-context/`)
- Mode, model and level are one button of the writing bar, `<hx-chat-brain>`; the mode (`oracle.chat.mode`) is saved with
  scope session and sent with every message; ChatHub passes `auto|quick|thinking|cot`, anything else as "".
- Steps of an answer (`webui.look.thinking`): `simple` (default) · `steps` · `full`, see «One writing bar» below.
  An empty frame is not a step (docs/work/2026-11-11-empty-reasoning).
- Every menu and panel (`hx-popover`, `hx-menu`) opens beside its button in the browser's top layer (`ui/beside.ts`): under it or
  above it, whole inside the window.
- `<hx-chat-gauge>` in the header: ring with the % of the context window of the provider in use (a dash while the window was not read yet); `<hx-chat-context>` in the side panel with
  provider/model and billing kind, a coloured bar of what the last prompt was made of (instructions, tools of the
  turn, history, your message, tool results, free space) with a legend whose rows add up to the total, where the
  window comes from (read from the local program, declared by the cloud service, or the service's usual value when
  it does not declare it; never set in Hestia since 2026-11-18, so no shortcut), a warning when the prompt is larger than the window, this conversation's tokens (input / cache /
  output, calls, API-equivalent cost for Claude CLI) split per model («stimati» only on the model whose numbers
  are estimated) and *Compatta*. Refreshed when an answer ends or the conversation changes.
- **Shortcuts to settings** (2026-11-12, `docs/work/2026-11-12-context-and-shortcuts/`): one component,
  `<hx-setting-link>` (`ui/setting-link.component.ts`), next to a value that comes from a setting; it opens
  Impostazioni on that setting, scrolled to and highlighted (`/settings?key=<central key>` or
  `?section=<personal section>&row=<row>`; filters and «Advanced» are opened when needed). Used in the context
  popover, the chat mode picker, the chat quick settings; every module page gets one gear (top right, drawn once by
  `plugin-page.component.ts`) that opens that module's settings; modules can call `host.openSetting(key?)`.
  The Ctrl/⌘+K palette finds every setting (central and personal) by name, help or key while you type.

### "Crea con Hestia" drawer (2026-10-04, `features/assistant/`, `services/assistant.service.ts`)

- Right-side assistant panel (full screen ≤720 px), lazy (`@defer` in the shell). Opened by a page with a context packet `AssistantService.open({page, intent, label,
  hints, suggestions, prompt})` — calendar (*Nuovo → Crea con Hestia…*, editor *Chiedi a Hestia*, event details
  *Chiedi a Hestia*), Sviluppo (header, with the selected task), Comandi (header, with the selected command).
- Same Oracle stream (SignalR) and packets as the chat (reasoning, questions, notices), but its own `ChatService`
  instance on channel `assistant` and its own session id. ChatHub runs one stream per connection: the chat that
  sends last owns the events (`SignalRService.claim`), the other one stops its placeholder.
- One tooltip, pinned block, breadcrumb links, solid sidebar button, chat box without hint line, «Talk» next to the mic,
  dictation at the cursor, clickable `hxk-stat` tiles (dossier `docs/work/2026-11-18-real-test-problems` D,
  `DESIGN-SYSTEM.md` §5).
- Chat status and stop (dossier `docs/work/2026-11-18-real-test-problems` A): Oracle `status` frames show under the
  answer being prepared (emoji stripped, dot instead); «Stop» frees the box at once (it does not wait for a frame) and
  `clearMessages` (new conversation, another conversation opened) stops a running answer first.
- The packet goes as `context` (`page=calendar; intent=create; giorno=…; ora=…; tz=…`) → ChatHub appends it to
  the client instructions with "act with the tools; if no tool can do it, propose a Forge task".
- Live refresh: `AssistantService.changed$` fires on `agenda.planned` / `action.done` / `forge.task` /
  subscription notices (from the drawer or the chat) → calendar and Sviluppo reload.

### Calendar view rules (2026-10-04; since 2026-10-19 in Chronos's Agenda plugin, `Hestia-Chronos/ui/src/cal/prefs.ts`)

The page asks Hestia through the plugin host (`host.assistant(...)`), logs come from Chronos
`GET /api/agenda/logs` and edits are sent with `by=user` by the plugin itself.

- **Navigation**: header arrows step by view (tooltip says "Giorno/Settimana/Mese precedente"); mini calendar →
  focuses that day (highlighted in every view; from month view it opens the day view, otherwise nothing visible
  would change); day headers / day numbers open the day.
- **24h only**: `fmt.time` = `HH:mm` regardless of locale; the editor uses kit `hx-date`/`hx-time`/`hx-datetime`
  (never native `datetime-local`, which shows AM/PM on en-US systems).
- **Windows** (Vista → Finestre): *corsia* (default: striped strip at the column edge spanning exactly the hours,
  label "01:00–07:00 …" that sticks to the top while scrolling, faint tint across the column, click = details with a
  plain-language explanation), *banda* (full-width band), *nascoste*.
- **Frequent rules** (≥ N runs/day from the RRULE, default 3): *compatte* (one "Ricorrenti" chip per rule per day,
  popover lists every time with ok/failed), *complete*, *nascoste*. Failed runs are never compacted.
- **Focused view** (default on, Vista popover; "N nascoste" bar with *Mostra tutto*): manual items always; the
  focused day shows everything; frequent rules next 7 days; rare rules next 3 occurrences or 7 days (first
  reached); one-off module items always; past module items only when failed, last 7 days, one per rule
  ("fallito ×N"). All thresholds editable; stored per browser with the other calendar prefs.
- **Create**: split "Nuovo" → *Evento libero* (generic editor) or *Da un modulo…* (wizard: pick a module template
  → fields + when/repeat → review). Templates come from the modules (Chronos `GET /api/agenda/templates`);
  created items are yours (`created_by=user`) and run the module action.
- **Aggiungi rapido** (sidebar, under Nuovo): "domani alle 15 dentista" → Chronos/Oracle parse → editor prefilled
  (you confirm). Failure → editor with the text as title.
- **Log del modulo** (event ⋯ menu): module logs ± 2/5/15/60 min around the occurrence (or its last run); the
  module keeps only its recent lines in memory, so old occurrences may show nothing.
- **Feed ICS (telefono)** (Nuovo menu): subscription URL when `WEBUI_ICS_KEY` is set, else download.
- **Working hours** (Vista: default 9–18 Mon–Fri): outside them the week/day grid is shaded; now line +
  auto-scroll to the current hour.
- Linked items (`parent`) show "Collegata a …" in the details.

### Chat features

- **Oracle questions**: `question` frames (free_text / single_choice / multi_choice / confirm, options as strings or
  `{label, value}`) render as a card above the input; the answer goes back via SignalR `question_answer`.
  `needs_input` frames show the missing fields.
- **Stop / answers during a stream**: SignalR `MaximumParallelInvocationsPerClient = 4` (default 1 queued `cancel`
  and question answers behind the running stream).
- **Leaving never loses the answer** (dossier `docs/work/2026-11-27-chat-turn-survives`): the answer runs in Oracle
  on its own. A dropped connection only stops `ChatHub` reading it; `cancel` («Stop») calls Oracle
  `POST /api/chat/stop`; `detach` (another conversation opened, new chat) stops following without stopping it;
  `attach {session_id}` answers `{type:"live", running, found, user_message, text, turn_id}` and, when running, the
  turn's frames from its start then `stream_done`. On page load the chat draws the current conversation again from
  Archive (each answer with its saved reasoning steps) and attaches; after a SignalR reconnect (or back on the page
  after the connection gave up) during an answer it does the same. The reconnection never gives up (every 30 s), a
  message is sent without waiting for the end of its answer (`SignalRService.post`), and a stream that ends frees only
  itself (dossier `docs/work/2026-12-23-full-review`). The site starts without waiting for Oracle. Oracle heartbeats are not forwarded; no 4-minute
  cap on a stream any more.
- **Upload**: 📎 next to the input (text in the box = instructions for the file).
- **Feedback** 👍/👎 sends `interaction_id` + the prompt/answer pair (`payload.instruction/output`, used by Metis);
  🔄 regenerates the last answer: the page sends the text and the conversation on screen (`retry {message, session_id, mode}`).
- **Command palette**: arguments from the command's `arguments_schema`; `oracle_natural` results are formatted by
  Oracle `/api/format` (like Telegram) and appear in the chat.
- **Answer format**: the WebUI sends its own format contract with every turn (`WebUI:OracleClientInstructions` in
  `appsettings.json`: GitHub-flavoured Markdown, which the chat renders); Oracle carries no format rule.
- **Settings**: tone / custom prompt become Oracle client instructions; *thinking display* is UI-only
  (hidden = no reasoning box, compact = collapsed, detailed = expanded).
- **System notices**: Oracle `notice` packets (memory saved, action done/failed, subscriptions…) render as
  `.hx-notice` pills under the answer (icon + semantic tint, never like chat text) and/or as toasts.
  Settings → *Messaggi di sistema*: where (sotto la risposta · popup · entrambi · solo importanti · nascosti),
  style (compatto · dettagliato), per-group toggles (memoria, azioni, notifiche, altro). Stored per browser
  (`NoticePrefsService`, `webui.look.notices`). Notices arriving after `final` attach to the last answer.

## Esporta e importa (Impostazioni → Dati, dossier `docs/work/2026-10-20-import-export`)

`features/settings/transfer-settings.component.ts` (+ `transfer.api.ts`), deep link `/settings?tab=transfer`. Three
tabs: **Esporta** (tree modules → sections with counts, «Choose» for single items, «Only changes since», «Includi
foto» → downloads `hestia-AAAA-MM-GG.hestia`, gzip JSON via `CompressionStream`), **Importa** (open/drop a file → same
tree, mode Aggiungi/Unisci/Sostituisci globally or per section, «Preview» = dry run with counts and item lists,
«Import» saves a restore point first, then uploads files and imports), **Ripristino** (restore points: Ripristina =
open in Importa with Sostituisci, Elimina). Settings of each module come from Themis and show under that module.
Themis setting `webui.transfer.restore_points` (system, default 5, 1–20).

## Known Constraints

- **Hub registration**: once at startup (after Oracle discovery), then every 60 s (`PeriodicTimer` in `Program.cs`)
  like the Python services; before 2026-10-19 it registered only once, so *Mappa* showed the WebUI offline after
  3 minutes and a Hub restart forgot it (found by the cloud test bench).
- **Document uploads** travel as base64 JSON through Hub (Hub envelopes cannot carry multipart) to Oracle's
  `/api/chat/document/json`, the JSON twin of `/api/chat/document` (a `document` field on `/api/chat` was ignored).
- `HubClient` raises when the routed `status_code` ≥ 400 (target errors used to look like success).
- **OracleStreamService** is transient (managed by `IHttpClientFactory`), not singleton. This means the
  `_oracleReady` flag resets per-resolution but `IsReady` is not critical for the streaming path.
- **NDJSON streaming** depends on Hub correctly adding `\n` delimiters between lines. The `iter_lines()`
  method in Python `requests` strips newlines; Hub's streaming path must re-add them.

## Environment Variables

All documented in `docker-compose.yml`. Key vars:
- `Hestia__HubApiUrl` — Hub endpoint
- `WebUI__SecretKey` — Token signing key (auto-generated; an empty value no longer replaces the random key)
- `WEBUI_ADMIN_SECRET` — optional shared secret for the admin API (set the same value for `telegram`; the tunnel
  script reads it from the environment)
- `WEBUI_PUBLIC_HOST_SUFFIXES` — hosts accepted for public-URL auto-detection (default `.trycloudflare.com`)
- `WEBUI_HTTPS_PORT` — number of the https address as the home sees it (from `HESTIA_HTTPS_PORT`, written by the installer)
- `WebUI__TokenLifetimeHours` — Token expiry (default 72h)
- `WEBUI_ICS_KEY` — optional (≥16 chars): key of the read-only agenda ICS feed for phone calendars
  (`/api/webui/agenda/feed.ics?key=`); empty = feed only with the login token

## Local Development (Windows host, outside Docker)

- `appsettings.json` default `Hestia__HubApiUrl=http://hestia_hub:19001/api` is the **Docker-network** name — it only resolves inside the `hestia_net` network.
- `Properties/launchSettings.json` overrides it with `http://localhost:19001/api` (Hub's published port) so `dotnet run` / VS Code F5 works directly on the Windows host.
- Ollama must be running on the host for Oracle's primary LLM (the Oracle container reaches it via `host.docker.internal:host-gateway`, declared as `extra_hosts` in the compose files).

## Docker

```bash
docker compose -f Hestia-WebUI/docker-compose.yml up --build -d
```

Multi-stage build: Angular (node) → .NET SDK → ASP.NET runtime.
Built Angular app served as static files from `wwwroot/`.

## Devices and access

Page `/devices` (`features/devices`), `DeviceRegistry` + `DeviceAccess` + `DevicesController`, dossier
`docs/work/2026-12-24-app-on-phone-and-tablet`. State in `/app/data/devices.json` (`WEBUI_DEVICES_FILE`), secrets as hashes.

- **Closed or open**: until a first device is recognised the house works as before (open at home, token from outside).
  «Recognise this device» closes it: from then on every device asks once, at home too, and Telegram's old login link no
  longer enters. Sessions opened inside Telegram stay.
- **Entering** (like Google's prompt; 2026-12-31): the new device shows a two-digit number. Yes comes from
  - a recognised device: a window on every open page (`app-device-requests`, pushed as `ReceiveDevices`) or this page;
  - Telegram: the notice carries three numbers and «It is not me». The right one lets it in, a wrong one refuses it. Only
    Hestia's own containers can call `POST /api/devices/answer/{id}` and `/block/{id}` (`InternalNetworkGuard`), and the
    answer carries a word known only to the notice. From outside at most six notices an hour; the pages show them all.
- **Second step**: only with an authenticator linked, and then the NEW device types its code, once (`ask/{id}` answers
  `code` until it is right): asked from outside home, said yes on Telegram, or a blocked device let in again. From then on
  it is remembered. Without an authenticator nothing asks for a code.
- **«Try another way»**: a request nobody answered enters with a recovery code; from outside the six digits alone are
  refused, and five wrong ones close the request without stopping the owner's own check.
- **Every entry is told** («A device entered», with «Block it»). A blocked or removed device loses its open pages at once
  (`OpenPages`, the live connections of ChatHub, also what «Online» in the list comes from).
- **One device, one line** (2026-12-31, dossier `docs/work/2026-12-31-device-access`): every tab of a browser is the same
  device (a tab refused with an old secret takes the one of the other tabs, and never deletes it); only the site's own 401
  (`access: "refused"`) sends to the login page, never a module's; the secret is also in an HttpOnly cookie that opens
  nothing by itself and only gives it back to this site's pages (`POST /devices/back`), on http and https alike. Asking
  again says which device it was (`was`, a hint); who approves picks «a new one» or one of the list (`can_be`, `same`),
  that gains one more secret (at most 8). Two lines can be joined (`{id}/join`). A new device enters the list when it takes
  its secret, not at the approval. A browser never tells a site the computer's hardware address: this is what can be had.
- **The code of Telegram** (`webui_token`) opens nothing once a device is recognised: `generate-token` answers
  `{closed: true}` and the bot sends the link that opens the app.
- **Who is who**: the site keeps a random secret of its own (`d.<id>.<secret>`, stored as a hash); the app at the fixed
  https address signs every request with a key that never leaves the device (ECDSA P-256; time and one-use number inside,
  so a copied request is refused). Chat over WebSocket enters with a one-use ticket of 60 seconds.
- **Authenticator**: TOTP of six digits, checked here, no service; 8 recovery codes shown once. A code works once; five
  wrong ones stop the check for five minutes. The QR code is drawn by `core/qr.ts`.
- **Lost device**: blocked at once; with it, if asked, Telegram stops (`/api/access`) and the way from outside closes.

## Safe address (2027-01-01, dossier `docs/work/2027-01-01-everything-from-the-page` §3.1)
- A browser gives the microphone only to https or `localhost`. The same Kestrel serves the site on http (19015) and https
  (19443 in the container; outside `HESTIA_HTTPS_PORT`, 443 when the installer found it free). Never a proxy in front at home:
  `LocalAccess` and `DeviceAccess` need the real address of the connection.
- `Services/HomeCertificate.cs`: Hestia's own authority in `/app/data/https` (`root.pem`, `root.key`, made once, limited to
  home names and private networks), one certificate per name; addresses by number are learnt from the http visits
  (`addresses.json`). An authority already there, put by the installer from a hand-made `hestia_https`, is used as it is.
  Any failure = http only.
- `GET /api/webui/secure` and `/secure/file` (open, only at home) + page `/secure` with the steps of each system. `core/secure-address.ts`:
  on http the site tries the safe address once per visit and moves there when this browser trusts it; every microphone goes
  through `microphone()`, which leads to `/secure` instead of failing in silence.
- `GET /api/webui/phone/<key>?home=yes|no` (or `app`, `title`, `text`): what the phone tells, handed to Hecate with the key, which opens nothing else.
- While the installer still downloads modules, `layout/arriving.component.ts` (site and guided setup) says how many are here (`GET /api/webui/setup/arriving`).

## Security

- Single-user, single-active-token policy
- Token: 256-bit random, validated constant-time
- CSP on all responses; framing allowed only to Telegram Web/Desktop (`frame-ancestors`, Mini App) instead of
  `X-Frame-Options: DENY`
- Mini App sessions (`TokenManager.IssueMiniAppSession`): in memory, 12 h, issued only after Telegram verified the
  signed initData; revoking the main token ends them. The frontend reads `#tgWebAppData` once at start
  (`AuthService`) and logs in by itself when the server asks for a token
- Public URL: set explicitly by `cloudflare-tunnel.bat` (wins); Host-header auto-detection only for real
  Cloudflare traffic (`Cf-Connecting-Ip`) on allowed suffixes — an arbitrary Host could redirect the login
  link (and the token) to another domain
- Internal calls (`/api/webui/admin/*`, `/api/notify`, `/api/settings/*`, `/api/ai/mcp`) answer only to Hestia's own
  containers (`LocalAccess.IsInside`: same Docker network, not its gateway), never to the home network
- Admin API guarded (see Endpoints); Telegram mints tokens only through it (no local fallback, no token in Archive memory)
- Rate limiting TBD
- Token state = SHA-256(token + salt) with its own persisted salt in `/app/data/token_state.json`
  (`hestia_webui_data` volume, `WEBUI_TOKEN_STATE_FILE`): survives restarts. The salt used to be
  `WebUI:SecretKey`, random per start → every restart invalidated the token. Nothing is written to Archive
  memory any more (the clear token was readable by Oracle's memory tools).
- `TokenAuthMiddleware` protects `/api/webui/*` (header `X-Access-Token` or `?token=`; path compared
  lowercase, routing is case-insensitive); exempt: login, `auth/access`, `/api/webui/admin/*`
  (guarded by `AdminGuard`), `/health`, static files, `/hubs/chat` (auth in the hub).
- **MCP door** `POST /mcp` (2026-10-18, `McpDoorController`): outside `/api/webui/`, so neither the WebUI token
  nor local access applies; it needs `Authorization: Bearer <access token>` always (also at home) and Hestia-MCP
  checks it (401 / 403 / 429). Only the header and the JSON body are forwarded (max 1 MB). The WebUI's own module
  MCP moved to `/api/ai/mcp` to free the path. Its 401 says `WWW-Authenticate: Bearer resource_metadata="…"`.
- **OAuth door** (2026-10-19, `OAuthDoorController`): `/.well-known/oauth-*` and `/oauth/*` are public too, but never
  issue anything by themselves: a code exists only after **Consenti** on the consent card (Accessi AI, behind the
  login, which now returns to the page it came from via `returnUrl`, same-origin paths only).
  `X-Hestia-Public-Base` is sent only for a tunnel host (`IsPublicHost`) or one of the home network (`LocalAccess.IsHomeHost`: private address, `hestia.local`…), so a forged Host cannot put
  another domain in the OAuth metadata.
- **Local access without token** (`Services/LocalAccess.cs`, SPEC `docs/work/2026-10-11-webui-local-access`):
  the middleware and the hub skip the token only when ALL hold — Themis `webui.auth.local_without_token`
  on (default; the assistant cannot propose it), no Cloudflare/proxy header (`Cf-Connecting-Ip`, `Cf-Ray`,
  `Cdn-Loop`, `Cf-Warp-Tag-Id`, `X-Forwarded-*`, `X-Real-Ip`, `Forwarded`…), Host not under
  `WEBUI_PUBLIC_HOST_SUFFIXES` nor the public URL host, TCP peer loopback/private. Cloudflare always adds its
  headers and a client cannot remove them, so only their absence opens: a forged header only adds the token.
  No forwarded-headers middleware runs, so the peer address is the real socket. **Never port-forward 19015
  on the router** (Docker Desktop shows every published-port client as a private gateway address): outside
  access goes through the tunnel only. The Angular app asks `GET /api/webui/auth/access` at start: local →
  no login page and no "Esci" button.
- WebUI declares its own Themis settings (`Services/WebUISettings.cs`, the .NET counterpart of
  `hestia_common.settings_client`): register via Hub at start (retry 60 s, re-assert hourly), live reload.

## Assistant presence

Backend: `PresencePinger` (60 s debounce) pings Chronos on authenticated non-GET `/api/webui/*` actions (setting `chronos.presence.count_ui_actions`); chat messages travel on the SignalR socket, so they count through Oracle, which pings presence for every chat that carries `client` (the WebUI sends `client="webui"`); `PresenceController` exposes `GET /api/webui/presence`, `GET /api/webui/presence/history`, `POST`/`DELETE /api/webui/presence/dnd`. Frontend: presence badge in the shell sidebar (polled every 60 s and on tab focus) with a popover: state and its plain explanation, last interaction, activities, tab «What changes» (effects in plain words), tab «History» (last 15 state changes with the reason), Non disturbare on/off with what it does, link to Impostazioni. The popover is `position: fixed` (computed from the badge) because the sidebar clips its overflow; Esc or a window resize closes it.

**Oracle offline** (SPEC `docs/work/2026-10-19-oracle-offline`): `OracleStreamService` yields `oracle_unavailable`
when the Hub answers 404/502/503/504 or is unreachable before the stream starts; `ChatHub` queues the Chat-page message
in Archive (`ChatQueueService`, client `webui`, with mode/model/instructions in `meta`) and sends `queued` (bubble
«🕒 In coda»). `POST /api/chat-queue/drain` (internal network only, capability `chat_queue_drain`, called by Chronos
when Oracle is back) and startup replay the queue server-side (no browser needed; Oracle saves the history) and
push `queued_answer` to every tab, which replaces the bubble. The Chat page shows a strip «⏳ Unavailable» while
the presence effect `chat.reply` is `queued`; the badge popover lists the overlay. The «Create with Hestia» drawer does
not queue (it answers «riprova appena torna»). A message Archive gives up on (`failed` after 5 drains) becomes one
Hermes notice for the owner with its text (key `chat_queue.failed.webui.<id>`), never a silent loss (core review
2026-11-27 §4.2). The strip goes away as soon as an answer arrives (`PresenceService.answered`): the presence follows minutes later. A queued answer becomes HTML like one read back (`answerHtml`) and the gauge is read again (`lateAnswers`).

**Writing while the answer runs** (dossier `docs/work/2026-11-18-real-test-problems` B): Enter while an answer
streams puts the text in a «waiting» list above the box (`ChatService.waiting`); when the stream ends
(`stream_done`, not after «Stop») the waiting texts go as one next message, in order. Each one has «Aggiungi ora»:
`ChatHub` type `steer` → Oracle `POST /api/chat/steer`; the answer takes it at its next step (signal
`chat.steer_taken` → the text becomes the owner's bubble above the answer), `{type:"steer", accepted:false}` = it
stays waiting. «Stop» puts the waiting texts back in the box. Edit / remove each one.

**«/» commands** (`features/chat/chat-commands.component.ts`): a box starting with «/» lists the tools the WebUI can
run (Hestia-MCP `GET /api/mcp/ui/tools`, same list and rules as the Comandi page), filtered while typing; arrows,
Tab/Enter, Esc. A tool without arguments runs at once, one with arguments shows its fields (enums as choices,
required marked); writes ask confirmation. The result (`/api/mcp/ui/tools/call`, worded by `tools/format` when the
tool answers in natural language) goes in the conversation as «/Title» + answer.

**v3** (same SPEC): the drain sends all the queued messages of one chat to Oracle in one turn (`queued`), the
assistant decides how to answer (each, merged, or asks); `queued_answer` carries `queue_ids` and the reply goes under
the last bubble. Questions of the assistant (`question` frames with `ask_…` ids, also during a drain) are drawn by
`hx-question-card` (Chat page and «Create with Hestia» drawer): confirm, single choice, multiple choice (toggles +
«Send»), «Other…», free text, «Skip». `ChatHub` answers via Oracle `question-answer` and sends `resume`, which the
page sends as the next message. After a reload the page asks `/api/webui/chat/pending` and shows again the hourglass
bubbles of queued messages and the open question. «Limited» shows as a presence overlay (icon `battery-low`).

## Icons, not emoji

SPEC `docs/work/2026-10-20-icons-in-clients`. The WebUI and plugins draw `<hx-icon>` / `<hxk-icon>` (one shared set) with a
`tone` colour, never emoji. Presence popover: the `icon` + `tone` of the top overlay, else of the base state. Chat:
`ChatMessage.icon` (paperclip = file, zap = command) and `error` (alert icon, danger). Toasts and the Hermes inbox hide the
emoji that module texts carry for Telegram (`noEmoji`). Favicon `/icon.svg`.

## Guided setup «Welcome» (dossier `docs/work/2026-10-30-one-click-setup`)

`/setup` (`features/setup/`; the old `/welcome` redirects there) is a full-screen page outside the shell, one
question per screen: Inizio → **Models** → models ready → **Ascolto → Voce** → Telegram → Backup →
calendar, mail and Garmin → outside home → «All set». Layout (round 7): one centred column; a bar on top with
the step («3/11 Memoria», with the number of downloads running) that opens a drop-down with every step (a row jumps
back) and the downloads (every module's, with progress and time left, `/api/webui/downloads`), and «I finish after»;
a thin progress line; the buttons (Indietro · Più tardi · Avanti) in a footer always visible. One short line under
each title, nothing about modules or features outside the setup. **Models** (2026-12-25) is the page Models of Oracle's
plugin itself (`<hx-plugin-outlet element="oracle-models">`, `ctx.params.place` = `setup`): services first, each with settings and a cross, then
the list of each job, memory included, with arrows and cross always in sight (only «Add a model» opens); connecting a service fills the lists by itself, every change is saved there, and «Next»
(`brain/apply`) goes on only when somebody can answer. **Ascolto** and **Voce** (2027-01-01) are
Echo's `<echo-models>` mounted the same way (`only` = `listen` | `voice`): the same services, lists and windows as Models. Ascolto and Voce are not among the steps when
`voice_available` is false (Hephaestus: a «central» home installed up to 1.1.1 has no voice).
«The models are ready» shows the assistant's first message, written
with the models just chosen (`brain/hello`, «Written with <model>»), drawn by the chat's own `hx-assistant-text`
(`features/chat/assistant-text.component.ts`: prose, answer blocks, typing dots, caret), so it looks like the chat; when the local model is still downloading it
writes again once the download is over. Every sound goes
through the site's one player (`VoiceService.play`), so a new try stops the one playing. «Conferma» on Voce queues the downloads (`voice/apply`)
and marks the step done, also when the setup is opened again. The «I tuoi servizi» screen mounts `<hx-connections place="setup">`, the same list as the
Connections page (every module's services, every service the same card):
Google connects by hand there (OAuth client with a short guide, «Link Google», pasted address as fallback).
«Outside home»: one line on what it is, «Active» right there, the steps while it starts, then the address with «Open»
and «Copy», a warning with «Try again» when no address comes in 90 s. «All set»: each choice as a row that goes
back to it. `setupGuard`
redirects only when Hestia itself is opened (home), so a link opened from the setup in another tab (Download,
Connections) opens that page. The Hub client has no
global timeout (the old 30 s cap cut the 180 s setup calls, e.g. saving a key while the module restarts); each call
sets its own, and the setup re-reads the state when an answer is lost. «From outside home» starts in the background
(phases: image download, shown in Download as «Program», then address). Recommended answer
preselected, «Later» on the optional screens, the current screen remembered in the browser. `setupGuard` opens it once per browser session while
the setup is not completed (Hestia not answering → straight in); the Home shows a «To finish» card for the steps left
for later. Backend: `SetupController` forwards only the screens' paths of `/api/webui/setup/*` to Hephaestus
`/api/setup/*` through the Hub (`telegram/claim` is the bot's, never forwarded); usual WebUI access rules (home
network, or token).

## Computers and phones (`/computers`, dossier `docs/work/2027-01-01-everything-from-the-page` §3.3)

`features/computers/`: two groups, who helps the assistant (linked computers, what each lends, on / starting / off, unlink, its
graphics card for the local models, «You are using it» for the one linked from this browser) and where she is opened (recognised
devices, the address from outside home). `/computers/link`: which computer, what it lends, then the file or the code, then
«linked». `/link` = the same for the other computer, without access: it writes the code and downloads the file.
`GET /api/webui/link/file?code=&what=sites|all&lang=` (`LinkController`, open, only at home) makes `Hestia.cmd`; the parts shared with the
file of the safe address are in `Services/WindowsFile.cs`. Data: `GET /api/webui/setup/machines`, `pair`, `revoke`, `brain`, and `/api/webui/devices`.
The old `/machines` leads here; `/connection` (this device's own way to the assistant, QR of the app) is opened from the button of the phone.
«From outside home»: *Turn on* (asks first) / *Turn off* the Cloudflare quick tunnel (`GET|POST /api/webui/setup/tunnel`,
also the setup screen `away`). `PublicUrlService` reads the tunnel's address from `http://hestia_tunnel:20241/quicktunnel`
at most once a minute in the background (never blocking a request; a manual URL wins; the address is forgotten when
the tunnel is off), so the login links follow it; requests to that host always need the token.

## Aggiornamenti page (`/updates`, dossier `docs/work/2026-10-30-one-click-setup` §4.4)

`features/updates/` (button «Updates» in Sistema): installed version and channel (link to the setting), the new
version with what's new, «Install» (asks first), the running step every 3 s, history, «Torna alla versione di
prima». Backend: `SetupController` whitelist `GET update`, `POST update/check|apply|back` (180 s; → Hephaestus).
The intermediate builds (`vX.Y.1`, `.2` …) come here like any version. The page never names the programs underneath. The waiting circle (`hx-spinner`, and the one in buttons) never shrinks beside a long text.

## Download page (`/download`, dossier `docs/work/2026-10-30-one-click-setup` §4.3)

`features/downloads/` (kept in git by a `!` line in `.gitignore`, whose generic `downloads/` rule would hide it; button «Download» in Sistema): every download of every module with the `downloads`
capability (Oracle's models, Echo's voices), progress, speed, time left; Pausa · Riprendi · Riprova · Annulla ·
Elimina (to free space, asks first); «Download the voices» (→ Echo `/api/voice/models/prefetch`). Polls every 2 s while
something moves, every 10 s otherwise. Backend `DownloadsController`: `GET /api/webui/downloads` (asks each module
through the Hub; one not answering is listed as offline, never named to the user) and `POST
/api/webui/downloads/{module}/{op}` with body `{id}` (ids carry «:»).

### Sidebar with one rule, conversations, bubble, microphone, dividers (2026-11-13, dossier `docs/work/2026-11-13-sidebar-and-chat`)

Replaces what the 2026-10-29 section says about the sidebar's top and the «System» entry.

- **Sidebar** (`layout/shell.component.ts`): top = logo, bell with the unread notifications (→ Notifiche), collapse,
  then **Chat** and **Cerca**. Sections, all foldable: *Generale* (Home, Scopri) · *Fissati* · *Conversazioni* ·
  *Dashboard* · *Moduli* · **Sistema** (Panoramica = `/system`, the system modules' pages, Aggiornamenti, Macchine,
  Download). A module with sub-pages folds too (`webui.sidebar.collapsed`, key `m:<entry id>`). The page on screen is
  marked with its parent, a folded section or module opens by itself around it, and `Sezione › Modulo › Pagina` is
  written above pages of Fissati, Dashboard, Moduli and Sistema. On phones the menu button shows the unread count.
- **Conversations**: «…» on each one in the sidebar (rename in place, pin, delete after a confirmation) and the same
  in «History»; `ChatsService.remove` → Oracle `DELETE /api/ui/chats/{id}`. Deleting the one on screen starts a new one.
- **Bubble** (`layout/quick-bubble.component.ts`), bottom right of every page except Chat: one press opens the small chat
  (Ctrl+J), no menu; «Talk» is in its bar (Ctrl+Shift+Space from anywhere). They are no longer sidebar entries.
- **Chat**: one microphone, always visible (tap = dictation into the box, hold = voice message, release sends, slide
  left cancels; keyboard = dictation). «Ascolta» shows a spinner while the voice is prepared and, when there is no
  sound, the reason with «Open Voice» (`VoiceService.failed`, `listenError`). Wavy dividers (`.hx-divider`) for a new
  day (Oggi, Ieri, «mer 5 nov») and for another model answering (`final.model`, kept with the message).
- **Download**: «Download the voices» moved to the Voce page as «Prepare the voice now»; the page is listed in Sistema.

## Owner's language (2026-11-15, dossier `docs/work/2026-11-14-english-backend`)

Every fixed text of the shell and of the plugins follows «Language» (`themis.personal.language`). `index.html` loads
`/api/webui/i18n.js` (public, no-store: `I18nController` → Hub → Themis `/api/settings/i18n`) before any bundle; it sets
`globalThis.__hestiaI18n = {language, messages}`. Code: `tr('Text', ...args)` (`core/i18n.ts`, `{0}` placeholders),
templates `{{ 'Text' | tr }}` / `[title]="'Text' | tr"` (`TrPipe`); plugins `tr` of `@hestia/webui-sdk`. The English
text is the key of `Hestia-Shared/hestia_common/locales/<lang>/messages.json` (2026-11-16: source flipped to
English); missing → the English source. Dates and numbers use `locale()` (`it-IT` | `en-GB`), never a literal.
The HTTP interceptor localizes API payloads (labels declared in English by the modules); the plugins' `host.api`
(fetch) and the notifications pushed over SignalR are localized too (dossier `2026-11-18-real-test-problems` C: raw
`alt::` keys were showing). Themis unreachable →
English texts, never an error page. Saving «Lingua» (`CentralSettingsApi.set/reset/undo`) reloads the
page once. «Lingua» offers Italian and English (`LANGUAGES` in `identity.service.ts`, names never translated); the
standard for texts is `docs/LANGUAGES.md`. `TokenAuthMiddleware` lets GET `/api/webui/i18n` and `/api/webui/i18n.js` through (the login page needs
them; no personal data).

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.
The catalog also brings `assistant` and `gender` (dossier `docs/work/2026-11-16-name-everywhere`): `tr` fills
`{assistant}` and `{g:lei|lui}` («Create with {assistant}»), and so do the SDK `tr` of the plugins and the plugin
manifests (`plugins.service.ts` `namedCatalog`: titles, labels, help, descriptions). Saving the assistant's name or
she/he reloads the page (`followIdentity`), except during the setup.

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): the site calls itself with the assistant's chosen name: route titles (`assistantName()`), the tab (`i18n.js` sets `document.title`), the installed app (`GET /api/webui/manifest.webmanifest`, public, built from the catalog; the static manifest is gone), login, sidebar, setup brand and command palette. The chat greeting adds how the owner asked to be called (read from the settings, never from the public catalog).

## Module agents (Oracle operating mode «agents», 2026-11-17)
The `agent` frame passes through `ChatHub` (`OracleEvent` fields `agent_id`, `module`, `label`, `task`, `summary`, `ok`, `ms`, final `operating_mode`) and `chat.service.ts` shows it as steps of the reasoning block: «<job> al lavoro: <task>», each tool result, «<job>: fatto». Dossier `docs/work/2026-11-06-modules-as-agents`.

**2026-11-19 (unified connections, dossier `docs/work/2026-11-19-unified-connections`)**: page **Connections**
(`/connections`, `features/connections/`, sidebar *Sistema* entry and Ctrl+K) shows every module's linkable services
(`connection` contributions of the catalog, `hestia_common.connections`) in one list grouped Accounts / Devices /
Home services, with search past 6 and a «Test» button on each card. `<hx-connections>` creates the SDK element
`<hxk-connections>` with one host per module (its own `api_prefix` through the plugin proxy), also used by the
guided setup. `?open=<module>.<id>` opens one card: Ctrl+K lists every connection (searched by what it does and its
keywords), a plugin calls `host.openConnection(id, start?)` (`&start=1`: the sign-in begins at once, once), and a setting declared with `editor="connection:<module>.<id>"`
shows its value with «Edit in Connections» instead of a field. `/p/hecate/devices` redirects to `/connections`
(Hecate's old «Dispositivi» page is gone). `PluginCatalog.Types` includes `connection`.

**2026-11-27 (dossier `docs/work/2026-11-27-connections-leftovers`)**: a plugin's `host.openConnection(id)` also takes
`<module>.<id>` to open another module's card (the AI accesses page opens `hecate.external_mcp`).

### Page pattern (2026-11-28)

Every plugin page opens with the SDK `hxk-page-head` (title, one line, one primary action, «Ask» on the page) and shows `hxk-empty` when there is nothing yet (DESIGN-SYSTEM §9). The assistant drawer examples never name modules. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Real test fixes (2026-11-28)

- «Search everything» box at the top of the side panel (opens the Ctrl+K box).
- The characters have a strip the shell keeps free at the bottom (`main.with-mascot`): their ground, never over a control.
- `host.api` errors are sentences for people (403 «Not allowed», 502/503/504 «Not available right now», 5xx the cause, 4xx the module's detail, no network «You are offline»).
- Settings: an object setting with its own editor (`llm_*`) shows only the link to it, no JSON.
- The chat queued notice has no emoji and is translated also right after a restart (`Texts` waits up to 3 s for the catalog). Dossier `docs/work/2026-11-28-real-test-webui-fixes`.

**2026-12-22 (dossier `docs/work/2026-12-22-connections-review`)**: `/setup?step=<screen>` opens the guided setup on one step (used by the backup page for the passphrase).

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
- **Settings**: a value changes on screen at once and a slower list that arrives later never puts the old one back
  (`central-settings.store.ts`, `writes`): a quick second tap used to be lost. A link to a chapter stays on it while the
  page above finishes loading.
- **Toasts**: at most three, no duplicates, above the tab bar on the phone.
- **Buttons with only an icon** get their name (tooltip and screen readers) from the icon (`kit/basics.ts`).
- **Choices**: the site translates labels, never the codes it sends back.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

- Quick actions: a chip already marked says so and offers to take it back; Enter or space on its star or its ⋯ press that button only.
- A page of the user is arranged also without dragging: «Move earlier» and «Move later» on every widget (touch and keyboard); a new page opens
  the catalog of widgets at once.
- Settings: the technical key is shown only at the technical level; only one of «Settings» and «Technical settings» is highlighted.
- The menu closed on the phone is out of the reach of the keyboard and of screen readers; the names under the icons of the bar are never cut.
- An answer that fails on the road (module restarting, Hub not reachable) is said in words («Not available right now»): `CentralSettingsController`,
  `HubClient.RouteRawAsync`, `ChatHub` and the calendar export used to pass the English message of the HTTP library.

**2026-12-22 (Calendar, dossier `docs/work/2026-12-22-pages-redesign` §3.3)**: `layout/side-sections.component.ts` draws what a page lists in the side bar (`host.side`), in Spaces and in Agenda: entries, ticks to show or hide (`checked`, `color`, `run`), a small month (`month`). Token `--surface-float` = the theme's surface without transparency, for dialogs, menus and tips.

**2026-12-22 (Assistant, same dossier §3.4)**: a seat may ask for a bigger figure (`data-zoom`); a search hit `module:page` opens a page of another module.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the answer sent with a 👍/👎 is turned into plain words by the browser's parser (`textOnly`).

**Log lines** (2026-12-23, `docs/work/2026-12-23-github-notices`): a value that came from a request is written in the log
with `Services/LogText.Line`, which keeps it on one line. The kind and the client of a new device too (2026-12-25).

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): at startup the queued messages that a stopped run left half way are taken again at once. In the talk by voice a piece lost on the way sends the whole recording at the end, and an answer that cannot be spoken gives the turn back to the person. `GET /api/webui/settings` is a 503 when the settings cannot be read (it used to answer with defaults, and the next save wiped the instructions); after a save `settings` is null when it cannot be read again. An answer to a question carries its conversation. «Undo» of a quick action undoes the day it was marked for. The box of «Search everything» reads numbers as the language writes them. Pages follow the answer with one `FollowScroll`; copying works without https. The door for tools on this PC checks where the page comes from. The search box names the areas that did not answer («Missing here…») instead of a plain «Nothing found»; the packet of the page carries the local hour; the restore point before an import holds every record.

**Phone app** (`phone-app/`, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`, steps D and E): published by
`.github/workflows/phone-app.yml` on GitHub Pages (`https://saibboriginal.github.io/Hestia/`), one fixed https address, only a
door and never data. The pages are those of the installed Hestia:
- `connect.js` (`index.html`): the first connection, once, on the home wifi (`?connect` opens it again: address, start over).
- `hestia.js`, before the pages: finds Hestia (home `http://hestia.local:19015` and her address as a number first, because many
  phones do not find `.local` names, then the way from outside), asks her to
  prove who she is at that address (`GET /api/webui/app/about?ask=`, signed with her key, learned the first time and never
  changed), signs every request with the key of the device, downloads the site's files (`GET /api/webui/app/files`, signed list,
  each file checked) into the cache `hestia-site-<version>`; a new version is taken in the background and used at the next opening.
- `sw.js`: serves those pages, also without network; what they ask of Hestia goes back to the page (`postMessage`) because a
  worker cannot reach the home network; texts, catalog and settings answer with the last copy after 0.4 s; pictures of the modules that
  declare `offline` are kept (300 MB, the oldest leave first, read again once a day); notifications.
- `store.js`: key, addresses, Hestia's public key (IndexedDB `hestia-app`). Texts: `locales/<lang>.json`.
- `google.html` + `google.js`: where Google sends the browser after the consent (Hecate `RETURN_PAGE`); it brings the owner
  back to the site they were using, `/connections?open=hecate.google&back=…` (dossier `2026-12-24-real-test-fixes`).
- In the frontend `core/phone-app.ts` (`phoneApp`, `null` on the plain site): entering, chat socket (one-use ticket), place.
  A path of the page is read with `pagePath()`, never `location.pathname`.

**«Connect me»** (`/connection`, link in the bar when nobody answers): looks at home and at the last address outside, then
opens the bot (`t.me/<bot>?start=connect`). There, or with «connect me» written in the chat, `POST /api/webui/admin/connect`
opens the tunnel (`WayFromOutside`), and the signed address reaches the app by push (`POST /api/push/send` of Hermes) and by the
button in the answer. From home «Get ready» opens it before going out (`POST /api/webui/app/way`). An address with another
signature is ignored. Try it: `tools/cloud_test/flows_devices.py`.
- `GET /connect` (open) leads to the app already pointing here: the way from outside, signed, and the home address as a number
  only to who asks from home. It is the link to give for a phone or tablet (`app_link` of the tool `away_status`), and what the
  button of the page opens.
- **The address changes at every start of the tunnel** (a restart of the computer is enough): `WayFromOutside.FollowAsync`, with the
  keepalive to the Hub, notices it and pushes the new one to the devices, only when an app is among them; the last told is in
  `/app/data/way.txt` (`WEBUI_WAY_FILE`). Without notifications the app learns it at home, or with «Connect me».

## Copy on the device and queue (2026-12-24)

Dossier `docs/work/2026-12-24-app-on-phone-and-tablet`, step C. Everything passes from `PluginsService.call()`:

- **Read**: a module that declares `offline` (see `hestia-shared.md`, `on_device`) has its last answers kept in IndexedDB
  `hestia.copy` (`core/local-copy.ts`). The live answer has 150 ms: after that the page opens with the copy and gets the
  `refresh` event when the real one differs. Fields in `hide` and sums of money in texts are removed **before** writing;
  a module without the declaration (expenses, costs, mail, bank) leaves nothing. Over 500 MB the least used goes first.
- **Write**: without network, a call listed in `writes` waits in `hestia.outbox` (`core/outbox.ts`) and the page gets
  `{status: 202, ok: false}`: it closes its form as if done. A write with a price in it is never kept. It leaves in order
  when Hestia answers again, with `X-Hestia-Op` (its name: `Services/DoneOnce.cs` does it once, names kept 90 days in
  `/app/data/done.json`) and `X-Hestia-At` (the moment of the tap). One refused is told to the owner, not retried.
  The same mark repeated within two minutes is one, unless another on the same address came between (ticked, taken back,
  ticked again). `host.waiting()` gives them to the page, which draws them as done.
- **Always here** (`PluginsService.prepare()`, since 2026-12-31 on the site too): while connected, at most every half hour, it
  takes the bundles of the modules and the addresses in `ready`, one at a time, also for tomorrow. The month calendar of today
  is among them; other months stay only once opened; the details of a single item (a garment, a house) are taken from the lists (`each`, below). The assistant's
  inner pages and the technical checks (agenda runs and rules, deliveries) are not taken.
- A copy of yesterday never says «done»: tiles of the home without numbers, the day's path not shown. The language file is
  not replaced by the English one when the settings do not answer for a moment.
- `services/connection.service.ts` knows whether Hestia answers (`/health`); the rail shows «offline» and how many
  things wait. Logout clears copy and queue.

### The owner's look on every device (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
`OwnerPrefsService` (`core/prefs/`) keeps theme, style, characters, reasoning, notices and home in Themis under one prefix, `webui.look.*`
(declared in `WebUISettings.cs`). The browser holds only a copy to draw at once; a change made without network leaves later. What an older
browser had saved is taken once.

**2026-12-25** (dossier `docs/work/2026-12-25-from-zero-and-power-cut`): State files (`TokenManager`, `DeviceRegistry`, `DoneOnce`) go through `SafeFile`. Setup: free voice services carry «Free», other programs for models are shown only when none is found.

**2026-12-25** (dossier `docs/work/2026-12-24-clear-model-choice`): `<hx-toast-host>` and `<hx-dialog-host>` live in the root of the app (`app.component.ts`), so messages and questions show also outside the shell (guided setup, sign-in).

**2026-12-31** (dossier `docs/work/2026-12-31-all-listing-data`, v3.0): the places editor of the settings keeps the emoji a place got on the map of the houses (`icon`).

## Without network, causes, secrets (2026-12-31, dossier `docs/work/2026-12-31-faults-of-1-2-0`)

- **Everything ahead, on the site too**: `PluginsService.prepare()` no longer runs only in the phone app. It takes the bundles, the addresses
  in `ready`, then what opens from the rows of the lists (`each`, four at a time: only what is missing, changed or older than a day), then the
  pictures, at home or on Wi-Fi. A browser on a plain `http://` address has no service worker: it keeps the data of the pages, not the site itself; the app and
  the outside address keep both.
- **Missing is not empty**: `features/plugins/page-facts.ts` counts what a page could not read. The frame says «You are offline, I have no copy of
  this here yet» when nothing arrived and shows the date of the copy when it is one; `hxk-empty` changes its words when a part is missing.
- **Why, in words**: `core/why.ts` (`why`, `whyNot`, `comesBack`), used by `apiError` and by `host.api`: the sentence of the module when it
  gives a `problem`, otherwise off, slow or broken. A page read while a part is starting asks again by itself (4, 8, 16… 60 s) and says so.
- **Downloads**: one line everywhere (`core/progress.ts`: size in kB, MB or GB, percent, speed, time left, «Stopped» with its reason) and «Try again» beside it.
- **Secrets**: `<hx-secret>` (`ui/secret.component.ts`) for every token, key and password: login, guided setup, backup, Telegram.
- **The chat in a module's page**: `features/chat/page-chat.component.ts` (`hx-page-chat`) is the same chat and write box with a
  conversation of its own; a module asks for it with `host.chat` (`features/plugins/plugins.service.ts`). It writes with the one writing bar below.

### One writing bar, steps to open, things under the answer, voice on the whole page (2027-01-01, dossier `docs/work/2027-01-01-usable-chat`)
- **`<hx-write-bar [hint] [session] [context] [(text)] [(mode)] (sent)>`** (`features/chat/write-bar.component.ts`): the ONE place to write
  on every page (Chat, Home and day box, mini chat, the chat inside a page). Attach (computer: photos, files, drag, paste;
  phone: camera, photos, files; chips with preview, `attach.ts`, at most 50 MB each), model and level, dictation, voice message, «Talk», send.
- **Model and level** `<hx-chat-brain>`: `GET /api/webui/chat/models?session_id=` (→ Oracle). The pick goes first in the list of that
  conversation (`PUT /api/webui/central-settings/oracle.chat.model|thinking`, scope session; `session_id` in the body for the conversation of a page).
- **Dictation** (`services/dictation.ts`): inside the bar, the text while he speaks above, wave and time in place of the buttons, X,
  ✓ and Send. Then `POST /api/webui/chat/dictation` puts it in order; «Give me my words back» undoes it.
- **Steps** (`thinking-steps.component.ts`, `hx-step-list`): three levels. *Simple* one line to open; *With the steps* the list, each one
  opens; *Everything* all open, with what was asked, what came back and the reasoning. The small button opens the same at the
  **side** (`chat-side.component.ts`; a sheet from below on the phone) with what was found, the context and the options of the conversation.
- **Things found or made** (`things.component.ts`): a button with preview under the answer; it opens them at the side, and from there the
  page where they live (`display` `open`, resolved by `plugins.matchPage`).
- **Talk** (`layout/voice-stage.component.ts`, `layout/voice-light.ts`): WebGL2 light that follows who is speaking, and the assistant's figure
  (`public/voice/assistant*.webp`) when that character is on the site; another character or none = the light alone. Words big
  while they are said, «Write», «Show» (a photo), microphone, close; «Keep it small» leaves a pill and the pages stay usable.
  Without WebGL a plain background; with reduced motion nothing moves by itself.
- The figure is the drawing of `tools/mascot_art/drawings/woman.webp` at twice the size, enlarged once with Real-ESRGAN (anime 6B);
  the site holds only the result, nothing is installed.

**Removals once** (2027-01-01): a double press on a remove button of any module's page sends one `DELETE`: the same address asked again while
the first is going gets its answer (`PluginsService.once`).

### The assistant's button and the page attached (2027-01-01, dossier `docs/work/2027-01-01-chat-from-this-page`)
- The button (bubble or her figure) opens the small chat on a new conversation with **the page he sees already attached**, a chip
  in the writing bar like a file (`features/chat/page-chip.component.ts`). Its X takes it off: a conversation from nothing; «Attach» →
  «This page» puts it back. On another page it is attached again. «Talk» has the same chip.
- Pressed again on the same page, or while an answer or a question is open, the conversation goes on; changing page with the chat
  open keeps the conversation and changes the chip. «Go on with «…»» brings back the one before.
- `services/chat-door.service.ts` knows all of this. What is open on a page comes from `PluginsService.here` (SDK `host.here(about, hints)`,
  or `hxk-say` with `.hints` and `about`); a page that says nothing is attached with its title, address and parameters.
- `ChatHub`: a `context` with `intent=ask` is told as «the owner is looking at this page», the others as «Create panel».

**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`): icon `pill` in both icon sets; the SDK has `bought()` (shops and price history).

**2027-01-01** (dossier `docs/work/2027-01-01-mail-and-expenses`): `data-perch="read"` marks a text being read: no character stands, walks or waits in front of it, and the assistant's figure waits where the page has nothing (`world.ts`, `freeSpot`). Icons `archive`, `mail-open`, `pushpin`, `expand`.
