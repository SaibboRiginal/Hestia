# Hestia — Architecture & engineering rules 🏛️

> This is the internal reference that used to be the repository `readme.md` (moved here on 2026-10-04 so the
> README can be a public front page). It is the home of the **global rules and contracts**: when a behaviour or
> contract changes, update this file in the same change set (enforced by `tools/governance/check_docs_sync.py`).
> Entry points for AI developers: `CLAUDE.md` → `docs/AI-GUIDE.md`.

Project Hestia is a containerized, service-oriented assistant platform built with strict engineering rules:
- **Separation of Concerns (SoC)**
- **Core Genericity** (core services never contain domain logic)
- **Modular Expandability** (new capability = new service)
- **Enterprise-grade maintainability** (clear contracts, observability, graceful degradation)

Stack baseline: Python · FastAPI · PostgreSQL + pgvector · Docker · Ollama.

---

> **AI developers start from `CLAUDE.md`** (rules + mandatory work protocol) and `docs/AI-GUIDE.md` (full context).
> Hestia develops itself: ask "sviluppa …" on Telegram → Forge + Claude Code → approve → merge → restart.

## Core Topology

Always-on node (Raspberry Pi): `Hub`, `Archive`, `Oracle`, `Telegram`, `Hecate`, `Hermes`, `Chronos`, `Iris`, `MCP` (+ `WebUI` client)

Best-effort high-power node (Main PC): domain modules (e.g. `Scout`), `Metis`, `Echo` (voice engines), Ollama, local DB replica.

Host OS shared utility (Windows/Linux): `Atlas` (runs outside Docker, registers in Hub)

Shared library: `Hestia-Shared` (common logging, startup, and lifecycle utilities consumed by all services)

---

## Quick Start

### Setup

