# Hestia Architecture and Flow Map

A quick, single-page reference for service roles, dependencies, and runtime data flow.

## Role Matrix

| Service | Role Type | Owns Business Logic | Owns Provider Runtime/Auth | Main Dependency Pattern |
|---|---|---|---|---|
| Hub | Core | No | No | Registry + routing for all services |
| Archive | Core | No | No | Persistent storage gateway; vector search ranked in Postgres (pgvector) |
| Oracle | Core | No | No | Uses Hub discovery and routes commands |
| Hermes | Core | No | No | Dispatches events/notifications (audio from Echo when the module wants voice) |
| Echo | Core | No | Speech engines only (keys `ECHO_KEY_<NAME>`) | The only caller of speech-to-text/text-to-speech; providers → chains → uses like Oracle; audio kept in Archive |
| Telegram | Interface | No | No | Telegram client: chat with Oracle, every module tool through configurable menus and guided actions, Hermes notifications, Mini App login check |
| WebUI | Interface | No | No | Web-based chat/file relay to Oracle, SignalR streaming |
| Hecate | Core Gateway | No domain logic | Yes (Google/Outlook provider runtime) | Provider-facing gateway; the one Gmail watcher (pushes new mails to Iris) |
| Chronos | Domain (Calendar) | Yes (calendar workflows + assistant agenda) | No | Routes provider calendar calls to Hecate; owns the assistant agenda |
| Iris | Domain (Email) | Yes (email workflows) | No (gateway-mediated when needed) | Email-domain APIs and commands; dispatches incoming mail to module subscriptions |
| Scout | Domain (Real Estate) | Yes (listing extraction/ranking) | No | Gets listing mails by push (Iris subscription) |
| Hercules | Domain (Fitness) | Yes (gym coach) | No | Archive store, agenda job + Hermes for reminders, WebUI plugin |
| Hygieia | Domain (Self care) | Yes (products, routines) | No | Archive store, agenda job + Hermes for reminders, WebUI plugin |
| Wardrobe | Domain (Wardrobe) | Yes (pieces, outfits, suggestions) | No | Archive store + blobs, agenda + Hermes, WebUI plugin |
| Plutus | Domain (Finance) | Yes (expenses, budgets, statements) | No | PayPal mails by push (Iris), statement PDF via plugin or chat (Oracle hand-off), Archive `finance-store`, agenda + Hermes, WebUI plugin «Expenses» |
| Apollo | Domain (Images) | Yes (flows per purpose, job queue) | Yes (remote ComfyUI, linked from Connections) | The only caller of image generators; ComfyUI websocket push; images in Archive blobs; `callback` push to the requester |
| Aphrodite | Domain (Appearance) | Yes (which look is on) | No | Profiles, characters (assistant's figure, pet), per-client choice; today's moment pushed by Chronos; asks pictures to Apollo; clients read `/now` |
| Lares | Domain (House) | Yes (devices, quick actions) | Yes (Home Assistant, linked from Connections) | The only caller of Home Assistant; websocket push of state changes; presence signal `home.present` |
| Hera | Domain (People) | Yes (cards, gifts, contacts) | No | Dates as Chronos special events (stable keys), gift ideas on `special_moment`, agenda + Hermes |
| Demeter | Domain (Nutrition) | Yes (diet, meals, supplements) | No | Coach of the weekly plan (tag `coach`), kcal estimates through Oracle, Archive `food-store` |
| Calliope | Domain (Documents) | Yes (HTML → PDF/Word/Excel + check) | No | Files in Archive blobs, tool `document_create`, file under the Telegram card |
| Kairos | Domain (Deadlines) | Yes (recurrence, advice, proposals) | No | Mail push (Iris) → proposals confirmed via Hermes, calendar mirror (agenda events), daily notices |
| Psyche | Domain (Mood) | Yes (summaries, insights, signals) | No | Oracle quiet capture from chat (capability `mood_capture_endpoint`, no confirmation), recap piece, evening check-in via agenda + Hermes, weekly metrics for Athena |
| Themis | Core | No | No | Settings registry; pushes values (and followed personal values) to modules |
| Argus | Core Organ | Yes (monitoring/remediation intent policy) | No | Reads health/logs and emits remediation intents |
| Hephaestus | Core Organ | Yes (remediation + Forge self-development) | No | Policy-gated remediation; Forge codes/tests/merges Hestia itself |
| Athena | Core Organ | Yes (proactive advisory cognition: Sistema track idle retrospective, Vita track life reflection on module signals) | No | Advisory hints for Oracle; improvement hand-off to Forge; life observations for the daily recap |
| Atlas | Shared Integration | No domain logic | No | Host-side fetch helper routed via Hub |
| Metis | Core Organ | Yes (dataset curation, benchmark, training orchestration, usage log) | No | Builds datasets from feedback, runs benchmarks, orchestrates LoRA training; usage log → «Now» and «Discover» (Archive `metis-store`); chat turn traces for the training dataset (Archive `dataset-store`) |
| Dummy | Test Module | Generic integration testing behavior | No | Deterministic target for routing/policy/execution tests |
| MCP | Core Gateway | No tool-ownership (aggregates) | No | Hestia's one MCP server: every client (Oracle, Telegram, WebUI, external AIs with an access) lists and runs tools here; owns external accesses |
| Swagger | Documentation Aggregator | No | No | Canonical API contract surface (`swagger.yml`) |
| Shared | Shared Library | No | No | Common runtime/logging/startup helpers for services |

## Single Entry Point Rule (Provider Access)

1. Google and Outlook provider runtime/auth lifecycle are centralized in Hecate.
2. Domain services do not own direct provider SDK/OAuth runtime in their service boundary.
3. Domain APIs remain domain-owned:
   - Chronos owns calendar business operations.
   - Iris owns email business operations.
4. Modules get mail only by push: they subscribe at Iris (`hestia_common.mail_client`); nobody polls Gmail or logs in by IMAP.

## High-Level Dependency Graph

```mermaid
flowchart LR
    TG[Telegram UI] --> OR[Oracle]
    WU[WebUI] --> OR[Oracle]
    WU --> HUB[Hub]
    OR --> HUB[Hub]

    HUB --> HE[Hecate Gateway]
    HUB --> CH[Chronos Calendar Domain]
    HUB --> IR[Iris Email Domain]
    HUB --> SC[Scout Real Estate Domain]
    HUB --> PL[Plutus Expenses Domain]
    HUB --> EC[Echo Voice]
    HUB --> NEW5[Apollo · Aphrodite · Lares · Hera · Demeter · Calliope · Kairos]
    HUB --> AT[Athena Advisory Engine]
    HUB --> AG[Argus Monitoring]
    HUB --> HP[Hephaestus Remediation]
    HUB --> MT[Metis Improvement]
    HUB --> MCP[MCP Tool Gateway]
    HUB --> DU[Dummy Test Module]
    HUB --> AL[Atlas Fetch Gateway]
    HUB --> AR[Archive]
    HUB --> HM[Hermes]

    CH -->|provider calendar ops via Hub route| HE
    IR -->|provider mediation when needed| HE
    HE -->|new mails push| IR
    IR -->|doorbell for subscribed mail| SC
    IR -->|doorbell for subscribed mail| PL
    OR -->|chat attachment hand-off| PL
    OR -->|papers sent in chat| NEW5
    IR -->|doorbell for subscribed mail| NEW5
    CH -->|special_moment push| NEW5

    HE --> GP[Google Provider Runtime]
    HE --> OP[Outlook Provider Runtime]

    OR -->|advisory context| AT
    AT -->|bounded hints| OR

    AG -->|remediation intent| HP
    HP -->|maintenance execution policy gated| DU

    SC -->|optional page retrieval| AL

    CH --> AR
    IR --> AR
    SC --> AR
    PL --> AR
    OR --> AR

    MT[Metis Improvement] --> AR
    MT --> OR
    AT -->|improvement hand-off| HP
    AG -->|recurring error fix| HP
    HP -->|LLM turns /api/llm/chat| OR
    AT -->|weak spots| MT

    SC --> HM
    PL --> HM
    CH --> HM
    OR --> HM
    AG --> HM
    MT --> HM
```

## Runtime Placement

| Node | Services |
|---|---|
| Raspberry Pi (always-on) | Hub, Archive, Oracle, Telegram, WebUI, Hecate, Hermes, Chronos, Iris, MCP |
| Main PC (best-effort) | Scout and other domain modules, Echo (voice engines), Metis, local LLM/runtime helpers |
| Host utility (outside Docker) | Atlas |

## Coverage Checklist

- Core: Hub, Archive, Oracle, Echo, Hermes, Telegram, WebUI, Hecate
- Domain: Chronos, Iris, Scout, Hercules, Hygieia, Wardrobe, Plutus
- Organ services: Argus, Hephaestus, Athena, Metis
- Utility/support: Atlas, Dummy, Swagger, Shared, MCP

## Practical Flows

### Model call deadline flow (dossier `docs/work/2026-11-18-real-test-problems` A)
1. Module → Hub `POST /api/route/oracle/api/llm/generate` with `timeout_seconds` → Hub adds `X-Hestia-Deadline` (now + timeout).
2. Oracle LLM bus: the call waits for the local worker; deadline passed while waiting → not run, `504` to the caller.
3. The owner's chat arrives while a background call runs → that call is stopped (Ollama connection closed), the owner
   is served, the stopped call runs again after.

### Calendar flow
1. Oracle/Telegram triggers calendar action.
2. Chronos handles calendar domain logic.
3. Chronos routes provider-facing calls to Hecate.
4. Hecate executes against Google/Outlook runtime.
5. Chronos persists normalized state in Archive and emits via Hermes when applicable.

### Email flow (search/send)
1. Oracle/Telegram triggers email-domain action.
2. Iris handles email domain API semantics.
3. If provider mediation/runtime is needed, flow is routed through Hecate.
4. A conversation: Iris `GET /api/email/threads/{thread_id}` → Hecate `GET /api/gateway/email/threads/{thread_id}` → Gmail by its id.

### Incoming mail flow (push, no module polls)
1. Hecate watches Gmail: Chronos job `hecate.mail_watch` (default 15 min, history API) or, when configured, Gmail
   Pub/Sub streaming pull (card «Gmail instant notices» in Connections; the job then stays as a safety net, `hecate.mail_watch_renew` daily).
2. Hecate → Iris `POST /api/email/incoming` with the new mails' headers.
3. Iris matches them against module subscriptions (`hestia_common.mail_client`, `/api/email/subscriptions`).
4. For each match Iris stores the full mail in Archive as a raw record under the subscriber's domain (deduped), then
   rings the module `POST route/<module>/<path> {owner, key, domain, count, reference_ids}`.
5. The module processes its unevaluated records (also once at startup, so nothing is lost while it was down).
   Subscribers: Scout (listings), Plutus (PayPal receipts). A bell that rings while Scout is working starts its cycle
   once more; a lower price on a known house → Scout → Hermes `entity.upserted` → «Price drop» notice.

### Chat attachment hand-off
1. A file sent in chat (Telegram/WebUI) → Oracle `/api/chat/document`. Its type is settled by `hestia_common.file_kinds.mime_of` (name first when the declared type says too little); not readable = 415.
2. Oracle checks modules' `attachment_handlers` (Hub capabilities: mime + words). Match → file stored as Archive blob
   (`owner_module=chat`) → `POST route/<module>/<path>` with the blob id → the module's `{handled, text}` is the reply.
3. No words matched → one look of the documents chain sorts the image or PDF among the handlers with `about` (receipt → Plutus, paper →
   Calliope, garment → Wardrobe, self care product → Hygieia), reads their `fields`, hands it over. Saved at once, with «Undo» and «Change
   place» (`changes` frame, tools `file_undo`/`file_move`, filing kept in `oracle-store`); unsure → the owner chooses the area.
4. No place or failure → normal document analysis. Example: Hype statement PDF → Plutus preview → user confirms;
   photo with «aggiungi al guardaroba» → Wardrobe recognises and saves the piece with its photo.

### Self-development flow (Forge)
1. User on Telegram: "aggiungi X" → Oracle (classifier: domain `system`) → tool `forge_develop` → Hub → Hephaestus.
2. Athena (idle retrospective) and Argus (recurring errors and recurring `[🔄]` fallbacks, with `title` + `origin`) also submit via Hub; the permission mode
   (`ask | auto | full_auto`, per group local/cloud) decides if coding starts alone.
3. Forge creates a git worktree + branch, runs the engine:
   - `local` / `cloud` → LLM turns through **Oracle `/api/llm/chat`** (Oracle owns providers and keys);
   - `claude` → Claude Code CLI inside Hephaestus.
4. Forge commits, runs the touched services' tests, notifies the user via Hub → Hermes → Telegram.
5. "approva sviluppo <id>" → merge (+ optional deploy, health check via Hub, auto rollback).

### Repair and undo flow (Hephaestus remediation)
1. Argus/Oracle/user → `POST /api/hephaestus/remediate` → runbook + consent policy → Hub → target module
   `…/maintenance/reconcile` (Archive deletes incomplete entities and keeps them in `trash:<task_id>`).
2. The reply's `details.undo_available` marks the task `undoable`.
3. «Undo repair» → `/remediate/{id}/rollback`: pending/failed → stopped; undoable → Hub → same module
   `…/maintenance/undo` puts the rows back; otherwise `nothing_to_undo`.

### Tool flow (one MCP for every client)
1. Each module declares its tools (`/mcp` or inline commands); Hub's discovery is read only by Hestia-MCP.
2. Oracle, Telegram and the WebUI call Hestia-MCP `/mcp` through Hub (`tools/list`, `tools/call`); Hestia-MCP builds
   the request with `hestia_common.tool_call` and routes it through Hub to the module.
3. External AI (Claude Code, Cursor…): WebUI `POST /mcp` with `Authorization: Bearer <token>` → Hub → Hestia-MCP
   `/mcp/external` → access check (Archive `mcp-access-store`, hashed token), scope, rate limit → only tools marked
   `"external"` → module with `X-Hestia-Access`; writes leave a silent Hermes inbox entry.
4. A fix made by an external AI: `forge_submit_branch` → Forge fetches the branch, tests it, asks the owner; merge
   and deploy only after the owner's approval.
5. OAuth AI (claude.ai, ChatGPT): `/mcp` 401 with `resource_metadata` → WebUI `/.well-known/oauth-*` →
   `/oauth/register` → `/oauth/authorize` (WebUI → Hub → Hestia-MCP parks the request) → browser to
   `/p/mcp/accesses?oauth=<id>` (WebUI login) → **Consenti** → code to the AI's redirect → `/oauth/token` (PKCE) →
   `hso_…` bearer on `/mcp` exactly like a token access; `refresh_token` rotates, a replay revokes the access.
6. External AI memory: `memory_note` (write access) → Hestia-MCP → Hub → Oracle `POST /api/memory/note` → Archive
   `/api/memory` (`durable_user_preference`, origin in `extra_data`); `memory_recall` reads them back. Page Memoria lists/forgets.
7. Hestia inside Claude (mod `claude-plugins/hestia`): band → `/hestia` or a first message that calls the assistant → Claude's MCP (OAuth, same door as 5) →
   `assistant_profile` → Hestia-MCP → Hub → Oracle `GET /api/assistant/profile` (persona + `oracle.chat.*` + memory
   digest) → one session section of Claude's system prompt; mode *off* refuses every Hestia tool at `tool.check`.

### Telegram flow (every function, no model in the menus)
1. Catalog: Telegram → Hub → Hestia-MCP `tools/list` (client `telegram`: input schema + `telegram_group` / `telegram`
   hints) + local actions; refreshed on Hub `registry-changed`.
2. Menu = defaults (data) + module hints + Themis `telegram.menu.layout` → bottom keyboard, Aree, area cards.
3. A tap starts a guided action: fields from the input schema (buttons for choices / `arg_picker`), confirmation for
   writes → Hestia-MCP `tools/call` → module → result card from the module's `display` block (Hestia-MCP keeps it
   only for Telegram), Telegram's own view for that tool, or the generic renderer; a field naming a thing is a list read
   from its module through Hestia-MCP; next-step buttons start other tools with preset arguments.
4. Reply / quote of a message + text → Oracle `/api/chat` with `quoted` (context for that turn only).
5. Emoji reactions: Oracle stream `reaction` → Telegram `setMessageReaction` / WebUI bubble; the owner's reaction →
   client → Oracle `/api/chat/reaction` (one history line). Owner turns also read Psyche `/api/mood/today`, Hermes
   `/api/notifications` and Metis `/api/metis/usage/recent` through Hub for the awareness lines.
6. She writes first: Athena loop (window `athena.talk`) → Psyche `/api/mood/today` + signals → Oracle
   `POST /api/chat/opener` → Hermes `/api/events/ingest` (`kind: athena.talk`, `_chat`) → Telegram chat text / WebUI
   chat + Notifiche; the owner's answer is a normal `/api/chat` turn (awareness line «Today you wrote to him»).
7. Mini App: «Open» / menu button → WebUI page with `#tgWebAppData` → WebUI `POST /api/webui/auth/telegram` → Hub →
   Telegram `POST /api/webapp/verify` (bot-token HMAC, owner only) → 12-hour session token.
8. Writing while she answers (dossier `docs/work/2026-11-18-real-test-problems` B): the client holds the text (one
   answer at a time per chat) and sends it as the next `/api/chat` turn; «Add now» → WebUI `ChatHub` `steer` / Telegram
   callback `cw:` → Oracle `POST /api/chat/steer` → the chat agent loop reads it at its next step → stream signal
   `chat.steer_taken {ids}` (not taken = sent next). WebUI «/» in the chat box → Hestia-MCP `GET /api/mcp/ui/tools` →
   `POST /api/mcp/ui/tools/call` (+ `tools/format`) → result in the conversation.