One line installs or repairs everything (prerequisites, `.env` with generated secrets, images, health): `install.ps1`
/ `Install-Hestia.cmd` on Windows (it must run both as a file and as text through `irm | iex`: ASCII only, no
`[ValidateSet]` in `param`; CI tries both). Installer messages are in English by default and in Italian when the
computer is (`T 'en' 'it'` / `$(t "en" "it")`, `--lang` / `-Lang` / `HESTIA_LANG`), and Hestia goes where the installer is launched (a Hestia folder as it is,
otherwise `Hestia` inside it; a busy port names its holder and another Hestia's containers are stopped on the owner's yes; the image download shows each module as it arrives; no model is pulled before the setup, which downloads the picked one; no tag = local build, never a crash). Google: every owner types the OAuth client of their own Google app in its card; none ships in the images, `install.sh` on Linux (macOS on the simple path). Releases = tags `vX.Y.Z`
(`vX.Y.0` official, published by the owner; `vX.Y.1`, `.2` … an intermediate build made by CI after every merge on main
that passes the tests, deleted when the next official version comes out, `tools/release/builds.py`; a home is offered a version only once all its images can be downloaded, and can go back to 1.2.0 too; on ready-made images the «Updates» page also applies new container settings by itself, and the new version completes what the page of an older one left behind; every restarted module, the Hub included, answers `/api/route/<module>/health`, or the update goes back):
CI publishes every service image in `ghcr.io/saibboriginal/hestia` (`<service>-<version>`) and the installer pulls
them through `docker-compose.images.yml`; without that override compose builds locally as always (development,
Forge). After the install the WebUI opens the guided setup `/setup`: the only writer of secrets from a screen
is Hephaestus (`/api/setup/*`, whitelisted keys into the right `.env`; Oracle and Echo then re-read their own `.env`
(`hestia_common.env_keys`, `…/setup/reload-keys`) so a key works in a second, any other key re-creates only that
container through the Docker API; values never echoed or logged); every setup step that picks models or voices is the
same page the settings have, one SDK element (`ModelChoice`: services with their key, the ordered list of each job), in one column with the step bar on top and the buttons always at the bottom; Google connects by hand from Hecate's own card; the brain choice is Oracle's (`/api/llm/setup/*` → Themis
`oracle.providers` + `oracle.chains`; model names always come from the program or service that serves them, never
from a list kept by Hestia); the voice choice is Echo's (`/api/voice/models/*`, the same doors as Oracle's `/api/ui/models/*` → Themis `echo.chains`, keys `ECHO_KEY_<NAME>` through Hephaestus); cloud services of both are added with the same screen cards: a key checked by reading the service's list, and several models or voices in order as fallbacks; «local» means in the house, not only this computer (a private address counts as local, and both catalogs also look on the other computers the user names); Telegram, while it has no owner, only forwards a 6-digit one-time code. Big downloads (models,
voices) go through `hestia_common.downloads` in the module that owns them (capability `downloads`, page
«Download»), never through ad-hoc `requests.get` of a whole file. On Linux every downloaded file lives in `/var/lib/hestia-downloads` (models, voices, Claude program), outside Hestia's folder: a removal keeps it, a new install uses it again; a new kind of download goes there too, through a compose variable. A page where a local model is chosen always finds and downloads
any model there (`<hxk-models>`, Oracle's `/api/ui/models/library`, Echo's `/api/voice/models/library` for listening and voices): recommended ones on top, never a closed list. A list that could not be read is said as such and read again, never shown as empty. Before a tag, Actions → Installer → «upgrade» moves
the published release (or an older one), filled with data, to the branch with fresh images and opens every page of it in a browser, «raspberry» installs it as the always-on home on an ARM machine with the memory of a 4 GB Raspberry Pi, and Release images → «try» builds every image without publishing. The installer wants 20 GB free, 8 where Hestia already runs. Details:
[docs/SETUP.md](SETUP.md#installer). By hand:

```bash
docker network create hestia_net
```

### Suggested Startup Order

1. `Hestia-Hub`
2. `Hestia-Archive`
3. `Hestia-Hecate`
4. `Hestia-Hermes`
5. `Hestia-Oracle`
6. `Hestia-Scout`
7. `Hestia-Telegram`

### One-Command Orchestration

**Full stack (all services):**
```bash
docker compose -f docker-compose.global.yml up --build -d
```

**Raspberry Pi deployment (always-on core services):**
Set `ARCHIVE_DATABASE_URL` first (cloud DB or remote DB), then:
```bash
docker compose -f docker-compose.rpi.yml up --build -d
```

### New Service Scaffolding

Use the shared generator to create a service that already follows the Hub contract:
```bash
create-service.bat <name> [core|module|integration] [port]
```
Example:
```bash
create-service.bat Markets module 8012
```

---

## Core Services (Generic)

### Hestia-Hub 🔀
Service registry + routing gateway.
- Registers services and their capabilities.
- Exposes discovery APIs for Oracle and other services.
- Proxies internal requests by service name. Failover to another instance of the same service: reads on any network
  error, writes only when the first instance was never reached (a write is never run twice).
- Keeps a snapshot of its own registry (`Hestia-Hub/data/registry.json`, not business data, so not in Archive):
  after a restart routes work at once instead of waiting for every service's 60 s re-registration.

### Hestia-Archive 🗄️
Single database gateway.
- Stores records, entities, memory, sessions.
- Exposes generic search/filter/query APIs.
- A state is never kept among the memories, nor only in the memory of a service: Athena's commitments and day are rows of its
  store (2026-12-24). The old rows of the domain `user_controls` stay out of every list of memories.
- Money in two currencies is never added together: a total holds the owner's, the others are given apart.
- **Bursts** (2026-12-22): at most 40 requests are served together and there are more database connections than that
  (`database.OneSeatEach`); the others wait at the door. Any service that lends connections to threads needs the same rule.
- Vector search (memories, documents, entities) ranks inside Postgres with pgvector and returns only the top rows;
  no vector is scored in Python and no second vector store exists (LEANN evaluated 2026-11-06 and not adopted,
  `docs/work/2026-11-06-memory-search-in-db`).
- Stores **subscriptions** and **dispatch logs** for proactive notifications.
- Exposes standardized maintenance reconcile routes (`/api/module/maintenance/reconcile` and alias `/api/maintenance/reconcile`) for assistant-triggered archive hygiene tasks.
- **Backup** (2026-10-21, `docs/work/2026-10-20-backup-drive`): encrypted `pg_dump` of the whole database to
  `.hestia/backup` on Google Drive through Hecate's Drive API (scope `drive.file`), daily agenda job + monthly
  verification in a scratch database; rollback from *Impostazioni → Sistema → Archivio → Backup* (restore into a
  scratch database, then rename swap, previous database kept for «Undo restore»). After a swap Archive writes a
  new **data epoch**: every module-store answer carries `epoch`, and a module that mirrors its rows reloads when it
  changes (rule for any new module mirror). Passphrase `HESTIA_BACKUP_PASSPHRASE` only in `.env`.
- **Power cut** (2026-12-25, `docs/work/2026-12-25-from-zero-and-power-cut`): a copy of the database on the computer every 8
  minutes when something changed (`archive.safety_copy`, last 3, no passphrase). A database whose files are ruined is
  made again by Hephaestus (`setup/db_rescue.py`) and filled by Archive from the newest copy. **Rule**: a small state file is
  written with `hestia_common.safe_file`, never with a plain `write_text`.

### Hestia-Oracle 🧠
Conversational reasoning layer with unified agentic tool calling.
- **Single tool-calling path:** all Hub commands + domain tools + memory tools flow through one ReAct agent loop (no separate pre-check or heuristic routing).
- **Visible thinking:** emits `thinking` NDJSON events during the agent loop (reasoning, tool_call, tool_result) and a `tool.summary` signal after the answer. A `reasoning` frame is sent only when the model returned reasoning text, and clients title the block by what it holds: «Reasoning» with at least one reasoning frame, «Tools used» with tool frames alone (`docs/work/2026-11-11-empty-reasoning`).
- **Model and level of one conversation** (2027-01-01): what the owner picks in the chat (`oracle.chat.model`, `oracle.chat.thinking`, scope session) goes first in the list of that conversation only; a page shows only levels the model has (`GET /api/chat/models`). The steps of a tool carry the module's `display` block for the client, never for the model.
- **Memory tools:** `memory.save` and `memory.search` are first-class agent loop tools — the LLM decides when to persist or recall facts. Outside the chat (Telegram, site, other AIs) the doors are `memory_note` / `memory_recall` only.
- **Every memory counts** (2026-12-24, dossier `docs/work/2026-12-24-memory-by-meaning`): a turn gets the memories about how to treat the owner, always, and those that fit the message by meaning, whatever their number; the others stay one `memory.search` away. What fits is measured on the memory model in use, so any model works; when it changes, every vector is made again in background.
- **One tool per job:** two tools that do the same thing confuse the model; a double is removed, its endpoint stays (other modules call endpoints through Hub, not tools). Dossier `docs/work/2026-11-14-duplicate-tools`.
- **Single classify call:** mode + domain + action_intent detected in one LLM call (no separate action intent detection).
- **Operating mode** `oracle.operating_mode` (dossier `docs/work/2026-11-06-modules-as-agents`): `classic` (classifier + one loop) or `agents` — each module is a specialist agent inside Oracle (its `when_to_use`, `manual`, only its tools, its use case `agent.<module>`); the main brain sees one `agent_<module>(task)` tool per module, no classifier. Reasoning stays in Oracle; modules only declare `when_to_use` + `manual` + `title` and their tools. Serial or parallel agents = the LLM bus workers. Clients get the standard `agent` frame.
- Handles chat sessions and long-term preferences via background memory extraction as safety net.
- Uses Hub discovery + module tools for domain retrieval. Agent loop handles up to 25 turns with early exit for simple tasks.
- Compiles user intents into generic subscription requests written to Archive.
- Injects timezone-aware current datetime context in each turn.
- Accepts file attachments (images, PDFs) via `POST /api/chat/document` with multimodal reasoning.
- **LLM gateway:** sole owner of LLM provider access. Other services use `/api/llm/generate` (prompt) or `/api/llm/chat` (OpenAI-compatible + tools) via Hub with a `use_case` `<module>.<task>` they declare in their Hub registration (`capabilities.llm_usecases`, `hestia_common.oracle_usecases`) — never provider URLs/keys/model names of their own. Claude by subscription reads pictures and PDFs too and answers the chats without tools.
- **No speech engines in Oracle** (2026-10-20): audio inside documents is transcribed by Echo (use `oracle.documents`); WhisperX is gone.
- **Local model window** (2026-11-12): what the local program already knows is read from it, never asked again in Hestia. The context window of a local model is the one set in Ollama / LM Studio / llama-server (`core/services/local_window.py` reads it). Cloud models too: the window is read from the service when it declares it (`core/services/cloud_window.py`), else the usual value of its type. No window setting exists (2026-11-18): every loop (chat, module agents, Forge) uses `agents.providers.model_window`. Same rule as the model list of the guided setup.
- **Programs for local models** (2026-12-31): Ollama, Strata, LM Studio, Jan, llama.cpp and vLLM, here or on another computer of the house (Hestia on a Raspberry, the models on the PC with the graphics card), found by `llm_setup.runtimes`, a key each when they want one. A computer that is off is passed over after 5 seconds, then the next model of the list answers.
- **Rules of each service** (2026-12-31): limits and the busy graphics card belong to a connected service (`oracle.service_rules`; `echo.service_limits` for listening and voice), never to a model, and no service or program is named in the code. `llm_chains.usable` is the only answer to «which models of this list can answer now». Who holds a graphics card is told by Atlas on that computer. Work on its own waits for the card, it never takes a weaker model; only the owner can go past a rule, from the chat.
- **Shaped outputs** (2026-11-17): every output that goes back into a model (tool results, test runs, searches, agent results) passes through one function, `hestia_common.compact_output.shape` (tables for same-shaped lists, «showing N of M», error items kept, logs head + errors + tail). Its room is 4 % of the window of the answering model, no setting; the rest is read on request (`result_more`), never re-called, and its pieces are never shaped again (2026-12-31). A reading result also says its limits: the filters it was called with, and that nothing found is not a proof (2026-12-31). A tool is described with the words people use for what it does, and says what it is not for. The fixed start of every loop prompt is watched between turns (`core/services/prefix_watch.py`, `event=prompt_prefix_changed`): a volatile line there makes the model re-read the whole prompt. No outside tool is installed for this: ideas from other repos are rebuilt in Hestia.
- **Oracle a blocchi** (2026-10-19): named providers (`oracle.providers`, keys only in env `ORACLE_KEY_<NAME>`) → reusable chains of provider/model steps (`oracle.chains`; a quota error skips that model until its reset and teaches the request limit it names, so next time the step is skipped before the request — `llm_limits`, kept in Archive —; any error moves to the next step; pickers list only the models that fit the use); the memory chain (`embedding`) can have fallback models too: every stored vector keeps its `embedding_model` and a search embeds the query with every model, Archive compares each row with the query of its own model → use cases (`oracle.usecases`: chain, mode, thinking), all edited in the page Models. Default chain `veloce` = local Ollama first, then Gemini. Brain mode interna (chains) or esterna (Claude Code / Codex run the loop with Hestia's tools over a stdio MCP bridge; Archive stays the session truth). Every LLM call is a usage row in Archive (`llm-usage`); those outside the owner's chat also leave their words (`background-store`, 7 days), seen on the page «What I'm doing» and in the diary (2027-01-01). Gemini is always called on the API version named in Oracle (`v1beta`), never on the library's default (2026-12-22). The Claude models are never written in the code: Models API with a key, the handshake of the `claude` program with the subscription, whose newer copy Oracle keeps in its data folder; pages show names (`*_label`), never ids (2026-12-24). The limit of the subscription is read from the words of the program (`hestia_common.claude_limit`): the pause lasts until the hour it says, and a reached limit is a working access (2026-12-25). The lists the owner never touched are filled from the connected services (`model_start.py`): Claude's biggest model is never chosen for him, and the background work goes first to the graphics card and to the services with a free part.

### Hestia-Echo 🎙️
Voice core (port 19021): the only module that listens (speech → text) and speaks (text → speech), for files and for
streams in blocks (`listen` mic chunks with partial text and end-of-turn silence, `say` text → audio sentence by
sentence), for every client. Built like Oracle a blocchi: providers (`echo.providers`, keys only in env
`ECHO_KEY_<NAME>`; standards Whisper locale, Piper, Kokoro, OpenAI-compatible, Google, ElevenLabs, Wyoming), chains
with a direction `listen` or `voice` (quota skip until reset), uses declared by modules (`capabilities.voice_usecases`,
`hestia_common.voice_usecases`) and mode interna/esterna (Echo as the door of one engine, fallback to the chains).
Keeps audio in Archive (blobs + `echo-store`): Marko's recordings never deleted, generated audio while useful
(`echo.audio.generated_days`, regenerated from the text), space limit drops regenerable audio first. Live mode on every
client = the same Oracle chat + Echo; no external live service. Callers use `hestia_common.voice_client`. Audio is normalised to 16 kHz WAV with a rewritten header (ffmpeg pipes leave the size unset); local Whisper gets samples, not files.
The voice follows the language of the conversation (2026-11-07): a text is spoken in its own language with a voice of that language (same kind as the chosen one), listening recognises the language (`echo.language` auto); free speech programs at home (Chatterbox, Kokoro-FastAPI, Speaches) are found like the model programs; every voice carries its `lang` (the setup filters by a language selector).
Details: `Hestia-Echo/hestia-echo.md`.

### Hestia-Hermes 📨
Proactive dispatch core — the only outbound messenger to the user's clients.
- Consumes domain events and checks matching subscriptions.
- Deduplicates alerts and delivers each notification to **every client** (Hub `layer:client` +
  `capabilities.notify_endpoint`), or only to the client a request came from (others keep it in the inbox).
- Recurring nudges (reminders) never pile up: the module sends `replaces: "<key>"`; Hermes keeps one live
  notification per key on every client with the skip counter (`resolves: true` / `closes` done ends it).
- Read state is global; answers go to the module that asked, first answer wins.
- What a notification shows the owner (every module, 2026-11-19): a plain `_title` and text in his language, the
  area (`hestia_common.areas.module_label`) never the module name, no ids, no raw errors or log lines, no HTML code,
  no command to type: a decision is an `_actions` button. One notice per event (`dedupe_key`), one proposal per trouble.
  Summaries built from stored notices (digest) apply the same rule to old rows.
- The same on the site pages (2026-11-28): a plugin page shows a module with the SDK `moduleLabel(id)` (mirror of
  `module_label`), never its id, and a job that worked shows «ok», not its raw answer. One typeface (no serif).
  Stored codes (repeat rules, tags, JSON values) are said in words, never shown raw; texts a module writes into
  the agenda carry no emoji and no module name («Development: …», not «Forge: ⏳ …»).
  Settings (2026-12-14) is one scrolling list with a chapters column (VS Code style): Personal, Data, Your spaces,
  System; module health is shown only in System › Health, never in Settings. Its search highlights the words found.
- Voice: a module that wants its notifications also as audio says so with its own setting `<module>.notifications.voice`
  (`hestia_common.reminders.voice_setting`) and the event flag `_voice`; Hermes sends the text first, then the audio
  made by Echo as an `update` (Telegram: voice message replying to it; WebUI inbox: «Ascolta»). Superseded → audio dropped.
- Writes delivery outcomes to Archive.

### Hestia-Hecate 📥
Gateway and connector runtime for external providers.
- Sole gateway for provider-facing APIs (calendar/email).
- Owns provider auth lifecycle and refresh orchestration.

Provider access model (single entry point):
- Google/Outlook provider runtime and OAuth ownership are centralized in Hecate.
- Domain modules do not open direct provider SDK sessions in their own runtime.
- Domain-level email business APIs are owned by Iris; Hecate can proxy/provider-orchestrate calls through Hub-routed contracts.
- **Mail watcher (one per mailbox):** Chronos job `hecate.mail_watch` (default every 15 min, Themis
  `hecate.mail.watch_interval`) → Gmail history API (`historyId` cursor in `data/mail_watch.json`; expired → `[🔄]`
  search fallback). Optional real push: Gmail `users.watch` + Pub/Sub **streaming pull** (no public URL needed, linked
  from «New emails at once» in the Google card of Connections, renewed by `hecate.mail_watch_renew`); then the check slows to a safety net
  (`hecate.mail.safety_interval`). New mails go to Iris `POST /api/email/incoming`. Hecate never decides who gets a mail.
- **Weather** (Open-Meteo, free, no key): `/api/gateway/weather/now|forecast|at|place|places`, tools
  `weather_now`/`weather_forecast` (tool domain `weather`). Places come from the personal setting
  `themis.personal.places` (Casa, Lavoro, Palestra…). Modules read weather only through Hub
  (`hestia_common.weather_client`): Wardrobe (suggestions, packing), Chronos (calendar chips, `outdoor` needs),
  Hercules (outdoor activities); the daily recap gets «Domani a Casa» from Hecate's recap piece. Hecate also ensures module-owned secondary calendars
  (`POST /api/gateway/calendar/calendars`, e.g. «Workouts»). Dossier `docs/work/2026-10-20-weather-hecate`.
- Provider auth material (token.json, credentials.json, refresh tokens, service-account JSON) belongs in Hecate or its host-side setup flow, not in Chronos.
- Google OAuth uses loopback redirect + PKCE (the old OOB flow is blocked by Google since 2023). Setup and troubleshooting: `Hestia-Hecate/hestia-hecate.md` → *Google setup*. From the phone: ask Telegram "collega Google Calendar", open the link, paste back the final `localhost` URL.

### Hestia-Atlas 🌐
Host-side shared web fetch gateway.
- Runs directly on host OS (not in Docker) for browser-assisted retrieval, on port **19030**: a port of its own, never one of a container (19014 is Metis).
- Provides `/api/fetch/html` for modules that need resilient page fetching, and the web search of the assistant
  (`/api/web/search`, `/api/web/read`) in the owner's Edge. The Windows installer starts it with the computer.
- Its Edge window stays minimised: one tab does all the work (a new one brings the window in front of the owner's work).
- Registers into Hub as `atlas` so callers can route through Hub (`/api/route/atlas/...`).
- `/api/fetch/html` can bring the pictures a page declares (`pictures`, only public addresses): a module that reads a product page (Wardrobe, `hestia_common.product_page`) never downloads from the internet by itself.

### Hestia-Telegram 💬
Telegram client: chat with Oracle and **every assistant function** (SPEC `docs/work/2026-10-23-telegram-from-scratch`).
- Menus are configuration: defaults (data) + module hints (`telegram_group`, `telegram: {section, primary, summary,
  label}`) + Themis `telegram.menu.layout`; bottom keyboard Oggi · Aree · Notifiche · Impostazioni, 8-entry `/` menu,
  area cards, guided actions built from each tool's input schema (confirmation for writes, red «Delete» for
  destructive ones). Every module tool is reachable; only section `interno` is hidden.
- Tool results are drawn without the model: the module's `display` block (`hestia_common.display`) or a generic renderer.
- Replying to / quoting a message sends it to Oracle as `quoted` context. Files, photos and voice notes go to the
  open action or to Oracle; voice through Echo («Ascolta» under replies, `/voice`).
- Mini App: WebUI pages open inside Telegram on the public https address; login with Telegram's signed initData,
  verified by Telegram via Hub.
- Pasted OAuth callback URLs (`.../api/gateway/auth/callback/<provider>?code=`) go straight to Hecate, no LLM involved.

### Hestia-WebUI 🌐
Web client (.NET 9 backend + Angular frontend, port 19015).
- The assistant's button opens the chat with the page on screen attached (to take off): pages say what is open with the SDK
  `host.here(about, hints)` or `hxk-say`, one way for all; the context of a turn goes to Oracle as client instructions.
- Shell + own pages: Home, Chat (SignalR streaming of Oracle NDJSON), Settings, "Crea con Hestia" drawer. Everything
  else is a module plugin page: Agenda (Chronos, Google-like calendar; ICS feed stays a WebUI path), Sviluppo (Hephaestus), Notifiche (Hermes),
  Comandi & MCP + Accessi AI (Hestia-MCP), Documenti and Memoria (Oracle) and the core inside views; old routes redirect.
- Voice (`/api/webui/voice/*` → Echo): voice messages in the chat (hold to record), «Ascolta» under replies, live mode
  **Parla** (mic stream → Oracle chat → answer spoken sentence by sentence, speaking again interrupts).
- Public doors for external AIs (outside `/api/webui/`, no WebUI login): `POST /mcp`, `/.well-known/oauth-*`, `/oauth/*`.
- Backend proxies everything through Hub routing; single-token auth minted from Telegram (`webui_token`), plus
  12-hour Mini App sessions after Telegram verified the signed initData (`POST /api/webui/auth/telegram`).
- Look: 16 colour themes × 3 styles (Classico, Vetro, Netto) with knobs, per browser; default Aurora + Vetro, ring
  logo; touch targets 44px on touch screens.
- **Page places (rule)**: every module page declares where it lives with `plugin_client.page(place=…)` — `space`
  (default for domain modules), `agenda`, `assistant`, `notifications`, `system` (default for core modules). The
  WebUI rail and context panel are built only from it; a sub-page (`parent`) is listed in the side bar inside its
  space (no tab strips), and a page may add its own entries there with `host.side` (folders, mailboxes). Never hard-code a module in the shell.
- See `Hestia-WebUI/hestia-webui.md` and `Hestia-WebUI/frontend/DESIGN-SYSTEM.md`.

### Hestia-Chronos 📅
Bidirectional calendar integration gateway (port 8008) **and the assistant's own agenda**.
- **Assistant agenda (core):** Hestia's own calendar (`source=hestia`, not synced to your calendars) where modules
  register their rules as data — `event`, `task` (one-off action), `job` (recurring action), `window` (period when
  something is allowed). You can see, move, pause, skip (dismiss), cancel or run them from Telegram; user edits are
  never overwritten. Modules ask `GET /api/agenda/windows/{key}` instead of hardcoding schedules.
  Planned there today: Hecate mail watch and calendar sync (jobs), Athena consolidation / skill curation /
  thinking and Metis training (windows), Claude Pro nights (windows), every Forge task, Hephaestus repair retries
  and Argus rechecks of a service that stays down (tasks). Shared client: `hestia_common.agenda_client`.
  A module retires default rules it no longer declares with `POST /api/agenda/retire {owner, keys}`
  (`AgendaClient.retire`): only rules the module itself created are cancelled, user items stay.
  **Flexible rules:** a recurring job/task may carry `params.flex {earliest, latest}` (`job_rule(..., flex=)`): when
  its time falls on one of the user's events (± `chronos.flex.gap_minutes`) it fires after the event, else before it,
  else at the end of the range; the run records `flex {from, at, reason}`. **Standard activities:** every rule a
  module declares is listed by `GET /api/agenda/standard` with its state (eliminata, fallita, in pausa, modificata,
  attiva); `POST /api/agenda/standard/{key}/restore` puts the module's default back in one click (WebUI page
  «Standard tasks», tools `agenda_standard`, `agenda_standard_restore`).
- **Assistant presence:** the assistant's general state (Sveglio, In attesa, Non disturbare, Pisolino, Sonno
  profondo + overlays Occupato, Sto mangiando, Stanco). Signals → data-defined states (Themis
  `chronos.presence.states`) → effects (`work.light`, `work.heavy`, `llm.claude`, `notify.level`, `chat.style`).
  Night = agenda window `assistant.sleep`. **Oracle offline** (Oracle down past `argus.oracle.grace`): Argus sets
  signal `oracle.offline` → overlay «⏳ Unavailable» (`chat.reply = queued`) + one Hermes notice; chat clients
  queue what Oracle cannot take in Archive (`/api/chat-queue`) and answer it when Chronos says Oracle is back
  (`capabilities.chat_queue_drain`) or finds, at a tick of the agenda, a message waiting while a model can answer, and the pages draw it like a live answer; each chat in one turn (`queued`: the model decides how to answer), then Chronos runs the «Mentre non c'ero» catch-up. Only fallback models left → overlay «Limitato» (`oracle.limited`); none left = «Non disponibile». Argus immune system: a module down for long is restarted via Hephaestus `/api/hephaestus/restart` up to `argus.repair.max_restarts` times, then one notice; incidents persist in Archive as the «Registro». Questions from the assistant (tool `ask_user`, `question` frame `ask_…`): the answer comes back as the next chat turn (`resume`), never a paused thread. A new owner message closes the session's open questions (an answer by voice or typed). Outside a chat a module asks with a Hermes notification `_question` (same kinds, same card on every client, first answer wins, answer routed to the module); routines forward the assistant's questions this way (dossier `docs/work/2026-10-30-questions-in-notifications`). SPEC `docs/work/2026-10-19-oracle-offline` (v3). Writing while the assistant answers (dossier `docs/work/2026-11-18-real-test-problems` B): clients keep one answer at a time per chat; texts written meanwhile wait and go together as the next turn, «Add now» hands one to the running answer (Oracle `POST /api/chat/steer`, read by the chat agent loop at its next step, signal `chat.steer_taken`; not taken = sent next). WebUI badge shows what the state changes and its history (popover drawn over the page, not clipped by the sidebar). Every user chat counts as activity (Oracle pings with the chat's `client` or `notify_target`, WebUI included). Client: `hestia_common.presence_client`; storage in Archive.