### Plugin flow (module pages and widgets)
1. A module with a UI declares its pages, widgets and quick actions (`hestia_common.plugin_client`) in its Hub
   registration capabilities; Hub merges them into `/api/discovery/catalog` (core modules `kind=core`).
2. Hub never registers with itself: it folds its own manifest into the catalog and answers
   `/api/route/hub/{api/ui/*, ui/*}` locally.
3. The WebUI loads each bundle through Hub and proxies the plugin's calls only under its `api_prefix`; core modules
   go under *Sistema* and their `auto` widgets build the *Sistema* dashboard.
4. `settings_panel` contributions are shown inside the module's own settings (*Impostazioni → Sistema → <module>*),
   e.g. Archive's «Backup».
5. A page may need a route of its module outside the prefix: the module serves the same handler under the prefix
   too (Chronos `/api/agenda/routines`, `/api/agenda/special`), never a wider proxy rule.
6. The WebUI shell uses the same doors: Metis (taps, «Now», «Discover»), Aphrodite (look of now), Hermes
   `/api/ui/push/*` (Web Push), Oracle `/api/ui/chats*` (conversation history and tags → Archive
   `/api/chat/sessions/*`); a suggested tool or an «Cancel» runs through Hestia-MCP `/api/mcp/ui/tools/call`.
7. «Search everything» (Ctrl+K or `/`): the WebUI reads the `search` contributions of the catalog and calls each
   provider through the same plugin proxy (`GET <api_prefix>…?q=`), in parallel, 2.5 s each; each group appears when
   it answers. Tab asks instead: WebUI `POST /api/webui/chat/quick` → Hub → Oracle `/api/chat` (Quick mode) in the
   browser's «Quick questions» conversation (dossier `docs/work/2026-11-27-webui-rethink` piece 3).
   Deleting a conversation: WebUI «…» → Oracle `DELETE /api/ui/chats/{id}` → Archive `DELETE /api/chat/sessions/{id}`
   (messages + title/tags/pin) and Metis forgets its saved turns. The model that answered travels with the answer:
   Oracle `final.model` → Archive `chat_history.model` → WebUI divider / Telegram line where it changes.
7. Training dataset (docs/work/2026-10-30-training-dataset): after each owner turn Oracle → Hub →
   `metis /api/metis/traces` (background) → Archive `/api/dataset-store`; Metis reads chat meta `training_off`
   (`/api/chat/sessions/{id}/meta`); a deleted or excluded chat → Oracle → `DELETE metis /api/metis/traces`. The
   `final` frame carries `trace_id`; Telegram/WebUI votes send it as feedback `interaction_id`.

### Assistant agenda flow (rules as data)
1. Modules register default rules in Chronos (`POST /api/agenda/register`, idempotent by key) at startup.
2. Windows: modules ask Chronos `GET /api/agenda/windows/{key}` before doing scheduled work (fallback if down).
3. Jobs/tasks: the Chronos agenda worker fires their action via Hub at the due time.
4. The user reads and edits the agenda from Telegram (move, pause, skip, cancel, run now); edits win over defaults.
5. The agenda (`source=hestia`) is separate from the user's calendars and never sent as user reminders.
6. Registered today: `hecate.mail_watch`, `hecate.mail_watch_renew`, `chronos.calendar_sync` (jobs); `athena.consolidation`,
   `athena.skill_curation`, `athena.thinking`, `athena.reflection`, `metis.training`, `forge.claude_nights`, `forge.claude_final`
   (windows); `metis.train.<job>`, `hephaestus.repair.<id>`, `argus.repair.<service>` (tasks); `forge.task.<id>`
   (events). Jobs keep a module-side fallback (Chronos down / job missing / stale) that never overrides a pause.
7. A rule a module no longer declares is retired by the module itself: `POST /api/agenda/retire {owner, keys}`
   (only rules it created; user items stay). Example: Scout retired `scout.email_cycle`.

### Routine and special-moment flow (dossier `docs/work/2026-10-24-whole-cindy-brainstorm` W2)
1. A routine is a Chronos agenda rule `routine.<…>` with an instruction: by time (job → `POST /api/routines/{key}/run`),
   by mail (Chronos subscribes to Iris; Iris rings `/api/routines/mail`) or by a module signal (`/api/routines/signal`).
2. Run: optional pre-check tool through Hestia-MCP (empty → stop) → Oracle `/api/chat` with origin `routine:<key>` →
   Hermes `routine.result` (or kept for the recap in Archive `chronos-store`). `NIENTE` = nothing sent.
   Page «Notices and planned things»: Chronos reads its agenda (routines + module rules with `params.tells`) and Themis (values in the
   sentences); words → Oracle `/api/llm/generate` → a proposal → the owner's yes → agenda or Themis.
3. Special events: daily job `chronos.special.daily` → Hermes `special.soon` / `special.today` → `special_moment` to
   modules declaring `capabilities.special_moment_endpoint` and to routines waiting for it.
4. Smart calendar: daily job `chronos.smart_calendar` → Hermes card «Sposta alle» (→ Chronos → Hecate update) /
   «Leave it». Registered jobs: `chronos.special.daily`, `chronos.smart_calendar`, `hermes.notifications.remind_pending`.

### Notification delivery details (same dossier, W2)
- Hermes rings only the client the owner used in the last `hermes.delivery.client_active_minutes` (Chronos presence);
  the others get the notification silent. When the WebUI rings, subscribed browsers also get a Web Push (`hermes-store`).
- Secret form: module event `_secret` → client form → Hermes `/api/notifications/{id}/secret` → Hub → the module.
  Hermes never stores or logs the values.

### Forge review, team and limit flow (same dossier, W3)
- Task run → tests → `reviewing`: Oracle `/api/llm/generate` (`forge.review`, evidence only) → blocking issues
  back to the engine once → `awaiting_review` with the review card. ≥ N services: `forge.plan` pieces first.
- Claude limit → partial commit `refs/forge/resume/<id>` → `waiting_limit` → agenda one-off `forge.resume.<id>` at the
  reset → Chronos → Hub → `POST /api/hephaestus/forge/tasks/{id}/resume`.

### Memory learning and performance flow (same dossier, W3)
- Athena consolidation → Archive memory + `athena-store` learning row; «Cancel» → Athena → Archive PATCH memory.
  Memory review → proposals → Hermes card → Athena apply/dismiss.

### Memories that fit a message (dossier `docs/work/2026-12-24-memory-by-meaning`)
- Chat turn → Oracle embeds the message → Hub → Archive `/api/memory/active` + `/api/memory/search/similar` → the «general»
  memories and those that fit → prompt.
- Start of Oracle or a turn that finds something missing → background thread: Archive `/api/memory/active`,
  `/api/documents/vectors/stale` → memory model → `PUT /api/memory/vectors`, `PUT /api/documents/vectors`.
- Argus monitor cycle → performance sample (Docker socket read-only, Hub `/health`, Archive `/api/blobs/usage` via
  Hub) → alert worker → Hermes. Atlas recipe broken → WARNING log → Argus log alert / Forge proposal.
- Telegram export/import: Telegram → Hub → each module `/api/transfer/*` (the client orchestrates, like the WebUI).

### LLM access rule
Only Oracle talks to LLM providers. Athena/Scout/Argus/Chronos use `/api/llm/generate` (`voice: true` for a text to
the owner: Oracle adds who speaks and the personal «Language»), Forge and Wardrobe use
`/api/llm/chat` — always via Hub. Callers name a `use_case` `<module>.<task>` (e.g. `scout.listings`, `athena.strategy`,
`forge.code`) and declare it in their Hub registration (`capabilities.llm_usecases`, `hestia_common.oracle_usecases`);
Oracle maps each use case to a named chain of provider/model steps (quota skip) and a brain mode (interna / esterna =
Claude Code or Codex with Hestia's tools over MCP), all chosen in the page Models, never env in the caller.
Every call becomes a usage row in Archive (`llm-usage`, panel Cervello → Uso). Outside the owner's chat its words go to `background-store` too: page «What I'm doing» and, through Athena, the diary.
Lists of models: site → Oracle `/api/ui/models/list` → the service itself (Models API, Ollama, the `claude` program's
handshake); «Update the list of models» → `/api/ui/models/list/refresh` → npm registry → a newer copy of the program.

### Module reminder flow
1. Agenda job (Chronos) calls the module's reminder check; the module decides (enabled, goal behind, once a day,
   weekly cap).
2. Module → Hermes `api/events/ingest` with `hestia_common.reminders.reminder_event` (domain `system`, `replaces`,
   `_link`); Hermes delivers to every client of the owner; an answer is routed back to the module.
   Subscriptions not readable (Archive down) → 503 and nothing dispatched: the caller sends the event again.

### Oracle offline flow (Oracle down)
1. Argus' monitor cycle sees Oracle down past `argus.oracle.grace` (60 s) → presence signal `oracle.offline` (Chronos
   overlay «⏳ Unavailable», effect `chat.reply = queued`) + one Hermes notice to every client.
2. Telegram/WebUI: a chat message Oracle does not accept → Archive `/api/chat-queue` + fixed «in coda» reply.
3. Oracle healthy → Argus clears the signal and closes the notice; Chronos sees `chat.reply` back to `live` and calls each
   client's `capabilities.chat_queue_drain` via Hub; each client sends each chat's queue to Oracle in one turn
   (`queued`, the model answers each, merges or asks), then Chronos runs the «While I was away» catch-up. A message
   Archive gives up on (`failed` after 5 drains) → the client sends one Hermes notice with its text to the owner.
4. Only fallback models left (Oracle `/health` `models=limited`) → signal `oracle.limited`, overlay «Limited»;
   `models=none` → same as down.