- Unified CRUD API over Google Calendar and Microsoft Outlook simultaneously.
- `target_providers: []` in a request writes to all configured providers at once.
- Provider failures are isolated per-provider and returned as structured error results.
- Consumed by Oracle via Hub routing for document-to-event flows.
- Exposes standardized maintenance reconcile routes (`/api/module/maintenance/reconcile` and alias `/api/maintenance/reconcile`) for assistant-triggered calendar maintenance ticks.
- See `hestia-chronos.md` for credential setup and provider details.

Scope boundary:
- Chronos is calendar-domain orchestration only.
- Chronos does not own provider OAuth/token lifecycle.
- Chronos routes provider-facing calendar operations through Hecate.
- If provider access fails, inspect Hecate configuration/logs before Chronos.

### Hestia-Iris ✉️
Email domain module.
- Provides inbox/message/thread domain APIs.
- Registers `email_search`, `email_send`, and `email_thread` commands to Hub discovery. A conversation is read by the id of
  the mailbox (`thread_id`), which a search cannot find.
- **Outbox:** `email_send` only prepares; the email leaves when the owner taps «Send» on the card (one-time code), and
  Hecate sends nothing but an approved text (`docs/MARKO-RULES.md` R10). A future way out follows the same path.
- **Mail dispatcher:** receives every new mail from Hecate (`POST /api/email/incoming`), matches it against module
  subscriptions (`/api/email/subscriptions`, declared with `hestia_common.mail_client`), stores the full mail in
  Archive as a raw record under the subscriber's domain (durable, deduped), then rings the module
  (`POST route/<module>/<path> {owner, key, domain, count, reference_ids}`). Page «Email» shows subscriptions and dispatch log.
- **Read marks:** a module that reads a mail says whether it read it well (`MailClient.read` → `POST /api/email/read`); only then the
  mail is marked read in Gmail. One that could not be read stays unread with its reason. Archive and bin only on the owner's press.
- **Mails of one purchase:** Iris joins them (`things`) and rings who asked for it; the expense (Plutus) is one, on the day of the purchase.
- **Text and drawing of a mail** come from `hestia_common.mail_text` only: clean text for models, a page without scripts for people.

Scope boundary:
- Iris owns email-domain business logic (search, threading, send abstractions).
- Provider gateway/runtime concerns remain in Hecate when provider mediation is required.

### Hestia-Argus 👁️
System health and log intelligence monitor.
- Checks one address per module, the last registered on the Hub (the registry keeps the old ones).
- Sole monitoring authority for health/log anomaly detection.
- Aggregates service health and logs via Hub monitor APIs.
- Emits remediation intents when auto-fix policy allows.
- Recurring errors and recurring `[🔄]` fallback lines become Forge proposals with a plain `title` and their `origin` (kind, area, count, window, sample line): nothing is declared in advance, what keeps falling back gets fixed (dossier `docs/work/2026-11-18-real-test-problems` F).
- Does not mutate source code or execute code changes directly.