5. Any module down past `argus.repair.restart_after` → Argus → Hub → Hephaestus `/api/hephaestus/restart` (Docker),
   at most `argus.repair.max_restarts`, then one Hermes notice; incidents persist in Archive `argus-store` («Log»).

### Assistant question flow
Oracle tool `ask_user` → turn stops, `question` frame (`ask_…`, kept in Archive `oracle-store`) → client card/buttons →
`POST /api/chat/question-answer` → `resume.message` → the client sends it as the next chat turn of the same session.
SPEC `docs/work/2026-10-19-oracle-offline` (v3).

### Layered reflection flow
1. Domain modules (Hercules, Hygieia, Plutus, Wardrobe) evaluate their own data deterministically on every write and in
   the daily agenda job `<module>.signals` → `hestia_common.signals_client` → Archive `/api/signals-store` (signals +
   weekly metrics, via Hub).
2. Window `athena.reflection` (daily 18–20): Athena reads the store, links weekly series of different areas (Pearson),
   asks the modules for details (`GET /api/module/context?topic=` via Hub), one Oracle call (`athena.reflection`),
   relevance gate.
3. Accepted observations are stored (signals-store, `ref_id=athena`) and served as Athena's recap piece
   (`GET /api/module/recap`, «To keep an eye on»); no Hermes notice. Setting ideas → Themis proposal.
SPEC `docs/work/2026-10-20-layered-reflection`.

### Backup flow (Archive → Google Drive)
1. Chronos agenda job `archive.backup` (daily) → Archive `POST /api/backup/run`: `pg_dump` from one snapshot +
   manifest → `hestia_common.crypto` (passphrase `HESTIA_BACKUP_PASSPHRASE`) → Hub → Hecate
   `/api/gateway/drive/upload/*` into `.hestia/backup` (scope `drive.file`) → retention (Themis
   `archive.backup.keep_*`). Drive away → encrypted copy waits in the Archive volume, notice via Hermes.
2. Job `archive.backup_verify` (monthly) → download, decrypt, restore into `hestia_restore_check`, compare counts.
3. Rollback (WebUI Backup panel or `tools/hestia_backup.py`) → restore into `hestia_memory_restore` → migrate →
   compare → gate (503) → rename swap, old database kept as `hestia_memory_prev` for undo → new data epoch: module
   stores answer `epoch`, module mirrors (Hercules, Hygieia, Wardrobe, Plutus) reload. SPEC
   `docs/work/2026-10-20-backup-drive`.
4. Power cut: job `archive.safety_copy` (every 8 minutes) → Archive `POST /api/backup/safety` → `backups/safety/`. Ruined
   database: Hephaestus moves its files aside + `rescue.json` → empty database → Archive restores the newest copy.

### Guided setup flow («Benvenuto», dossier `docs/work/2026-10-30-one-click-setup`)
1. Installer → `.hestia-install/hardware.json` → browser `/setup` → WebUI `/api/webui/setup/*` → Hub →
   Hephaestus `/api/setup/*` (state in `Hestia-Hephaestus/data/setup.json`).
2. Models: `/setup` mounts `<oracle-models>` → plugin proxy → Oracle `/api/ui/models/*` (the same page of the settings):
   programs found on the PC's ports (`…/found`), a key → Hephaestus `/api/setup/connection-secret` writes
   `ORACLE_KEY_<NAME>` into `Hestia-Oracle/app/.env` → Oracle `setup/reload-keys` (works in a second), `…/services/{name}/test`
   → the untouched lists fill themselves (`model_start`) → Themis `oracle.chains` (actor user). «Next» → Hephaestus
   `/api/setup/brain/apply` → Oracle `setup/apply` (somebody can answer? then the missing Ollama downloads).
   Any listening model or voice: the same element → Echo `/api/voice/models/library*` → Hugging Face → `hestia_common.downloads`.
   Any other local model: `<hxk-models>` (setup and Models) → plugin proxy → Oracle `/api/ui/models/library*` →
   Ollama library, its registry and Hugging Face (names and sizes) + Hephaestus `/api/setup/state` (memory, disk) →
   Ollama `/api/pull` through `hestia_common.downloads`.
2b. Voice: `/setup` mounts `<echo-models>` → plugin proxy → Echo `/api/voice/models/*` (the page Voce itself, the same doors as Oracle's):
   programs found at home (`…/found`: Speaches/LocalAI `/v1/models`, Wyoming `describe`); a key → Hephaestus writes `ECHO_KEY_<NAME>` into
   `Hestia-Echo/app/.env` → Echo `setup/reload-keys` (re-create only as fallback) → `…/services/{name}/test` (its list read, no audio) →
   Themis `echo.chains` (actor user). «Confirm» → Hephaestus `/api/setup/voice/apply` → Echo `/api/voice/models/prefetch` (local models queued).
   «The models are ready»: WebUI `setup/brain/hello` → Hephaestus → Hub → Oracle `/api/llm/generate`
   (use case `hephaestus.setup`) → the assistant's first message shown on the page. «Listen» and
   «Try speaking»: the same element → Echo `/api/voice/models/preview|hear`.
2d. Cost elsewhere: page Consumption → Oracle `/api/ui/usage/elsewhere` → Archive `llm-usage-store/summary?group=day_part` × `price_list.py`.
2c. Connections (`hestia_common.connections`): setup screen «Your services» and the page **Connections** mount
   `<hxk-connections>` with every module that has `connection` contributions in the Hub catalog → WebUI
   `/api/webui/plugins/<module>/call/…` → Hub → the module's `GET {api_prefix}connections` (every service the same
   shape and step), `POST …/connections/{id}` and `…/{id}/test`. A typed secret → module → Hub → Hephaestus
   `POST /api/setup/connection-secret` → `<MODULE>_KEY_*` in that module's `.env` → Hub → module
   `POST /api/connections/reload-keys` (live, else container re-created). An address → Themis setting. Sign-in
   tokens stay in the module's `data/` (Google `google_token.json`, Outlook `outlook_token.json`, Garmin `data/garmin`).
3. Telegram: token → `Hestia-Telegram/app/.env` + re-create → one-time code on screen → the user writes it to the
   bot → Telegram (no owner yet) → Hub → Hephaestus `setup/telegram/claim` → `ALLOWED_USER_ID` → bot re-created.
4. Backup passphrase → root `.env` → `hestia_archive` re-created.

### Download flow (page «Download», `hestia_common.downloads`)
1. WebUI `/api/webui/downloads` → Hub registry (capability `downloads`) → each module `GET /api/downloads` via Hub.
2. Oracle: setup or tool `models_download` → job source `ollama` → Ollama `/api/pull` stream. Echo: `/api/voice/
   models/prefetch` or first use → source `http` (Range resume) / `whisper`.
3. Buttons → WebUI `POST /api/webui/downloads/{module}/{op}` → module `/api/downloads/{id}/{op}`. Failure or big
   finished download → Hermes `/api/events/ingest` → Notifiche.

### Machines flow (central + satellites, page «Machines»)
1. Central: WebUI `/api/webui/setup/machines/pair` → Hub → Hephaestus → Hub `POST /api/nodes/pair` → code shown with
   the one-line command.
2. Satellite installer `--join CODE --central IP` → central Hub `POST /api/nodes/join {code, name, address}` →
   token → satellite root `.env` (`HUB_UPSTREAM_URL`, `HUB_NODE_TOKEN`, `HUB_NODE_ADDRESS`) → starts hub (relay),
   echo, metis.
3. Satellite module → its Hub (relay) → central Hub `/api/registry/register` with `X-Hestia-Node-Token`, base URL
   rewritten to `<LAN IP>:<port>` → central routes to it first; every other call of the satellite's modules goes
   through the relay to the central Hub (Themis, Archive, Oracle stay there).
4. «Use its graphics card» → Hephaestus → Oracle `POST /api/llm/setup/machine` → Themis `oracle.providers.ollama.url`
   = `http://<satellite>:11434`. «Unlink» → Hub `DELETE /api/nodes/{id}`.
5. «From outside home» → WebUI `/api/webui/setup/tunnel` → Hub → Hephaestus `/api/setup/tunnel` → Docker API starts
   `hestia_tunnel` (cloudflared → `hestia_webui:19015`) in a background thread (phases start/download/address/ready/
   error; a missing image is pulled as a Hephaestus download, source `docker`); WebUI `PublicUrlService` ← `hestia_tunnel:20241/quicktunnel`.

### Update flow («Aggiorna Hestia»)
1. Chronos job `hephaestus.update_check` → Hephaestus `/api/setup/update/daily` → `git fetch` → newer tag (or
   `origin/main`) → Oracle `/api/llm/generate` (`voice: true`, notes in the owner's «Language») → Hermes event with `_question` «Installo?».
2. «Yes» (notification, page `/updates` → WebUI → Hub, or Telegram tool) → `/api/setup/update/apply` → git
   checkout → per changed service: restart, or new image (GHCR pull / SDK build) + re-create → Hub health → on
   failure checkout back + previous images → Hermes notice.
0. A merge on main passes «Hestia Tests» → GitHub `images.yml` → images of every module → tag and pre-release `vX.Y.N`, last (an official `vX.Y.0` deletes the builds before it).
   Apply, on ready-made images: new container settings, a new module or a new Hephaestus → a throwaway `docker:28-cli` container → `docker compose up -d --no-deps` of those modules.

### Google OAuth flow
1. "collega Google Calendar" → Oracle → Hecate `POST /api/gateway/auth/initiate/google` → link (loopback + PKCE).
2. Phone: the final `localhost` page fails (expected); user pastes the URL in Telegram → Telegram forwards it
   to Hecate `complete/google` via Hub (no LLM). Host browser: Hecate's callback completes it directly.
3. Token saved to `Hestia-Hecate/data/google_token.json`, provider registry reloaded.

### Voice flows (Echo)
1. Voice note (Telegram) or voice message (WebUI) → client → Echo `/api/voice/transcribe` (use `telegram.voice_note` /
   `webui.voice_note`, recording kept in Archive with the message) → the text goes to Oracle like a typed message.
2. «Ascolta» under a reply → Echo `/api/voice/speak` (kept with the reply; asked again → the kept audio).
3. Live («Talk», Telegram `/voice`): mic chunks → Echo `listen` stream (partial text, silence ends the turn) → Oracle
   chat as usual → answer text → Echo `say` stream → sentences played in order. No external live service.
4. Notification in voice: module setting `<module>.notifications.voice` → event `_voice` → Hermes publishes the text, then
   Echo `speak` (use `hermes.notification`, kept with the notification) → `update` with `voice` to the clients.
5. Audio inside a document → Oracle → Echo (use `oracle.documents`); Oracle has no speech engine.
6. Before any engine (W4): Echo voiceprint filter (uses in `echo.voiceprint.uses`: other voices → silence, also before
   the live end-of-turn check) + personal dictionary hint; a correction (`/dictionary/learn`) teaches new words.
7. Spoken diary (W4 B9): evening recap → button «Tell me about your day» (Hygieia piece action, `command`) → Telegram
   asks a voice note → Hygieia `/api/selfcare/journal/voice` → Echo transcribe (use `hygieia.diary`) → diary
   «Day» → reflection signal `diary`.

### Device feed flow (same dossier, W4)
- Garmin: agenda job `hecate.garmin.sync` → Hecate (garminconnect, tokens in its data folder) → `FeedPublisher`
  discovers `capabilities.feeds["wearable.daily"]` on the Hub → Hub → Hercules `/api/hercules/wearable` (activities,
  check-in) and Hygieia `/api/selfcare/wearable` (sleep); presence signal `wearable.woke_at` → Chronos.
  «Link Garmin» → Hermes secret form → Hecate `/api/gateway/garmin/login` (password never stored).
- Phone: MacroDroid → WebUI `GET /api/webui/phone/<key>` → Hub → Hecate `/api/gateway/phone/push` (token) → presence signals `phone.home`/`phone.charging`
  → Chronos; app notification → feed `phone.notification` → Plutus `/api/finance/phone` (transaction to review).

### Real-estate extraction flow
1. Iris rings Scout (`/api/scout/mail`) for listing mails already stored in Archive (`real_estate`).
2. Scout runs pre-parse (also the photo of each house, and the listing behind a `clicks.immobiliare.it` link: one
   request to the site, redirect not followed), dedupe, extraction, enrichment (the page, through Atlas).
3. Scout writes entities to Archive and emits events to Hermes. At its start it has the emails of an older reader reopened
   (Archive `read-again`): they give photos and missed houses, no events.
   A hidden house whose days are over, or a listing that answers 404/410 twice a day apart (to Atlas, or to the owner: extension →
   Atlas → `/api/scout/opened-page` with `status`; the first time it is only hidden), is deleted: Scout → Archive `/api/entities` with `replace`, status `forgotten`.

## Notes

- This file is a quick architecture map. Detailed endpoint contracts remain in each service `hestia-*.md` and in `Hestia-Swagger/swagger.yml`.

### Mood (dossier `docs/work/2026-10-30-mood-diary`)
1. Chat «Today I'm tired» → Oracle answers → background: gate `mood_clauses` → prompt `mood_capture_template` (or
   lexicon fallback) → Hub `registry/services` (capability `mood_capture_endpoint`) → Psyche `POST /api/mood/capture`
   (merge within 2 h) → notice `mood.saved` streamed after the answer. «Non segnarlo» → `/api/mood/capture/undo`.
2. Psyche → `signals-store` (signals + weekly `mood.avg`/`mood.energy`) → Athena reflection; recap piece «Mood»;
   agenda job `psyche.checkin` → Hermes question with one-tap answers → `POST /api/mood`.