### Hestia-Hephaestus 🔧
Guarded remediation and coding executor.
- Executes remediation plans produced from Argus/Oracle-triggered incidents.
- Must keep full audit trail and user-visible notifications for each mutation.
- Uses source-control safety primitives: branch-based work, checkpoints, rollback path.
- May execute local build/deploy workflows according to policy tiers.
- Claude Pro budget windows are agenda windows (`forge.claude_nights`, `forge.claude_final`): skip a night to block autonomous Claude work.
- **Forge (self-development):** "aggiungi/correggi X" on Telegram → isolated git branch → coding engine (`oracle` = Oracle's chain of use case `forge.code`, or Claude Code with a Pro/Max token) → tests → approval → merge/deploy/rollback. Permission modes `ask | auto | full_auto` per group (local/cloud), set from Telegram. Athena (idle retrospective) and Argus (recurring errors) feed it via Hub. See `Hestia-Hephaestus/hestia-hephaestus.md` → *Forge*.

### Hestia-Athena 🧭
Proactive cognition and advisory strategy engine.
- Runs periodic observe→think→score→act→archive loop; the model is asked only for something new of today.
- **Observer**: gathers system state via Hub routing (service health, entity domains, self-state).
- **Strategist**: calls Oracle LLM for reasoning, generates structured action candidates (advisory, remediation, notification, maintenance).
- **Relevance gate**: scores each candidate on urgency, usefulness, novelty, interruption_cost, confidence with retrospective boosting.
- Emits accepted actions to Hermes as `athena.focus_brief` events; publishes advisory hints to Oracle.
- Archives every thinking cycle for audit and client display (`GET /api/athena/thinking`).
- Resource-conscious: single Oracle call per cycle, compact prompts, source-level failure isolation.
- Tracks commitments (action items) with TTL, resolution, and pruning.
- **Daily recap**: composes «how it went and what is on tomorrow» from every module's recap piece (Capability Discovery §9); page «Recap» (under «Diary»), tool `recap_today`, history in Archive domain `recap`.

### Hestia-Metis 🦉
Continuous improvement organ — dataset curation, benchmark evaluation, LoRA training orchestration.
- **Fifth organ** in the Hestia organ model. Operates on the system's **trajectory over time** (are we improving?), unlike the other four organs that operate on current state.
- **Owns:** feedback aggregation → dataset building → ChatML export → benchmark runs → LoRA training orchestration.
- **Does NOT own:** runtime model inference (Oracle), raw grade storage (Archive), quality judgment (Athena), feedback UI (Telegram).
- Exposes five MCP tools: `metis_dataset_build`, `metis_dataset_export`, `metis_dataset_status`, `metis_benchmark_run`, `metis_loRA_train`.
- In-memory dataset store with configurable deduplication and quality filtering. Exports ChatML, Alpaca, and ShareGPT formats.
- **Owns the usage log** (wave 6): clients push taps (`POST /api/metis/usage`, Archive `metis-store`); «Now»
  (`GET /api/metis/now`: agenda + habits + recents + ideas of use case `metis.now` written by agenda jobs, never
  at each open) and «Discover» (`GET /api/metis/discover`: catalog tools never or rarely used). Telegram and WebUI read
  the same lists; tools `metis_now`, `metis_discover`.
- **Owns the training dataset** (dossier `docs/work/2026-10-30-training-dataset`): Oracle pushes one trace per
  owner turn (`POST /api/metis/traces`: prompt, tool calls and results, answer); Metis keeps it in Archive
  `dataset-store` with automatic signals; votes join on `interaction_id` = trace_id. Rule: a conversation marked
  `training_off` or deleted never stays in the dataset; the only thing that leaves Hestia is the nightly review
  (`metis.dataset.review`, use case of the same name on the cloud chain the owner chose), and only after masking the
  names of Persone, e-mails, phones, IBAN and addresses; the owner decides the doubtful corrections («To review»).
  The export (`POST /api/metis/export`) is a zip of OpenAI `messages` + `tools` JSONL kept as an Archive blob; the
  owner chooses masked (default, same masking; Persone unreachable → refused) or in clear at each download.

### Hestia-Themis ⚖️
Central settings — one place for every module's settings.
- **Owns:** the declared settings schema, validation, scopes (system; user = profile → client → session), presets,
  state (`restart_required`/`offline`), revision, light history/undo, assistant proposals.
- **Does NOT own:** storage (Archive `/api/settings-store/*`), delivery to the user (Hermes), reasoning (Oracle/Athena),
  secrets and infrastructure (env).
- MCP tools `settings_search`, `settings_get`, `settings_propose`, `settings_undo`; no approve tool (only the user answers).

### Hestia-Dummy 🧪
Generic integration testing module.
- Provides deterministic test endpoints for routing, execution, and policy validation.
- Safe mutable/non-mutable testing via `dry_run` toggles.
- Not tied to a single organ; usable by any service that needs an integration target.

### Hestia-MCP 🔌
Hestia's one MCP server (`POST /mcp`, standard MCP over Streamable HTTP).
- Every client lists and runs tools only here, the same way: Oracle, Telegram, WebUI, external AIs.
- Catalog = Hub registry discovery (modules' own `/mcp` + inline commands) as MCP tools, Hestia details in `_meta.hestia`.
- Executes with the shared rules of `hestia_common.tool_call`, always through Hub routing.
- External AIs (Claude Code, Cursor, claude.ai…) come in only through the WebUI door `POST /mcp` (the only service
  behind the tunnel) → Hub → `/mcp/external`, with an **access** (token from the *Accessi AI* page, stored hashed in
  Archive): they see only tools a module marked `"external"`, within the access's scope and tool list, rate-limited
  (`mcp.external.max_calls_per_min`), audited, and their writes leave a silent Hermes inbox entry. Approve, merge and
  rollback never leave the house: Forge stays the only deploy gate (`forge_submit_branch`).
- OAuth 2.1 (claude.ai web/mobile, ChatGPT): Hestia-MCP is the authorization server (`core/oauth.py`: registration,
  PKCE S256, single-use codes, rotating refresh tokens, replay revokes); the WebUI forwards `/.well-known/oauth-*` and
  `/oauth/*` through Hub; `/oauth/authorize` only parks the request: a code exists only after **Consenti** on the
  consent card of *Accessi AI* (behind the WebUI login). A grant is an access of kind `oauth` in the same list.
- Outbound (third-party MCP servers Hestia may use): credentials are Hecate's, linked from the card
  «External MCP servers» in Connections (setting `hecate.mcp.servers`, keys `HECATE_KEY_MCP_<NAME>`); Hecate lists
  names and status, never a value.
- Old lines written by hand in a module's `.env` before its Connections card (MCP servers, Garmin pair, Google
  refresh token / token JSON / service account) are moved once into the card's place (setting, key or `data/` file)
  and then emptied through Hephaestus (`secrets.LEGACY_CLEARABLE`, `Connections.clear_legacy`); nothing reads them after.
- Every key typed by a person goes the same way (`hestia_common.connections.send_keys` → Hephaestus): connection cards
  and the provider cards of models (Oracle) and voice (Echo). At start the module's `.env` wins over the container's
  variables (`Connections`, `env_keys.reload`): Docker reads `env_file` only when a container is created, so after a
  restart a key saved later would be missing and a removed one would come back.
- **Hestia inside another AI** (2026-10-30): the repo is also a Claude Code plugin marketplace
  (`.claude-plugin/marketplace.json` → `claude-plugins/hestia`, `claude-plugins/hestia-dev`). The `hestia` mod is a
  client like Telegram: a band above Claude's prompt with modes *Off · Claude · {assistant}* (who answers; default off: no network,
  Hestia's tools refused, nothing in the prompt). When the assistant answers it adds one session section with Oracle's
  `assistant_profile` (persona, the user's instructions, memory digest, capped by `oracle.chat.profile_max_tokens`),
  so persona and memory have one source: Oracle. It reaches Hestia only through this MCP door with OAuth; what Claude
  learns goes back with `memory_note`. The mod holds no Hestia logic and never calls a model of its own.
  The band uses the surface's native buttons (the desktop app frames the band itself and draws fills as hard squares);
  `/hestia help` explains it. «Hestia» on the band is the app; the assistant has the owner's name for it
  (`name` of the profile). Every button asks for a confirmation. The state is a summary (all fine, or only the parts to
  fix) and *Fix* / *Start* hands the repair to Claude, who acts with its own tools on the computer where Hestia runs
  (start and restart of Hestia's containers only; anything else waits for the owner), so it works also when Hestia is down.
  Not allowed yet is not a fault: *Connect* opens the consent page (`claude mcp login`).
  In a chat where nobody chose a mode yet, a first message that calls the assistant by name switches it on before Claude reads
  it (`callsHer`, a local rule, no model); `/hestia` alone toggles, and each choice is also a command of its own in the menu.

---

## Domain Modules

### Hestia-Scout 🏠
Real-estate domain module.
- **Mail by push:** subscription `scout:listings` (mail_client); Iris rings `/api/scout/mail`. The old poll job
  `scout.email_cycle` is retired.
- **Pre-parse pipeline:** extracts property URLs from all emails first (zero LLM calls), deduplicates against Archive, then splits into an existing-entity path and a new-entity path.
- **Status update path:** keyword regex scan updates `listing_status` for known entities without LLM, on the part
  of the alert about that house only.
- **LLM path:** only the minimal representative email set per new URL is sent to the LLM extractor. Emails whose
  extraction got no answer from the model stay unread in Archive and come back at the next cycle (never lost);
  a one-off agenda task `scout.retry_waiting` reads them again (`scout.retry.first`/`scout.retry.max`, doubling).
- Listing links of every supported portal (Idealista, Immobiliare), also behind tracking redirects.
- Persists entities in Archive under `real_estate` with `listing_status` field (`available`, `in_negotiation`, `investment_occupied`, `sold`, `unknown`).
- If any downstream step is unavailable (content enrichment, dispatch, etc.), entities are persisted with a generic pending-step marker and retried automatically on later cycles.
- Publishes `entity.upserted` events to Hermes for proactive matching, with flat `city`, `rooms`, `surface_m2`
  for the subscription filters.
- Exposes generic module tools for Oracle retrieval.
- Reads the whole listing (energy class, fees, photos, plans, position) of Idealista and Immobiliare.it. A site's check
  for people (captcha) is never bypassed: the house keeps the data of its email and says so. Photos stay on the sites.
- `scout_search` cut by its limit says how many houses match in all (`total`), so the model never takes a part for the whole; each line says if the house is a favourite and when it is visited.
- A better reader reads the old emails once more: Archive reopens what has an older `ai_evaluation.reader`; no notices.
- A discarded house becomes `inactive` after `scout.discarded.keep_days`; it is still recognised in the next emails.
- Exposes standardized maintenance reconcile routes (`/api/module/maintenance/reconcile` and alias `/api/maintenance/reconcile`) for assistant-triggered Scout data hygiene.

### Hestia-Hercules 🏋️
Gym coach module (port 19019): exercises, templates and weekly program, live sessions that work offline, records and
progress, goals «N volte a settimana», adaptation by conversation with the assistant (`fitness_*` tools). Rows in
Archive `hercules-store`; reminder through the agenda and Hermes (off by default). Outdoor activities (run, bike,
walk) as light intentions: best slots from the weather and free time, events in Google «Workouts» (also the gym
history), «l'hai fatto?» after each slot, morning coach line «Ottimo giorno per…». Details:
`Hestia-Hercules/hestia-hercules.md`.

### Hestia-Hygieia 🧴
Self care module (port 19018): products with their life (stock, expiry, price per use), routines as ordered steps
with goals, what to do today, diary per body area, stats, shopping list (`selfcare_*` tools). Rows in Archive
`selfcare-store`; reminders through the agenda and Hermes (off by default). Details: `Hestia-Hygieia/hestia-hygieia.md`.

### Hestia-Wardrobe 👕
Wardrobe domain module (port 19017): pieces, accessories, outfits, deterministic «What should I wear» with reasons,
status (laundry, lent…), occasional «Worn» marks with an optional goal, packing lists, stats. Rows in Archive
`wardrobe-store`, photo bytes in Archive `blobs`; photo recognition only through Oracle; reminders through the agenda
and Hermes (off by default). Items are clean, worn or to wash by their «Worn» marks; an outfit can hold items in the place of others; categories are the owner's, each with its picture. Details: `Hestia-Wardrobe/hestia-wardrobe.md`.

### Hestia-Plutus 💶
Expenses module «Expenses» (port 19020, domain `finance`, `finance_*` tools): transactions, categories and learned rules,
budgets with alerts, recurring payments, monthly summary. Sources: PayPal receipt mails by push (mail_client
subscription), bank statement PDF (Hype) from the plugin *Importa* or sent in chat (Oracle `attachment_handlers`),
preview → commit, PayPal↔bank linking, quick manual entry. Rows in Archive `finance-store`; reminders through the
agenda and Hermes. Details: `Hestia-Plutus/hestia-plutus.md`.

### Hestia-Hera 👥
People module «People» (port 19025, `people_*` tools): cards with relation, dates (yearly special events in the
calendar with stable keys, owner's edits win), likes, gift ideas the assistant notes from conversations, last contact
and «senti …» notices (agenda `hera.daily` + Hermes). Rows in Archive `people-store`. Details: `Hestia-Hera/hestia-hera.md`.

### Hestia-Kairos ⏳
Deadlines module «Deadlines» (port 19028, `deadlines_*` tools): bills, insurance, car tax, inspection, documents,
subscriptions with recurrence, lead time and advice (Oracle `kairos.advice`), mirrored as agenda events; mails by
push (Iris `kairos:mail`) only **propose** a deadline (Hermes card); «Fra N giorni» pauses the notice and then reminds
again. Rows in Archive `deadlines-store`. Details:
`Hestia-Kairos/hestia-kairos.md`.

### Hestia-Psyche 🙂
Mood module «Mood» (port 19029, `mood_*` tools, dossier `docs/work/2026-10-30-mood-diary`): check-ins of mood,
energy and stress with words and causes, from a tap, a tool or **Oracle's quiet capture** — when the owner says how
he feels in chat («Today I'm tired») Oracle, after the answer, sends it to the service declaring the Hub capability
`mood_capture_endpoint` with no confirmation (deterministic gate first, then one short prompt, lexicon fallback;
the reply never claims it, a notice follows; «non segnarlo» undoes). Moods never go to long-term memory. Trend and
insights are deterministic; reflection signals and weekly metrics feed Athena, which links them with other domains
(Psyche reads no other module's data). Rows in Archive `mood-store`. Details: `Hestia-Psyche/hestia-psyche.md`.

### Hestia-Demeter 🥗
Nutrition module «Nutrition» (port 19026, `food_*` tools): diet, meals (kcal estimate through Oracle
`demeter.estimate`, owner's numbers win), supplements taken by group; planned dishes, ideas and the shopping list they make (`demeter.menu`); a coach of the weekly plan (supplements as slots,
next to the workout when asked). Rows in Archive `food-store`. Details: `Hestia-Demeter/hestia-demeter.md`.

### Hestia-Lares 💡
House module «Home» (port 19024, `home_*` tools): the only caller of Home Assistant (linked from Connections: address in Themis, token `LARES_KEY_HOME_ASSISTANT`),
websocket push of state changes into a mirror, commands, scenes, quick actions (Archive `home-store`), the owner's
person entity → presence signal `home.present`. Details: `Hestia-Lares/hestia-lares.md`.

### Hestia-Calliope 📄
Documents module «Documents» (port 19027, API `/api/office`, `document_*` tools): HTML draft → PDF / Word / Excel
with three themes, reopened and checked before delivery; files in Archive blobs, records in `office-store`.
Details: `Hestia-Calliope/hestia-calliope.md`.

### Hestia-Apollo 🎨
Images module «Images» (port 19022, `image_*` tools): the only caller of image generators (remote ComfyUI,
linked from Connections: address in Themis, optional key `APOLLO_KEY_COMFYUI`); flows per purpose uploaded by the owner or a ready-made one with an installed model, from a text or a picture, one job worker woken by new jobs, ComfyUI websocket,
images in Archive blobs, `callback` push to the requester or a Hermes notice. Details: `Hestia-Apollo/hestia-apollo.md`.

### Hestia-Aphrodite 🌸
Appearance module «Look» (port 19023, `look_*` tools): decides the look of each client (today's special
moment, dated profiles, holidays, season), the characters that live on the clients (the assistant's figure and a pet: sprite sheets,
built-in or the owner's, made from a sentence, always as cartoons, or from drawings), per-client choice (`auto` off = standard); pictures asked to Apollo;
clients read `GET /api/appearance/now`. Rows in Archive `appearance-store`. Details: `Hestia-Aphrodite/hestia-aphrodite.md`.

### Weekly plan — coaches (contract, 2026-10-20)
Domain modules that coach (Hercules, Hygieia, Plutus, Demeter) carry the Hub tag `coach` and serve
`/api/coach/needs|fit|placed|review` with `hestia_common.coach`: they say **what** is due (blocks, slots, targets,
with generic constraints), never when. **Chronos** places them in the free time around the user's calendar
(deterministic planner, plan items = assistant agenda events owned by the module, user moves always win), re-plans
the rest of the week on pushed events (`/api/agenda/coach/report`, calendar sync, chat) and sends the weekly message
via Oracle (text) and Hermes (delivery). Chronos reads no domain words; a new coach = one router + the tag.
Needs tagged `outdoor` are kept out of rainy or dark hours (Hecate forecast at Casa; none = no filter).
Dossier `docs/work/2026-10-20-coach-of-every-kind`.

### Hestia-Hephaestus (Module Execution Role)
Although Hephaestus has core safety responsibilities, it operates as an execution organ for remediation and controlled change workflows.
- Trigger source: Argus/Oracle/explicit user command.
- Execution scope: runbook-first, policy-gated mutations.
- Mandatory: notify before/after changes, log commit/branch references, preserve rollback path.

---

## Architectural Rules (Non-Negotiable)

1. Core services are 100% generic.
2. Domain logic stays inside domain modules only.
3. No direct DB access outside Archive.
3b. Only Oracle calls LLM providers; only Echo calls speech engines (speech-to-text, text-to-speech). Everybody else
    goes through them via the Hub (`/api/llm/*`, `/api/voice/*`).
    Calls to local models wait in one queue in Oracle (LLM bus, `oracle.bus.local_workers` workers, default 1):
    the owner's turn goes before background work; nobody adds its own LLM queue or lock (dossier `2026-11-16-bus-llm`).
    The Hub sends every routed call the caller's deadline (`X-Hestia-Deadline`, epoch seconds): work still waiting when
    the caller has given up is not started. The owner's turn may stop a running background call, which runs again after.
4. No giant single-file services: modular packages only.
5. Every service must include:
   - project markdown summary
   - `Dockerfile`
   - `docker-compose.yml`
   - `requirements.txt`
   - main package (`app/` or `src/`) with `main.py` and modules
6. Requirement changes must be reflected in service markdown files (`hestia-*.md`) and root documentation in the same change set.
7. **Every service must be unconditionally resilient — no task is ever abandoned.**
   - If a dependency (Atlas, Hermes, Hub, Archive, geocoder, etc.) is unavailable, the work unit must be **flagged as incomplete** in a durable store (Archive entity payload or a local queue file) and **retried automatically** on every subsequent reconcile/recovery cycle.
   - Incomplete work is tracked via generic pending markers (for example `pending_steps.<step_name>=true` or equivalent queue metadata) instead of service-specific coupling.
   - The reconcile loop (or equivalent periodic recovery pass) of every module **must** check all pending flags and resume the failed step before considering a record complete.
   - Data in Archive is never considered partial or stale as long as pending flags remain; enrichment and notification retries run until they succeed or the data expires naturally (e.g. listing sold/removed).
   - Errors are logged with `[🔄]` prefix and enough context to diagnose the failure. Silent failure is forbidden.
8. **Settings are data (Themis):** a tunable knob is declared with `hestia_common.settings_client`, never a new
   env var. Env holds only secrets and infrastructure. The assistant never applies a setting: it proposes, the
   user confirms through Hermes. Personal facts every module needs (week start, currency) are the Themis
   settings `themis.personal.*`, read with `follow_personal()`; no module keeps its own copy. Module reminders
   use `hestia_common.reminders`: the same `<module>.reminder.enabled` (off) / `.max_per_week` settings, the
   schedule as an agenda job (Chronos), delivery through Hermes with `replaces` and `_link`.
9. **Presence is effects, not names:** modules report facts to Chronos (pings, activities, signals) and ask
   effects through `hestia_common.presence_client`; they never test a state name, so new states are data only.
   Chronos down → safe defaults, each module keeps following its own agenda windows.
10. **Export and import per module (`hestia_common.transfer`):** a module with user data lists its sections and
   serves `/api/transfer/*` (Hub capability `transfer`); it exports and imports only its own data, never secrets,
   tokens, logs or runtime state. Settings travel only through Themis. The client (WebUI «Export and import»,
   `tools/hestia_transfer.py`) builds the `.hestia` file, always offers a dry-run preview and saves a restore
   point before writing. The assistant has no import tool. Dossier `docs/work/2026-10-20-import-export`.
11. **Organ Model (No functional overlap):**
   - Argus = observe and decide incidents.
   - Hephaestus = execute remediation and controlled code changes.
   - Oracle = reason and orchestrate tool/command flow.
   - Hermes = dispatch notifications — the only outbound messenger to the user's clients.
   - Themis = settings (declared by modules, stored by Archive, changed by the user; the assistant only proposes).
   Multiple services must not duplicate the same responsibility in parallel without an explicit contract reason.

12. **Origin and authority of a turn (`hestia_common.origin`, dossier `docs/work/2026-10-24-whole-cindy-brainstorm`):**
   whoever starts an assistant turn says so in `X-Hestia-Origin: <kind>[:<ref>]`, set by the caller's code, never by
   the model. `user` (the owner's client, or `external` = an external AI through Hestia-MCP) may do anything;
   `routine` (a Chronos rule) may write but not delete; `autonomous` (a module on its own) may only propose, notify
   and ask. In a turn written by the owner a deletion waits for their yes, in manual mode every change does (setting
   `oracle.approval.mode`, `Hestia-Oracle/app/core/services/confirmations.py`). No header from a non-user client = `autonomous`. Write tools return `undo`
   (`hestia_common.mcp_helpers.undo`) when they can be undone; text sent outside the house (cloud model analysis,
   Forge prompts) passes through `hestia_common.redact`. Dated rules from Marko: `docs/MARKO-RULES.md`.
   A tool call never runs on a service's event loop (`hestia_common.mcp_helpers`, Hestia-MCP: worker thread), and a
   state written after reading it uses compare-and-set (Archive `only_if_states`), so a concurrent answer wins
   (dossier `docs/work/2026-11-27-core-modules-review`).
13. **Routines are agenda rules, secrets never rest (same dossier, W2):** a routine is a Chronos agenda rule with a
   written instruction (by time = job, by event = Iris mail push or a module signal), run as a `routine` turn; no
   module adds its own scheduler for it. A value the owner types in a Hermes secret form goes straight to the module
   that asked, through the Hub: Hermes never stores or logs it, and no client asks for it in a chat. A notification
   rings only on the client the owner is using (the others get it silent); Web Push is one more way to ring the WebUI.
   A rule that speaks to the owner declares its sentence (`tells=`): Chronos shows all of them, with the routines, in «Notices and
   planned things», where he changes hour, days and numbers (dossier `docs/work/2026-12-22-pages-redesign` §3.5).
14. **What the assistant learns is evidence-based and undoable; reviews see only evidence (same dossier, W3):** a new
   memory needs the owner's own words (`quote`); every memory change is logged with before/after and can be undone
   unless the owner changed it since (owner edits win). The Forge reviewer gets only labelled evidence (request,
   SPEC criteria, diff, real test output; the engine's story marked unverified) and never replaces the owner's
   approval. Restoring a backup is an owner action only, never an assistant tool. Thresholds of performance and
   storage alerts are Themis settings.
15. **Devices push through Hecate; voice filtering happens in Echo (same dossier, W4):** the owner's devices (Garmin,
   the phone) belong to Hecate, which only passes their data on as **device feeds** (`hestia_common.feeds`): a module
   declares `capabilities.feeds {kind: path}` and receives each item through the Hub (push, never poll); Hecate never
   decides what the data means. Passwords typed for a device go through the Hermes secret form and are never stored
   (only tokens, in Hecate's data folder); the phone webhook needs its own secret token. Who is speaking (voiceprint)
   and which words to expect (personal dictionary) are decided inside Echo before any engine hears the audio. A
   module may add buttons under the daily recap (`recap.piece(actions=)`); data the owner deleted never comes back
   with a later sync.
16. **New modules share one skeleton; each external system has one owner (same dossier, W5):** a new domain module
   is built on `hestia_common.module_kit` (registration, Archive mirror, Themis, agenda, MCP + REST tools, Hermes and
   Oracle only through the Hub) and keeps only its domain code. Image generators (ComfyUI) belong to Apollo, Home
   Assistant to Lares: their URL/token are env (infrastructure/secret), everything else Themis. Both answer by
   **push** (ComfyUI and Home Assistant websockets, Apollo `callback` to the requester). Files a tool produces live in
   Archive blobs and travel as `display.files`; a generated document is opened again and checked before it is
   delivered. Dates of people and deadlines go to the calendar with stable keys, so the owner's edits win; a mail can
   only **propose** a deadline. Ports: Apollo 19022, Aphrodite 19023, Lares 19024, Hera 19025, Demeter 19026,
   Calliope 19027, Kairos 19028. Their WebUI plugin is declared with `kit.webui(...)` (bundle `ui/` built in the image,
   manifest + Hub capabilities, W7).

### Automatic work and models

Work that nobody asked for must not use up the models of the owner (2026-12-31: one loop, 369 useless attempts in three days):

- it asks a model only when what it looks at has changed since its last answer;
- when no model answers it comes back later and later (`hestia_common.model_pause.ModelPause`), never at its usual pace, and
  in a list of things to read it stops at the first one nobody could read;
- it gives the model at least a minute or two and sends its wait in the Hub envelope (`timeout_seconds`): a bare body gets
  8 seconds. When the caller has given up, Oracle does not go on to the next model of the list;
- what the owner asks for himself is always tried at once;
- an answer always has an end: a model stuck on the same words is stopped within seconds and the next one answers;
- a value not read yet is not shown as if it were measured (the gauge of the chat shows a dash until the window of the model is known);
- what a refused tool call answers must be true of every case: «already saved» told of another thing makes the model say «done»;
- «Stop» closes the connection of a model at home while it writes (`live_turns.check_stop`), so the card is free at once;
- of the tools called together in one turn the reads run in parallel, the writes one after the other, in the order asked.

## Autonomous Remediation Contract

1. Monitoring is centralized in Argus; Hephaestus consumes remediation requests and executes.
2. Every mutating remediation must produce:
   - pre-change notice,
   - execution trace,
   - post-change summary,
   - rollback reference.
3. Source control safety is mandatory for autonomous mutation:
   - isolated branch per remediation,
   - atomic commit set,
   - reversible deployment path.
4. Local-first execution is allowed; remote/cluster rollout must be policy-gated and observable.
5. Triggering a personal IDE Copilot session is not a runtime contract; automation must use repository/workflow APIs and service endpoints.

## Deployment Evolution Contract

1. Current default: local build/deploy orchestration.
   A model is tried against the whole Hestia with a test copy (`tools/model_bench/test_copy.py`, `chats.py`): made-up data, no Docker socket.
   The site alone with made-up answers, and how heavy it is on a phone: `tools/webui_bench` (no Docker, `TESTING.md`).
   Test bench without the local PC: `tools/cloud_test.py` (Claude cloud session or GitHub Codespace); test
   credentials come only from the environment (Codespaces secrets) through `docker-compose.cloud-test.yml`, never files.
   In Codespaces the stack starts by itself (`cloud_test.py start`, waits for Docker, log `.cloud-test/start.log`; no Docker = rebuild the container; devcontainer image pinned to Debian 12 for docker-in-docker; runs as a non-root user, so the bench never needs root-only paths; ports 19015/19000 forwarded as plain HTTP; `cloud_test.py` with no argument = start if off + login link + guide).
2. Several machines at home (2026-10-31): one **central** Hub owns the routing table; a **satellite**'s Hub runs
   in relay mode (`HUB_UPSTREAM_URL`, `HUB_NODE_TOKEN`, `HUB_NODE_ADDRESS`) and registers its modules (voice,
   training) on the central with a pairing token, through that Hub's door on the home network: `<satellite LAN address>:19031/host/<key>/<module>` (Atlas, outside Docker, too). A satellite's module
   answers first, the central's own copy is the fallback. The brain's local models can run on a satellite's video
   card (Oracle provider `ollama` → `http://<satellite>:11434`). Roles from the installer: `all`, `central`
   (everything but Metis: the voice stays, with cloud or light local models on a small computer), `satellite`. Detail: `Hestia-Hub/hestia-hub.md` «Machines».
   Updates: Hephaestus moves `/repo` to the next tag (or `main`) and applies it to the running containers with a
   health check and an automatic way back («Aggiorna Hestia»); host software and satellites update by rerunning
   the installer.
   Container settings changed in the compose file are applied by the installer too: the final notice of the update says it.
   Files Hestia writes in the repo folder (keys) belong to the owner of the folder, never to root: the installer run by a
   normal Linux user must be able to read them.
   A stored choice that an update renamed or removed counts as not set (Themis gives the default).
   Outside home: only through a Cloudflare tunnel to the WebUI (never a router port). The quick tunnel container
   `hestia_tunnel` exists only when the user turns «From outside home» on (Hephaestus, Docker API); the WebUI requires the
   token on its host.
3. Required for remote rollout:
   - deployment controller contract,
   - health-gated progressive rollout,
   - automatic rollback on failed SLO checks,
   - Argus verification after deploy.

## Documentation Governance (Mandatory)

For every behavior or contract change, update documentation in the same change set:

1. Global rules/contracts: `docs/ARCHITECTURE.md` (this file). Public front page: `readme.md` (update it only when the user-facing picture changes: capabilities, quick start, module list); full setup and integrations: `docs/SETUP.md`; README icon tiles are generated by `tools/readme_icons.py` from the WebUI icon set (no emoji).
2. Impacted service docs: `Hestia-*/hestia-*.md`.
3. API contract docs: `Hestia-Swagger/swagger.yml` whenever endpoints, schemas, or Hub-routed command contracts change.

No code-only behavior changes are considered complete without synchronized docs.

Source folders named like a generic `.gitignore` rule (`downloads/`, `build/`, `lib/`, `dist/`…) are hidden from git: give each one a `!path/` line in `.gitignore` and check `git status --ignored` before pushing new folders.

## Capability Discovery Contract (Mandatory)

1. Assistant-executable commands must be discoverable from Hub (`/api/discovery/commands`) with complete metadata.
   Hub's discovery is read only by Hestia-MCP: **clients list and run tools only through Hestia-MCP `/mcp`**
   (`hestia_common.mcp_client`, WebUI `HubClient.McpListToolsAsync`), never with their own resolver
   (`docs/work/2026-10-18-core-modules-and-external-mcp` §B2).
   A tool reaches external AIs only if its module adds `"external"` to `clients` (nothing leaves by default; empty
   or `*` is not enough); the module receives `X-Hestia-Access: <access name>` on such calls.
   Tool names of domain modules are `<domain>_<verb>` in English (`fitness_log_sets`, `selfcare_today`,
   `wardrobe_suggest`): the domain the module registers, never the module's mythological name or Italian words.
2. Command entries must include accurate `service`, `method`, `path`, and argument schema/templates to support deterministic execution.
   Each module also declares in its registration `capabilities.when_to_use` (one line, the assistant's «MODULI»
   index) and `capabilities.manual` (loaded on demand by the tool `module_manual`).
   The chat keeps a module's tools only when the module owns the turn's domain: `layer:domain`, or — for a core
   module with assistant tools (Themis `settings`, Echo `voice`, Argus/Hephaestus `system`, Hecate `weather`) —
   `capabilities.owns_tool_domains`. `module_tool_domains` alone does not keep them (2026-10-30, real-model bench).
   A turn gets only the tools of the areas the classifier chose (+ a few always-on tools: reminders, routines,
   asking back) and opens any other module with `module_manual`, which adds its tools to the running turn; every tool of every module does not fit a local model's context. Oracle's turn guards refuse
   writes the user did not ask for (question/advice, delete without asking, dev task without a yes, a copy of a
   module write into memory, more than 6 writes per turn), so safety does not depend on the model.
   Argument schemas are full JSON Schema (`items` for arrays, `enum` for choices): models read them to pick valid values.
   A write that did nothing answers an error status, not 200 `{"error": …}` (Oracle treats that as failed anyway).
   A read-or-write tool called only to read (no arguments) answers `unchanged: true` (no «Done» in the chat); a
   POST tool that only reads has a lookup word in its name (`search`, `list`, `query`, `status`, `stats`, `show`,
   `suggest`) or declares `read_only=True`, so it gets `readOnlyHint`. A module with tools must declare
   `capabilities.mcp_endpoint`, or no client ever sees them (governance check `check_tools_are_reachable`, 2026-12-24). A POST/PUT/PATCH tool called with no arguments receives the body `{}`
   (2026-10-30, real-model bench round 2).
3. Canonical payloads/signals remain rich at source; each client applies its own rendering policy (`minimal|compact|rich`) without mutating source semantics.
4. **Client plugins**: a module that has a UI ships it inside the module (Web Components bundle built from
   `Hestia-<Name>/ui/` with `Hestia-Shared/webui-sdk`; one tooltip for every `title` and count tiles that open their
   list, `Hestia-WebUI/frontend/DESIGN-SYSTEM.md` §5) and advertises it with `hestia_common.plugin_client`
   (`capabilities.ui_manifest` in its Hub registration, next to `mcp_endpoint`). Hub exposes ONE catalog organized by
   client × type (`/api/discovery/catalog`: tool, command, page, widget, quick_action, settings_panel — a panel shown inside the
   module's own settings). Clients load what they support
   and own their configuration (visibility, dashboards) as their own Themis settings — no central UI module. A plugin
   calls only its own module, under its `api_prefix` (a route the page needs outside it is served by the
   module under the prefix too, e.g. Chronos `/api/agenda/routines`; the proxy rule never widens; the prefix itself without its last `/`, the API root, is part of it). A query (`?size=`, `?page=`) travels in the Hub envelope, never inside the path: Hub drops it there (pictures too). Contract: `docs/work/2026-10-17-client-plugins/SPEC.md` §4.
   Bundles import `@hestia/webui-sdk` from the client's shared runtime (one URL, `/plugins/_sdk/sdk.js`): a client must
   always load the runtime of its current build (the WebUI service worker serves it network first, cache only offline),
   never a cached older one, or an updated bundle fails on a missing export.
   `host.api` errors are sentences for people (a server failure never shows its technical text); a plugin decides on
   the `status`, never on the error text.
   Each module owns one `order` decade for its pages and quick actions (Scout 20s, Hercules 30s, Hygieia 40s,
   Wardrobe 50s, Plutus 60s, Kairos 70s, Demeter 80s, Hera 90s, then — the hundreds 100–190 being core — Calliope 200s,
   Apollo 210s, Aphrodite 220s, Lares 230s, Psyche 240s; a new module takes the next free one). Core/system modules declare `kind="core"` and take the
   hundreds (Hub 100, Argus 110, Oracle 120, Athena 130, Hermes 140, Chronos 150, Themis 160, Hephaestus 170,
   Metis 180, Hestia-MCP 190); the WebUI groups them under *Sistema* and builds a ready-made *Sistema* dashboard from their `auto` widgets (Home takes the domain ones); Hub, which never registers with itself, folds its own manifest into the catalog and answers its plugin routes locally (`docs/work/2026-10-18-core-modules-and-external-mcp/`). Module notifications carry `_link: {module, page}` so a
   client can open the plugin page. The WebUI shell itself also talks to modules only through these plugin doors
   (`PluginsService.call`): usage taps and «Now»/«Discover» via Metis, the look of now via Aphrodite, Web Push
   keys and subscriptions via Hermes `/api/ui/push/*`; a suggested tool opens on the Hestia-MCP *Comandi* page
   (`?command=&args=&run=1`) instead of a second tool runner; conversations (history, tags, pin) via Oracle
   `/api/ui/chats*`, which passes through to Archive (`chat_session_meta`); «Cancel» under «I did it» = the inverse
   tool through Hestia-MCP.
5. **Module context**: a domain module that can enrich the assistant's context exposes
   `GET /api/module/context?budget=<chars>` → `{module, domain, updated_at, text}` (one short caveman text, within the
   budget) and advertises it with capability `context_endpoint` and tag `context`. The module decides what is worth
   saying; Oracle decides when to include it. `?topic=<signal key>` asks for details on one of the module's signals
   (unknown topic → the normal line).
5b. **Module signals (reflection in layers)**: a domain module judges its own data deterministically and publishes
   short signals + weekly metrics with `hestia_common.signals_client` (Archive `signals-store`, on write + daily agenda
   job `<module>.signals`). Athena reads only signals (never raw data), links weekly series of different areas and
   asks details via `topic`; its life observations reach the user only in the daily recap («To keep an eye on»).
   System health is a separate Athena track. `docs/work/2026-10-20-layered-reflection/`.
6. **Module files**: bytes (photos, attachments) go to Archive `/api/blobs` (`owner_module`, deduplicated by sha256);
   the module keeps the blob ids in its own rows and serves images to clients as `{mime, data_b64}`.
7. **Chat attachments for a module**: a module that can take a file sent in chat declares in its Hub capabilities
   `attachment_handlers: [{mime, match, min_hits, path, label}]`. On a match (mime + words in the file text or message)
   Oracle stores the file as an Archive blob (`owner_module=chat`) and calls `POST route/<module>/<path>` with the blob
   id; the module answers `{handled, text}` (the chat reply). No match or failure → normal document analysis.
   With `about` (what belongs there, English) it also receives files sent without its words: Oracle looks at the file, chooses the
   area, reads the `fields` the module asks for, and shows what was done with «Undo» and «Change place» (the module answers `undo
   {method, path, query}`). Places today: Expenses (receipts), Documents (papers), Wardrobe, Self care. When unsure the owner chooses.
   `docs/work/2026-12-24-photos-to-the-right-place/`.
8. **Mail is push, never poll**: a module that wants emails subscribes with `hestia_common.mail_client`
   (`MailClient(owner).subscribe_async(rules)`, idempotent by key) and exposes the `path` Iris rings. Hecate is the
   only mailbox watcher, Iris the only dispatcher; each mail is stored in Archive (subscriber's domain) **before** the
   module is rung, so a module that is down loses nothing (it processes `/api/archive/<domain>/unevaluated` at startup).
   No module polls Gmail or schedules its own mail job.
9. **Module recap**: a module with something to say about the user's day exposes
   `GET /api/module/recap?day=YYYY-MM-DD&next=YYYY-MM-DD` → `{module, title, icon, emoji, order, done[], missed[],
   next[], handled[] (done by the assistant itself), note, private?}` or `{module, empty: true}` (plain facts, never an LLM call) with capability `recap_endpoint`
   (`hestia_common.recap.recap_router`). Athena collects every piece through Hub, Oracle writes one text
   (`athena.recap`, deterministic list as fallback), Hermes delivers it; a quiet day sends nothing. The time is the
   agenda job `athena.recap.evening` (flexible 20:00–23:30). `docs/work/2026-10-20-daily-recap/SPEC.md` §3.2.
   `missed[]` is only for what the assistant's own jobs failed to do: a plan of the owner is a suggestion, what was not done is not told.
   **The path of the day** (`hestia_common.day_steps`, `docs/work/2026-12-24-day-in-one-tap`): a module with something to do on a day exposes
   `GET /api/module/day?day=` → `{steps[]}` with capability `day_endpoint`; a step carries the module's own calls to do it, take it back or skip it.
   Athena puts the steps and the calendar on one line (`core/path.py`), prepares it every morning (`athena.today.prepare`) and passes the taps on.
   **Living cards** (`hestia_common.tiles`): `page(tile={source, rank})` + a fast `GET .../tile`, facts only; the client draws it. `keep=False` for money.
   `rank` = minutes after the start of the part of the day (morning 7:00, midday 12:30, afternoon 16:00, evening 18:00): it decides the place of a step without an hour. A group (supplements) is `done` as soon as one of it is: what he leaves out is his choice and is not asked again.

## Governance Automation (Mandatory)

1. Pull requests must run the governance checks in `tools/governance/`.
2. `check_docs_sync.py` enforces documentation synchronization for behavior changes.
3. `check_command_contracts.py` enforces command metadata quality and contract-drift safeguards.
4. Rule updates must keep policy text and automation logic aligned in the same change set.
5. Every service with a `tests/` folder is in the CI matrix (`.github/workflows/tests.yml`), Hestia-MCP included.
6. Test files (`*/tests/*`), CI workflows and `tools/governance/` are not behaviour: changing only them needs no doc.
7. `check_hub_tags.py`: every registration (compose files, `app/main.py` defaults, `ModuleKit` modules) uses tags the
   Hub vocabulary accepts (`Hestia-Hub/src/modules/schemas.py`); a new domain adds its value there.
8. Before pushing, `python tools/governance/precheck.py` runs every gate locally against `origin/main`.
9. CI hygiene: a new push to a PR cancels the older run; jobs have a timeout; pip downloads are cached and retried;
   the test report never adds a second red step; all governance gates report in one run.
10. `check_undefined_names.py` (a name used without import), `check_page_links.py` (a button lands on a page that exists),
    `check_secret_fields.py`, `check_vague_errors.py`: see «Failures, Long Jobs and Secrets in a Page».
11. Home widgets: the dashboard frame draws title and link; a widget body never repeats them (`Hestia-WebUI/frontend/DESIGN-SYSTEM.md`).

## Messaging Contract (Global UX Rules)

- Every service that speaks of days and hours has `TZ` in the compose (default `Europe/Rome`): a container without it says
  «tomorrow» and «today» in UTC.
- `i18n.localize` translates text keys and labels only: a code (enum value, id) reaches the client as it is. What a person
  reads never holds a technical reason: it says what to do, and the reason goes to the log.
- **Launchers and compose files** (2026-12-24): every `build:` has the repository as context (the modules need `Hestia-Shared`)
  and every label a `.bat` jumps to exists. No test starts them: `tools/governance/check_launchers.py` checks both.
  `up-all` starts Hestia as it was installed: project name and release images read from `hestia_hub`, only the modules of
  the machine's role, Telegram only with its token. The `.env` files are readable by their owner only.
- **A new kind of record is exported or declared left out** (2026-12-24): a store kind with something the owner made goes in a
  section of `transfer`; what lives only in the Archive's calendar (source `local`) is the section `kept_here` of Chronos.
- Web clients (WebUI, plugins) draw minimal stroke icons coloured by intent, never emoji. Data shown by both carries `emoji` (Telegram area markers) and `icon` + `tone` (WebUI). Check: `tools/governance/check_icons.py`.
- **Texts for people** (2026-10-29): every client groups functions by **area** and shows people's words, never module
  names or prompt text: `hestia_common.areas` (`AREAS`, `area_of`, `for_people`, `module_label`). A tool may declare
  `summary` (`MCPTool(summary=…)`) for the one-line text people read; agenda titles and plugin titles use people's names.
- **Look per browser**: colour theme × style (Classico, Vetro, Netto) with knobs for corners, borders, transparency and
  animations, all tokens on `<html>` (`Hestia-WebUI/frontend/DESIGN-SYSTEM.md` § Styles); plugins follow through the tokens.

Applies to every user-facing Telegram delivery path (chat replies, tool results, notifications, questions):

1. **Calm visual grammar** (`telegram_bot/ui.py`): tone dots 🔴🟠🟢🔵 only on a title line, one emoji per area only on area buttons and result titles, 👍/👎 for the vote, nothing else. Module tool titles carry no emoji (`tools/governance/check_telegram.py`).
2. **Results without the model**: a tool result is drawn by the client (module `display` block, else generic renderer); Oracle never formats command output. Never raw JSON, ids, exception text or module names; **no "n/d"** (omit empty fields).
3. **Every function reachable**: a new module tool appears in Telegram by itself (area from its `telegram_group`, else module); declare `telegram: {section, primary, summary}` to place it well. Arguments are asked in words from the input schema, never `key=value`.
4. **One message per interaction**, edited in place; split only above 4000 characters.
5. **HTML parse mode**: all rich user-facing output uses HTML. No markdown bold (`**`) inside HTML content.
6. **HTML resilience**: client renderers must normalize non-Telegram tags (for example `<em>/<strong>`) to Telegram-compatible tags before send; on Telegram parse-entity failure, retry the affected part as plain text.
7. **Buttons survive restarts**: callback data are short persisted ids; an old message's buttons answer with a fresh menu.
8. **Menus are configuration** (`telegram.menu.layout`, Themis): change areas, labels, order and primary actions without code.
9. **Owner target**: services never hold the owner's chat id. They notify `target: "owner"`; Telegram resolves it
   to its first `ALLOWED_USER_ID`.
10. **Notifications are global**: a client receives Hermes notifications by declaring
   `capabilities.notify_endpoint` on Hub (contract `ClientNotifyRequest` in swagger). Hermes never hardcodes a
   client; nobody else sends to the user's clients.
11. **Document replies**: when Oracle responds to a file attachment, the reply follows the same NDJSON stream contract as text chat. Status frames show as typing indicators; the `final` frame is rendered as HTML and split by `build_chat_messages()`.
12. **Chat reactions** (dossier `docs/work/2026-11-06-living-hestia`): Oracle's `reaction` frame is Hestia's emoji on the owner's message; clients that can show reactions draw it (Telegram natively), and send the owner's reactions to her messages to Oracle `POST /api/chat/reaction`. Chat reactions are real emoji (chat content); UI chrome keeps stroke icons. A spoken turn (live voice, voice note answered aloud) sends `spoken: true`.
13. **A chat turn survives the client** (dossier `docs/work/2026-11-27-chat-turn-survives`): Oracle runs every chat/document turn on its own (`live_turns`); a client that leaves, times out or reconnects never stops it, the owner's message is saved when the turn starts and the answer (with its reasoning frames, Archive `chat_history.steps`) when it ends. Clients come back with `GET /api/chat/live` + `/api/chat/live/stream?offset=` and ignore `heartbeat` frames; only `POST /api/chat/stop` («Stop») stops a turn. A client whose stream breaks follows the turn again and, when it is no longer live, shows its saved answer (Telegram: up to 10 minutes).
14. **Name and proactivity** (dossier `docs/work/2026-11-12-identity-and-proactivity`): the assistant's name, she/he and the owner's name are personal settings (`themis.personal.*`); prompts that speak to the owner use the tokens of `hestia_common.identity`, never a fixed name. The assistant may write first: Athena decides when and why (window `athena.talk`, `athena.talk.max_per_day`), Oracle writes (`/api/chat/opener`), Hermes delivers (`_chat: true`, shown as chat text, never retracted). Life observations still reach the owner only in the evening recap. **Proof before proposals, no dice** (dossier `docs/work/2026-11-13-observe-first-then-propose`): Athena proposes an improvement or a setting change only after days of observation and the same finding on several different days (`athena.evidence.*`; faults and «Pensa ora» never wait), and she writes first when her drive to talk (silence, things to say, answers received, how long she has known the owner) reaches `athena.talk.eagerness`, never at a random or fixed time. The owner sees both in the existing page Pensieri (card «Sta raccogliendo prove» in Sistema, tab «Ti scrive»): what a module shows the owner is in the owner's language, the hidden lines for the model never leave the module.
13. **One identity, one composer** (dossiers `2026-11-06-living-hestia`, `2026-11-12-prompt-for-every-situation`): `prompt_config.system_identity()` (persona + style + language rule) is the system prompt of every path that speaks to the owner: chat in any mode, tool calling on any provider, the external agent, the assistant inside another AI, and texts a module asks for with `voice: true` on `/api/llm/generate`. No prompt may give the model another identity or add those blocks again; tool rules join only where the turn has tools. That owner-facing prompt is written in full, never compacted (dossier `2026-12-14-oracle-system-prompt`): persona with identity, backbone, memory used with measure and care; style and formatting; tool rules 1-11 (untrusted content, searches on today's facts, confirmation before irreversible steps). A module that writes to the owner sends what to say and the data, never its own «Sei …». **Oracle does not know the client**: the answer format (Telegram HTML, Markdown, speech) is sent by the client in `client_instructions`. **Hidden text is English** (prompts, labels, injected context); the answer follows the language of the owner's latest message, and what she writes on her own (notifications, recaps, the first message, formatted results) follows the one personal setting `themis.personal.language` (`{owner_language}`; a module prompt never names a language, dossier `2026-11-14-personal-language`). **Backend English, people texts translated** (dossier `2026-11-14-english-backend`): tool and field descriptions, `response_prompt`, module manuals and every internal prompt are English in the code; the fixed texts a person reads come from `hestia_common/locales/<lang>/` through `hestia_common.i18n`, never from the model-facing description. Fixed texts in code are written once in English and pass through `hestia_common.i18n.t` (imported as `tr`): the English source is the key of `locales/it/messages.json`, a missing translation shows the source (rule 15); a module-level constant is translated where it is used. Settings are translated once, where Themis serves them (`settings_client.translated`); tool texts fall back lang → English → Italian; every module that shows fixed texts calls `settings.follow_personal()`; error `detail`s, notices and cards of every module are fixed texts too (technical strings and text for the model never are). The WebUI and every plugin use the same catalog: `index.html` loads `/api/webui/i18n.js` (Themis `/api/settings/i18n`) before any bundle, the shell writes `tr('Testo')` / `{{ 'Testo' | tr }}`, a plugin `tr` from `@hestia/webui-sdk`. Languages: Italian and English. The standard for every module (examples, gate `tools/governance/check_i18n.py`, how to add a language): `docs/LANGUAGES.md`. Modes change only the reasoning: Quick off, Thoughtful on, CoT deep.
15. **All code English, one catalog** (dossier `docs/work/2026-11-14-english-backend` v2.0, Marko 2026-11-16): prompts,
   hidden text and every source text are English; people texts are wrapped in `tr` and their Italian lives only in
   `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at import or registration (manifests,
   capabilities, agenda rules, settings, areas) are plain English translated at the edge (`i18n.localize`,
   `settings_client.translated`). Every module follows «Language» (`follow_personal()`). Standard: `docs/LANGUAGES.md`.
   **No Italian in the code, ever** (owner 2026-11-19): ids, keys, routes, stored values, comments and logs are English
   too; the gate `tools/governance/check_english.py` (precheck and CI) fails on any Italian word outside `tr(…)`.
   **No module names for people** (2026-11-28): a text a person reads never names a module («Not available», never
   «Athena not reachable»); the gate `tools/governance/check_module_names.py` (precheck and CI) scans the `tr()` texts of
   the WebUI and every plugin; `check_settings_texts.py` does the same for the settings modules declare (also: every
   text translated, a help line on every base setting). A knob only a developer touches is declared `technical=True`: it
   lives in Settings › Technical settings, never on the Settings page (2026-12-14).
   The System part of Settings is in chapters by activity (WebUI `activities.ts`); a choice that drives several
   knobs is a preset or one enum (e.g. `argus.remediate.mode` tell/ask/alone), never two switches that cancel each other. Every plugin page uses the SDK `hxk-page-head` and `hxk-empty` (one page pattern,
   `Hestia-WebUI/frontend/DESIGN-SYSTEM.md` §9).
   **One search for everything** (2026-11-28): a module with data the owner looks for declares a search provider
   (`plugin_client.search` / `ModuleKit.search`, answers with `hestia_common.search.results`); the WebUI box (Ctrl+K)
   asks every provider in parallel with a short timeout. No module draws its own «find anything» box.
   **Pages tell, the WebUI reacts** (2026-11-28): after an action succeeds a plugin page calls `host.event(kind, data)`
   (`mood_logged`, `workout_done`, `deadline_done`, `budget_over`); the WebUI's fixed rules (no model) choose the mascot's
   reaction (`cheer · proud · comfort · nudge`, 15 s quiet time). A page never draws a reaction or names a pose; the
   mascot never knows which page spoke.
   **Seasonal effects** (2026-12-22): Aphrodite says which one, the client draws it with one engine (2027-01-01, WebUI
   `layout/effects/`) for as long as the home is open: behind the words, out while the owner writes, off with «reduce motion». An effect is
   data for that engine, never a second one, so blocks, pointer and characters react to all of them (only the fireworks of the new year, on one canvas, in `layout/fireworks.ts`).
   **One grid for the blocks** (2027-01-01): `<hx-board>` (WebUI `ui/board.ts`, a plain custom element any plugin page can use) places, moves and
   resizes the blocks of every page; the arrangement is the owner's (`webui.look.boards`), one for each width. A page says only what a block
   asks for at first; it never builds a second way to arrange blocks.
   **Characters move by themselves** (2026-12-22): how they look is Aphrodite's (`GET /now`), how they move is the client's
   (WebUI `layout/characters`: a small game engine, no model). A model only gives orders in one
   grammar (`hestia_common.stage`: a hidden marker in the chat answer, or Aphrodite's `POST /direct` a few times a day), the
   client does what it can and ignores the rest; the characters never press or move anything on the page and never rest in front of words or buttons (2027-01-01). All of a role have the same height and the same area to click, whoever drew them. They are never in
   the way: at rest most of the time, still while the owner writes, few steps a second when nobody moves, none with the tab hidden, hidden from their own menu. No strip of the page is theirs, and they are not drawn in the Chat on a phone. A client without a page (Telegram) gets
   the same orders as stickers (`GET /api/appearance/sticker`).
   The ready-made ones are drawings shipped with Aphrodite (a woman in a black suit, eight invented creatures) bent and redrawn by
   `tools/mascot_art/`: no image model is needed to show them.

## Logging Contract (Global Observability)

1. All services must use `hestia_common.logging_utils.setup_service_logging(service_name)` for uniform setup.
2. Endpoint access logs (`uvicorn.access`) are downgraded to `TRACE` level (5) and reformatted to `event=http_access client=X method=X path=X status=X` — they never appear at `INFO` or `DEBUG`. Set `LOG_LEVEL=TRACE` to see them.
3. `LOG_HEALTH_ACCESS_MODE=off` by default — health-check probes do not produce access logs.
4. Every service exposes `GET /api/logs/level` and `POST /api/logs/level` for runtime log-level control (no restart needed). `POST` body: `{"level": "DEBUG"}`.
5. Logs must be actionable — include the data that helps diagnose issues (lengths, truncation status, entity IDs).
6. Routine keepalive success logs must be `DEBUG`; `INFO` is reserved for state changes (created/updated registration, forced refreshes, startup milestones).
7. Oracle: `INFO` = per-call stats (model, provider, thinking, turns, tools, tokens, answer_len, total_ms). `DEBUG` = full chat transcripts + tool call params/results.

## Failures, Long Jobs and Secrets in a Page (Global UX Contract)

Dossier `docs/work/2026-12-31-faults-of-1-2-0`; every rule has its gate in `tools/governance/`.

1. A failure says its cause in words and offers what solves it; «try again» alone is not an answer. Modules use `hestia_common.failures`
   (`{detail, problem, retry}`), the site `core/why.ts`; the Hub's refusals carry `problem` (`off`, `slow`). Where waiting helps, the page asks again by itself.
2. A job that takes long is a `hestia_common.long_job.LongJob` with its GET, drawn by `<hxk-job>`: step, numbers, last time, next time, error in words.
3. A secret never leaves its field unless the owner removes it: `<hx-secret>` / `<hxk-secret>`; the server tells only the last four characters.
4. What a page could not read is told as missing, never as empty. Without network the last copy is shown with its date.
5. A module with detail pages declares them for use without network (`on_device(each=[each_of(…)])`).
6. A service tested is tested for what it is: Ollama answers with its list, a model not there is «missing», not «down».
- A menu or a panel opens beside its button, under it or above it, and is always whole inside the window (WebUI `ui/beside.ts`).

## Startup Readiness Contract

1. Services must wait for Hub readiness before initial Hub registration.
2. If a service has strict startup dependencies (for example Scout requiring Archive/Hecate presence in Hub), it must wait for those dependencies to appear in Hub registry before entering its main processing loop.
3. `STARTUP_WAIT_TIMEOUT_SECONDS=0` means wait indefinitely (default), so transient boot ordering does not produce false failure storms.
4. Startup wait checks are generic and shared (`hestia_common.startup_utils`) rather than hardcoding peer-specific logic per service.

## Registry Propagation Contract

1. Registry change propagation is push-first through Hub events (`hub.registry.changed`) and registered webhooks.
2. Polling is fallback-only (hybrid/poll modes), never the primary update path when push webhook support exists.
3. Telegram's tool catalog refreshes on Hub's `registry-changed` push (`POST /api/events/registry-changed`).

## Communication Policy (Hub Gateway — Mandatory)

Hub is THE single gateway for all inter-service communication. Every service knows exactly one address: `HUB_API_URL`.

1. **All inter-service HTTP calls go through Hub routing**: `{HUB_API_URL}/route/{service_name}/{path}`.
2. **No peer service URLs allowed** — env vars like `ARCHIVE_URL`, `HERMES_URL`, `ORACLE_URL`, `MCP_API_URL` are forbidden. Remove them.
3. **Hub routing modes**:
   - Unicast: `/api/route/oracle/api/chat` → one service
   - Multicast: `/api/route/oracle,argus/api/logs/level` → listed services
   - Broadcast: `/api/route/*/api/logs/level` → all registered services
4. Services register on startup and are health-checked by Hub.
5. If one instance goes offline, callers continue through Hub to next healthy instance.
6. External host-only helpers (like Atlas) must still be consumed via Hub route API.
   - Atlas route example: `/api/route/atlas/api/fetch/html`

## Service Template Generator

Use the root generator to scaffold new services with the same object-oriented registration contract:

```bash
create-service.bat <name> [core|module|integration] [port]
```

This creates:
- `Hestia-<Name>/app/main.py` with `HestiaServiceBase` (registration repeated every minute, logs, home-only web pages)
- `Dockerfile`, `docker-compose.yml`, `requirements.txt`
- `.env` prefilled with standardized `SERVICE_TYPE`, `SERVICE_TAGS`, and Hub URL

## Known Gaps (honest status)

- Hephaestus *remediation* (`/api/hephaestus/remediate*`): rollback is metadata-only (no real revert); real code
  changes go through **Forge**, which has true git branches, merge and revert.
- Metis `benchmark_run` returns `not_implemented`; LoRA training launches your external script (`Hestia-Metis/TODO.md`).
- Embedding model must produce 768-dim vectors (Archive `Vector(768)`); other sizes are stored/searched without vectors (logged).
- Iris reads a conversation by the id of the mailbox; what is not an id is looked up as a subject.
- Hub registry is in memory: every service (Python ones, Hermes, the .NET WebUI) re-registers every 60 s, so it comes
  back after a Hub restart; the Hub shows a service offline after 180 s without a registration. Hermes and the WebUI
  missed this until 2026-10-19 (found by the cloud test bench, `docs/work/2026-10-19-cloud-test-bench/`).

## Text from outside and secrets (GitHub security checks)

GitHub analyses every pull request (CodeQL). Rules that keep it quiet (dossier `docs/work/2026-12-23-github-notices`):

- a regular expression on text from outside (mail, statements, chat, notifications) must take linear time: no `\s*` or
  `.*` next to something that matches the same characters; collapse the spaces first (`" ".join(text.split())`), exclude
  the opening character from the repeated class (`<[^<>]+>`), or use `find`/`split`;
  a run read from its middle too (`\d+\s*m`, `\s*,`) starts only at its beginning: `(?<!\d)\d+`, `(?<!\s)\s*`;
- a file path is never built from a typed value: pick the entry from the folder's list;
- a log line says how many secrets or fields, never which; a secret has one place;
- an answer, a page included (Google's sign-in), never carries the raw text of an exception: `hestia_common.errors.why(exc)` keeps the message of an error
  raised on purpose and says only the kind of the others (`ConnectionError`); the whole error goes in the log. It holds for
  the 5xx answers too: a database error would carry the SQL;
- a wrong date or an enormous number sent by a caller is a 422, not a 500: every service calls
  `hestia_common.input_errors.accept(app)` right after `FastAPI(...)`, and so are words where a number goes; every other `ValueError` stays a fault of ours;
- the ports of the modules answer to programs and to pages of home only: every service calls
  `hestia_common.web_origin.accept_home_pages(app)` (module_kit does it), never `CORSMiddleware` with `*`;
- «nothing found» and «I could not read it» are two different answers: a store that does not answer is an error (502/503,
  the work waits and is tried again), never an empty list, or known things are told as new and waiting ones are lost;
  a page made of many parts shows the ones it has and says that one is missing (`missing`, `unread`); a call to another
  module that nobody answers is the caller's 502/503 with a sentence, never a bare 500;
- in the WebUI backend a value that came from a request is logged with `LogText.Line(value)`: always one line, what a new device says of itself too;
- HTML becomes text with `DOMParser`, never with a `replace` of the tags.

## Files given by a person

Which type a file is and whether the assistant can read it is decided by `hestia_common.file_kinds` alone (chat, Documents page,
Telegram). A file goes to the model as it is or as its words, never dropped: a step that cannot open it fails and the next one goes
on; what nobody could read is not archived. A search of the documents covers all of them, whatever the conversation they came from.

## Numbers typed by a person

A module reads a typed number with `hestia_common.typed_numbers.typed_number`: a dot followed by exactly three digits separates the
thousands («350.000»), any other single dot or comma is the decimal one («82,5»). Values that come from the model or from another
program keep the dot as decimal and do not pass through it (dossier `docs/work/2026-12-23-typed-numbers`).

A conversation is never deleted by the system: history compaction adds a summary for the model and the owner still
reads every message; «New conversation» only starts another one, and «Delete» is the only door that deletes
(dossier `docs/work/2026-12-23-full-review`). Numbers for people are written with `hestia_common.display` (`number`, `money`, `localized`) and
`toLocaleString(locale())` in the pages, never with a fixed comma.

What a person or a model fills in a form of a module goes through `module_kit.number(value, what, low=, high=)`: `None` when
empty, a refusal in plain words otherwise. A name becomes a key with the letters of every alphabet (`\w`), never only `a-z`.
A module writes to Archive only the fields it changes, never the whole record it read some time before.

## Dependency and Flow Map

See [`architecture-and-flow-map.md`](../architecture-and-flow-map.md) for a concise dependency graph and end-to-end data flow map.

**Phone app** (2026-12-24): phone and tablet open one fixed https address (GitHub Pages, only the empty app, never data);
the app reaches Hestia at home (`http://hestia.local:19015`, browser permission «local network») or through the tunnel.
Expenses, costs and bank data are never kept on a device. Every device is recognised once (WebUI, «Devices and access»).
Only the site's own 401 (`access: "refused"`) sends a device to the login page: a module's 401 passes through and never does.
A new device is let in by a yes of the owner (a page already open, or the right number on Telegram); with an authenticator
linked it also types its code, once. The buttons of a notice act through Hermes and Hub on endpoints of the internal network only.
A notice whose buttons are only an offer says `_optional: true`: it is not counted among those waiting for an answer.
A module declares what a device may keep and what may be done without network (`on_device` in its manifest); without it
nothing stays. What its pages read when they open goes in `ready`: the app takes it by itself, also for tomorrow, and a page
draws as done what still waits (`host.waiting()`). A module whose writes may wait takes «now» and «today» from `hestia_common.occurred`, never from the clock.
Pictures of the modules that declare it are kept too (300 MB, the oldest leave first), and leave the device at logout.
The app of phone and tablet takes its pages from the installed Hestia and follows only addresses signed by her
(`Hestia-WebUI/hestia-webui.md`, «Phone app»). It tries home by name and by number, and gets the new address of the tunnel by
itself after a restart; the link to give for a phone is the site's `/connect` (2026-12-31).
**Page of the installation (2027-01-01)**: `install.sh` / `install.ps1`, launched by a person, serve `installer/page.html` with `installer/server.py`
(Python's own library, port 19099, before Docker exists; on Windows without Python its small package is unpacked aside). The server runs the same
script again with the answers and `HESTIA_PAGE_DIR`; that run tells it what happens (`tell` / `Tell`: `step`, `fix`, `problem`, `ready`, `note`, `done`). A new
question or a new remedy = one entry in the page plus one `tell`. Who enters: this computer, or the code of the terminal. Test: `tools/release/page_check.py`.
Dossier `docs/work/2027-01-01-everything-from-the-page`.
**Ports**: a module's port is published on `127.0.0.1` only, always; the home network sees the site (`19015`) and the
Hub's door for linked machines (`19031`). The site is also on https, served by the WebUI itself with the certificate of home
(443, or `19443` when taken; never a proxy in front). A program outside that must tell something (the phone: `/api/webui/phone/<key>`) enters
by the site with a key of its own, checked by the module that keeps it. A new service follows the same rule (test in `Hestia-Hub/tests`). Dossier `docs/work/2026-12-24-app-on-phone-and-tablet`.

**Atlas alone linked (2026-12-31)**: `Hestia-Atlas/link.py` runs the Hub relay beside Atlas without Docker (`19041` local, `19042` on the home network with the key), next to a whole Hestia or without one. Linked from the site with a file to open (`/computers/link`, `install.ps1 -Helper`): dossier `docs/work/2027-01-01-everything-from-the-page`. Dossier `docs/work/2026-12-31-all-listing-data`.

**2026-12-31** (dossier `docs/work/2026-12-31-all-listing-data`, v3.0): Hecate also owns the free map services (`/api/gateway/maps/around`, `/api/gateway/maps/find`: ways and nearest services from OpenStreetMap); Scout asks it through Hub, only when the owner agreed. An answer of a model that takes minutes is prepared beside the page: the module answers `thinking` and the page asks again.

**Things bought (2027-01-01)** (dossier `docs/work/2027-01-01-day-food-training`): what a product or a supplement costs over time and where it is sold has one shape everywhere (`hestia_common.prices`, drawn by `bought()` of the SDK); what is finished, returned or stopped is never deleted, it stays with its period. Supplements are taken by group (`/api/food/supplements/groups/take`), the same groups for the coach, the path, the notices and Telegram.