### W5 modules (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`)
1. People: a card's dates → Hera → Chronos `api/special` (key `hera-<id>-<n>`) → lead notice and greeting by Chronos;
   on the day `special_moment` → Hera (gift ideas notice) and Aphrodite (the owner's own moments change the look).
2. Deadlines: Hecate → Iris → Kairos `/mail` (doorbell) → proposal card in Hermes → «Add» → agenda event
   `kairos.<id>`; agenda job `kairos.daily` → lead/today notices with «Fatto» (recurring ones roll on).
3. House: Home Assistant websocket → Lares mirror; the owner's person entity → presence `home.present` → Chronos
   state «Outside home» (declared by Hecate with `phone.home`). Commands: tool → Lares → HA REST service.
4. Images: tool or module → Apollo job → ComfyUI `/prompt` + websocket → `/history` + `/view` → Archive blobs →
   `callback` push (e.g. Aphrodite) or Hermes notice; tool answers carry `display.files` → Telegram photo.
5. Documents: tool `document_create` → Calliope renders, reopens and checks → Archive blob → `display.files` →
   Telegram document.
6. Nutrition: Demeter `/api/coach/needs` (supplements as slots, «with workout») → Chronos weekly plan; intake →
   `coach.done`; meal without numbers → Oracle `demeter.estimate` in the background.

### Texts for people and look (dossier `docs/work/2026-10-29-frontend-review-and-tests` v2)
1. Tool `summary` (MCPTool) → module `tools/list` → Hub catalog (`summary`, `telegram_group`) → Hestia-MCP
   `/api/mcp/ui/tools` and Metis `/api/metis/discover` add `area*` + text for people (`hestia_common.areas`) →
   WebUI «Commands» and «Discover» group by area; Telegram's menus use the same `AREAS`.
2. Look: Impostazioni → Aspetto → ThemeService (theme × style × knobs, localStorage) → tokens and
   `data-style/glass/motion` on `<html>` → Angular pages and plugin shadow roots (tokens inherit).
3. Language (dossier `docs/work/2026-11-14-english-backend`): Themis `themis.personal.language` → every module's
   `SettingsClient.follow_personal()` → `hestia_common.i18n` (process reader) → `tr("Text")` (English source) looks
   up `locales/it/messages.json` (missing → the English source) → Telegram buttons, cards, keyboard,
   commands, and every module's notices, error details and cards; Themis serves setting texts translated. Model
   text stays English in code; tool people texts come from `locales/<lang>/tools.json`. WebUI: `index.html` →
   `/api/webui/i18n.js` → Hub → Themis `/api/settings/i18n` → `globalThis.__hestiaI18n` → Angular `tr`/`| tr`
   and the SDK `tr` in every plugin; labels declared in English by the modules (manifests, capabilities, settings) are
   translated at the edge (`i18n.localize`, WebUI HTTP interceptor, Telegram); saving «Language» reloads the page.

### Core review 2026-11-27 (dossier `docs/work/2026-11-27-core-modules-review`)
1. Listing batch: Scout `entity.upserted` → Hermes row `batch/queued` (+ audience, filters) → settling window →
   one notification → row `delivered`; gave up → `failed`; Hermes restart → `queued` rows back in their batch.
   Same listing again: deduped, unless its price is below the last one told → new row with `previous_price`.
2. Agenda: Chronos worker → Archive `GET /api/calendar/items?source=hestia&exclude_statuses=cancelled,completed`
   (live rules only) → due jobs fired through Hub; one item → `external_ids=<key>`.
3. Tool call: client → Hestia-MCP `/mcp` (worker thread) → Hub → module REST path or `/mcp` (sync handler in a
   worker thread) — a slow tool never blocks another call nor the health check.

### Pages redesign 2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign`)
1. Calendar: page → Chronos `/api/agenda/calendar` → Archive calendar rows (every source) + special days + holidays → layers;
   a change → Hecate `/api/gateway/calendar/events` when the thing lives in Google/Outlook, then the Archive copy at once; a module's
   date gets there with `params.calendar` on its agenda event (Kairos deadlines).
2. Reminder: site, Telegram or tool `reminder_add` → Chronos `/api/agenda/calendar/reminder` → Archive (`local`) → at its time Chronos → Hermes.
3. Documents: page → Calliope folders and files → Archive; Wardrobe: page → outfits of a piece → Archive.

4. Assistant's diary: page or tool `athena_diary` → Athena → Hermes (notices), every `recap_endpoint` (`handled`), Archive (learning, observations) → one
   line of time; an answer → Athena → Hermes → the module that asked. «What I know about you» → Athena → Oracle `/api/ui/memory` → Archive.

### The day in one tap 2026-12-24 (dossier `docs/work/2026-12-24-day-in-one-tap`)
1. Home: site → `GET .../tile` of the modules that declare one (Wardrobe, Self care, Training, Nutrition, House hunting, Expenses) → living cards.
2. Path: 06:15 Chronos `athena.today.prepare` → Athena → `GET /api/module/day` of every module with `day_endpoint` + Chronos day → Oracle writes the sentence. Silent.
3. Tap (site or Telegram): Athena `POST /api/athena/day/do` → the module's own call → the day read again. Without network: site → the module's call waits on the device.
4. Workout, dish, outfit: page → `POST /api/hercules/done`, `/api/food/eat`, `/api/wardrobe/wears` with the device's id and time → Archive.

### Errors in the answers 2026-12-23 (dossier `docs/work/2026-12-23-github-notices`)
Service or MCP tool fails → the whole exception in the log → the answer carries `hestia_common.errors.why(exc)`: the message
when it was raised on purpose, only the kind (`ConnectionError`) when it comes from a library. Since 2026-12-24 also for the
unexpected 5xx of Oracle, Hecate and Archive, the start of the tunnel and the list of the exportable sections.

### Long and new conversations 2026-12-23 (dossier `docs/work/2026-12-23-full-review`)
1. Chat grown past `oracle.context.compact_trigger_messages` (or «Compact») → Oracle summarises the old part → Archive
   `POST /api/chat/history/<id>/compact` (one transaction) → model reads summary + last messages, reopened chat and Athena
   read everything (`full=true`).
2. «New conversation» (site `sessions/clear`, Telegram `/new`) → new id, the one before stays in the history. A chat opened
   from the history → `POST /api/webui/sessions/open` → gauge, «Compact», reactions and reload are about it.
3. Forge or a module → Oracle `/api/llm/chat` → LLM bus (local models) → model.

### Patterns on long texts 2026-12-23 (dossier `docs/work/2026-12-23-github-notices`)
No flow changes: the texts from mail, pages, chat and notices pass through the same steps, read in linear time.

### Three review rounds 2026-12-24 (dossier `docs/work/2026-12-23-three-review-rounds`)
1. Chat client (Telegram, site) at its start → Archive `GET /api/chat-queue?state=queued&stale_seconds=0` → also the
   messages a stopped run had taken → claim (one winner) → answer.
2. Oracle tool `atlas_recipe` → Hub → Atlas (on the computer, port 19030) `POST /api/recipes/run` → the page as text; without a
   name, the list of the recipes.
3. Any caller → Hub → service with a wrong date or number → 422 with the reason (`input_errors`), not a 500.
4. Page in a browser → port of a service: `Origin` of home (this PC, private address, name without domain) or the same
   host → answered; any other site → 403 (`web_origin`). Programs and Hub calls have no `Origin`: unchanged.
5. Site → `GET /api/webui/settings` → Hub → Themis; no answer → 503, the page keeps what it knows and asks again.
- Round 2: with the Archive off Chronos (`/api/agenda/*`, `/api/presence/*`), Hermes (`/api/notifications*`), Metis
  (`/api/metis/insights`) and Echo answer 503, Athena (`/api/athena/recaps`, memory) and Oracle (`/api/feedback*`) 502, instead
  of an empty list; `GET /api/athena/diary` has `missing`; with the Hub off `GET /api/argus/status` is 502. The copy of a
  module exported without its files says so in the restore point (`restore_point`, `without_files`).

### Nothing lost 2026-12-24 (dossier `docs/work/2026-12-24-nothing-lost`)

- Athena commitment, day state → Hub → Archive `api/athena-store/records` (kinds `commitment`, `state`); read back at the first cycle.
- Telegram position, place, contact, sticker, poll, dice → a sentence of the owner → Oracle chat; GIF → Oracle document.
- Plutus summary, stats, search: owner's currency in the totals, `other_currencies` apart.
- Taken away: Oracle `/api/user/controls` and its extraction call (saved, read by nobody).

### Areas and modules opened in a turn 2026-12-24 (dossier `docs/work/2026-12-24-oracle-real-ai`)
1. Message → classifier reads every area with its `when_to_use` (domains, and modules that own none: `athena`, `archive`, `metis`, `webui`) →
   the turn has only the chosen areas' tools → `module_manual(module)` → that module's tools join the running turn (internal loop,
   external brain through `tools/list_changed`, goal rounds).
2. Athena and Archive tools: Hub `/discovery/commands` ← `capabilities.mcp_endpoint` of both (missing until now) → Oracle, Hestia-MCP, Telegram.
3. Deleting asked in chat → Oracle's card → tap, or «yes» written as the next message → the tool of the module (`confirmed` when it has it).
   Card of a module (a setting) → same typed answer → Hub → the module.
4. What the assistant plans → Chronos `GET /api/agenda/brief` → one row per entry.
5. Export and import: Chronos has two sections, `agenda` and `kept_here` (Archive `calendar/items`, source `local`); Hercules adds `activities`.
6. Telegram → Archive `GET /api/subscriptions/active?state=off` → the alerts to turn on again.

### Pages without network 2026-12-24 (dossier `docs/work/2026-12-24-app-on-phone-and-tablet`)
1. Module manifest `offline` (what a device may keep, what may be done without network) → Hub catalog → WebUI. Nothing declared = nothing kept.
2. Page → `PluginsService.call` → copy on the device when the live answer is late or missing → live answer → page reads itself again.
3. Tap without network → queue on the device → WebUI `plugins/<module>/call` with `X-Hestia-Op` (done once) and `X-Hestia-At` → Hub → module, which
   writes it at the moment of the tap (`hestia_common.occurred`).

### The app and «Connect me» 2026-12-24 (dossier `docs/work/2026-12-24-app-on-phone-and-tablet`)
1. App (GitHub Pages, no data) → `app/about` at home, then at the last address outside → Hestia proves who she is → signed requests of the device.
2. App → `app/files` → the pages of the installed version on the device → from there on they open without network.
3. «Connect me» on Telegram → WebUI `admin/connect` → Hub → Hephaestus tunnel → signed address → Hub → Hermes push → app; and the button in the chat.
4. The tunnel starts again with another address (2026-12-31) → WebUI notices it with the keepalive to the Hub → Hub → Hermes push → app, by itself.
5. A phone without the app: `GET /connect` of the site (`app_link` of the tool `away_status`, or the button of «Connection») → the app, already
   pointing here: signed way from outside, and from home also the number address (Hub → Hephaestus `/api/setup/address`).

### Models of the background work 2026-12-31
`athena.strategy` and `athena.reflection` declare the chain `fast` like every other work done without the owner; `strong` is for the owner's questions.

### A device asks to enter 2026-12-31 (dossier `docs/work/2026-12-31-device-access`)
1. Browser without its secret → WebUI `devices/back` (its own cookie) → in again; else `devices/ask` with the id it had (`was`) → push to every open page and notice through Hub → Hermes (Telegram: three numbers, «It is not me»).
2. Recognised device → `devices/waiting/{id}/approve` («a new one» or `same` = one of the list), or the button on Telegram → Hermes → Hub → WebUI `devices/answer/{id}` → with an authenticator linked the new device types its code (`ask/{id}` = `code`) → it takes its secret → notice «A device entered» with «Block it» → `devices/block/{id}`.
3. «Access to the web page» on Telegram with a device recognised → `admin/generate-token` says `closed` → same answer as «Connect me».

### What went wrong travels as a cause 2026-12-31 (dossier `docs/work/2026-12-31-faults-of-1-2-0`)
1. A module that cannot work → `hestia_common.failures` → `{detail, problem, retry}`; nobody answers → the Hub's `problem` `off`/`slow` → page, Telegram and assistant say the same sentence.
2. Google returns → WebUI → Hub → Hecate `hecate.google` card with `state` → code exchanged → mail, calendar and Drive tried one by one → `services_off` with the page that switches each on. Mail off → Iris `problem: api_off` + `fix_url` → page «Email».
3. «Check emails» of the houses, «Go over the last 30 days» of the expenses: page POST → job in a thread (`LongJob`) → page reads its GET every two seconds until the end.
4. Site or app connected → `prepare()`: `ready`, then `each` row by row, then the pictures → copy on the device.

### Limits of a service and a busy graphics card 2026-12-31 (dossier `docs/work/2026-12-31-service-limits`)
1. A model is needed → Oracle `llm_chains.usable` → rules of each service (`oracle.service_rules`) → for a program at home, Oracle → Hub → Atlas `GET /api/graphics?port=` (kept 15 s; no answer = not busy).
2. Work on its own with nobody free → waits for the card up to its caller's deadline; the owner's message → Oracle answers `/api/chat` with a question → `question-answer` → the client sends the same message again (`force`), or it goes in the usual queue (`wait`).
3. Counts: Claude's own percent and Groq's headers at every answer; the others from the rows Oracle sends to Archive, read again after a restart (`llm-usage-store/summary?since=`).
4. Listening and voice → Echo `Blocks.run` → `limits.reached` of each service (`echo.service_limits`): Groq's headers, ElevenLabs `/user/subscription`, else Echo's own usage rows in Archive → at the limit the next step.

## Installation from the page (2027-01-01)
1. `install.sh` / `install.ps1` → `installer/server.py` (port 19099) → page: questions → the same script again with the answers → it tells the page (`told`) → the page shows it.
2. Base modules on → the guided setup opens; the others download → `.hestia-install/arriving.json` → Hephaestus `GET /api/setup/arriving` → WebUI `/api/webui/setup/arriving` → the strip on the site.
