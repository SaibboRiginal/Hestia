# Hestia-Themis ⚖️

**Role:** Central settings — the one place where Hestia's settings live
**Node:** Raspberry Pi (always-on, like Hub and Archive)
**Stack:** Python · FastAPI · Docker
**Port:** 19016

---

## Responsibility

- **Modules declare** their settings with `hestia_common.settings_client` (type, default, options, ranges,
  live/restart, who may change them). Themis keeps the declared schema (memory + `data/schema_cache.json`).
- **Every client** (WebUI, Telegram, future ones) reads and changes settings here, all through Hub.
- **Archive stores** the values (`/api/settings-store/*`: values, last 10 changes per key, proposals).
- **The assistant never changes a setting by itself**: Oracle (when asked in chat) and Athena (in autonomy)
  only *propose*; the proposal reaches the user through **Hermes** with Approva / Rifiuta; the first
  answer from any client wins.
- **State for every client**: each setting reports `ok`, `restart_required` (stored ≠ value the module
  uses) or `offline`; a global `revision` tells clients when to refetch.
- **A stored choice that no longer exists** (an update renamed or removed an option of an `enum` with static options)
  counts as not set: the module and the page get the default. The row stays in Archive until the owner chooses again.

Not settings (stay in env): secrets (tokens, API keys, passwords) and infrastructure (URLs, ports, paths).

## Concepts

| | |
|---|---|
| Definition | declared by the owning module: `key` (`<module>.<group>.<name>`), label, help, `type` (enum, bool, int, float, string, text, model, time, duration, list, object), default, options/min/max/unit, `apply` (live/restart), `scope` (system/user), `depends_on`, `oracle` (propose/read/none), `advanced`, `technical` (developer knob: off the Settings page, in Technical settings; implies advanced) |
| System value | one value for Hestia (`scope=system`), pushed to the module on change (`POST /api/settings/reload`) |
| User value | layered: **profile** (your defaults) → **client** (webui/telegram) → **session**; a new session copies profile+client (`/api/settings/sessions/{id}/init`) |
| Preset | named bundle of values for one group (e.g. Economico / Qualità); editing any value → group shows `custom` |
| Proposal | assistant suggestion, pending until the user approves/rejects; expires after 24 h (closed lazily, no timers) |

Personal settings (owner Themis, group «Personal»): `themis.personal.week_start`, `themis.personal.currency`,
`themis.personal.places` (list of `{id, name, address, kind home|work|other, lat?, lon?}`, editor «Places», one
Casa; options resolved by Hecate). Group «You and the assistant» (dossier `docs/work/2026-11-12-identity-and-proactivity`):
`themis.personal.owner_name`, `owner_call`, `assistant_name` (default Hestia), `assistant_gender` (lei/lui),
`language` («Language», it/en, default it: notifications, recaps and texts she writes on her own; dossier
`docs/work/2026-11-14-personal-language`): read by
Oracle, Hermes and the WebUI through `hestia_common.identity`. `options_source` may name another module: `"<module>:/path"` is fetched through
Hub from that module (e.g. `hecate:/api/gateway/weather/places`).
Clients show the owner's data (`themis.personal.*`) under Settings › Personal, never as a «Settings» chapter of the
system (2026-12-14); `themis.personal.birth_date` has `editor: date`. Served items carry `unit_id` (the declared unit,
untranslated) and translated `ends` (slider words) besides the translated label, help, group, unit and options.
An `enum` with `options_source` and no static options accepts the value the module offers (validation does not
refuse it as «not allowed»; 2026-12-14).

## Flows

- **Module start**: `SettingsClient.start()` → `POST /api/settings/register` (definitions, presets, effective)
  → stored values back → applied; re-asserted hourly (restores the schema after a Themis restart).
  Themis or Archive down → defaults, `[🔄]` log, retry every 60 s.
- **User change**: `PUT /api/settings/key/{key}` → validated → Archive (history) → owner reloads → live values
  apply at once, restart values flagged `restart_required` until the module restarts.
- **Personal settings** (`themis.personal.week_start`, `themis.personal.currency`, group «Personal»): owned by
  Themis (`hestia_common.settings_client.PERSONAL`), shared by every module. A module reads them with
  `SettingsClient.follow_personal()` (register sends `follows`, the answer carries `shared`); a change reloads every
  follower. Modules never declare their own copy. `GET /api/settings/effective` answers Themis' own values.
- **Assistant proposal**: MCP tool `settings_propose` (or Athena `POST /api/settings/proposals`) → Archive
  (pending) → Hermes event `service.action_required` with payload `kind=settings.proposal`, `_message`,
  `_actions` (`{id, label, style, service: themis, method: POST, path: /api/settings/proposals/{id}/approve|reject,
  body: {by: "<client>"}}`), dedupe key `settings.proposal:<id>` → user answers from any client
  (contract shared with `docs/work/2026-10-10-hermes-global-notifications/`) → applied (history actor = proposer) → `settings.changed` notice.
  Later answers get `409 {status: already_decided}`. Closing (approved/rejected/expired) emits
  `settings.proposal_closed` with `closes: settings.proposal:<id>`, `decision`, `outcome_text`.
  An answer looks its proposal up by id (`proposal_id` filter), so a proposal older than the newest 200 is still
  found (before 2026-11-27 it answered «unknown proposal»). The card text never names a module: who proposes is
  «{assistant}», «{assistant} (chat)» or «<name> (external AI)», and labels and choices are in the owner's language.
  A value made of parts (the lists of models) is never shown raw on the card: the proposer's own words say the change.
- **Unknown key** (real-model bench, 2026-10-30): a proposal for a key that does not exist answers 404 «… cerca la
  chiave esatta con settings_search. Chiavi vicine: …» (keys matching the words of the guess, else the personal
  ones, chat first) so the model retries with the right key. Confirm cards and messages show option labels
  («Caldo → Diretto»). Themis declares `owns_tool_domains: ["settings"]`: Oracle's domain gate keeps its tools in chat.
- **Proposal born in a chat** (client plugins, 2026-10-18): Oracle's tool call carries `X-Session-Id` +
  `X-Hestia-Client` → origin → the answer has `confirm {question_id: "themis:<id>", header, prompt, options,
  actions}` and Oracle shows it as a confirm card in that chat (answer = approve/reject action routed via Hub with
  `by: <client>`); the Hermes copy carries `_origin` + `_quiet` (inbox only, no push). A user-scope setting owned by
  a client (`webui.*`, `telegram.*`) is proposed on that client's layer (`scope=client`, `scope_id=<client>`).
- **Proposal from an external AI** (2026-10-18, Hestia-MCP door): `X-Hestia-Access: <name>` → proposer
  `external:<name>`, shown as "<name> (AI esterna) propone…", confirmed via Hermes (never a chat card). Tools open to
  external AIs: `settings_search`, `settings_get`, `settings_propose`.

## API (via Hub `/route/themis/...`)

| Method | Path | |
|---|---|---|
| POST | `/api/settings/register` | module declares settings, gets stored values |
| GET | `/api/settings/revision` | change marker |
| GET | `/api/settings/modules` | modules with settings + health/version (Hub) + pending proposals |
| GET | `/api/settings` | `module, q, client, session, status` → items with value, source, status + preset state |
| GET | `/api/settings/search` | compact search (assistant) |
| POST | `/api/settings/understand` | the owner's words (`{text, client?, local?}`) → at most three changes, old and new, checked like a hand-made one (`core/wishes.py`, use case `themis.wishes`); `agenda` when it is a matter of hours. Nothing is saved: his yes is a normal PUT |
| GET/PUT/DELETE | `/api/settings/key/{key}` | read / change / reset |
| GET | `/api/settings/key/{key}/options` | choices: static `options`, or the owner's `options_source` with `{other.key}` filled from current values (e.g. installed Ollama models) |
| GET | `/api/settings/key/{key}/history` | last changes |
| GET | `/api/settings/history` | every change, all keys, newest first, paged (`limit` ≤200, `offset`, `module`, `actor` comma list — `external` matches every `external:<name>`, `key`, `sessions`) → `{items, total, next_offset, keep_per_key}`; each row adds `label`, `module`, `kind` (change/undo/reset/approved/preset) and `undoable` (latest change of its key/scope). Session copies hidden by default — plugin page *Registro* |
| POST | `/api/settings/key/{key}/undo` | user undo |
| POST | `/api/settings/key/{key}/undo-propose` | assistant undo (a proposal) |
| POST | `/api/settings/presets/{module}/{preset}/apply` | apply a preset |
| POST | `/api/settings/sessions/{session}/init` | new session from profile defaults |
| GET/POST | `/api/settings/proposals` | list (`status` pending default · approved · rejected · expired · `all`; with the setting `label`) / propose |
| POST | `/api/settings/proposals/{id}/approve` · `/reject` | user's answer |

MCP tools (Hestia-MCP, domains `system`, `settings`): `settings_search`, `settings_get`, `settings_propose`,
`settings_undo`. There is deliberately **no** approve tool: only the user answers.

## Export and import of settings (`/api/transfer/*`, dossier `docs/work/2026-10-20-import-export`)

Themis owns the values, so it exports every module's settings (`app/core/transfer.py`): one section per module with
settings (id = module name; `themis` = personal settings), records `<key>|<scope>|<scope_id>`. Layers system,
profile and client travel; session copies never. On import each value is validated against this Hestia's schema
(unknown key or bad value → reported problem, skipped) and written with history actor `import`; «Replace»
resets the ticked keys that are only here. Hub capability `transfer.settings: true`.

## Configuration (infrastructure only)

| Env | Default | |
|---|---|---|
| `HUB_API_URL` | `http://hestia_hub:19001/api` | Hub |
| `SERVICE_BASE_URL` | `http://hestia_themis:19016` | advertised URL |
| `THEMIS_DATA_DIR` | `/code/data` | schema cache |
| `THEMIS_UI_DIST` | `/ui/dist` | WebUI plugin bundle (set by the Dockerfile, outside the `app/` dev mount) |

## WebUI plugin — inside view (2026-10-18, dossier `docs/work/2026-10-18-core-modules-and-external-mcp` §A2)

Core module (`kind: "core"`, WebUI *Sistema* section, order 160), `api_prefix` `/api/settings/` (Themis' own
routes). No widget.
- page **Registro** (`themis-log`): every setting change — who (Tu / Tu via WebUI or Telegram, Oracle, Athena, a
  client, an external AI `external:<name>`), when, old → new, kind (annullata, predefinito, proposta approvata,
  preset), scope — filters by who and module, paged; **Annulla** on the latest change of a key = the existing
  `POST /api/settings/key/{key}/undo` (same as *Annulla ultima* in Impostazioni; the undo is logged too).
  Proposals: pending ones on top (**Approva / Rifiuta** = the existing user answer, `by: webui`), the decided ones
  in the *Proposte* tab (proposer, decision, who decided). Nothing applies an assistant proposal without the user.
- Themis down → «Themis unreachable».

Bundle `ui/` → Dockerfile Node stage → `/ui/dist/webui/themis.js`; manifest keys merged into the Hub
registration at every (keepalive) register.

Design dossier: `docs/work/2026-10-10-central-settings/`.

## Telegram menus
Tool titles are plain Italian without emoji; each tool says where it goes on Telegram with `telegram_group` (area) and `telegram={section, primary, summary, label}` (docs/work/2026-10-23-telegram-from-scratch §5.7, checked by `tools/governance/check_telegram.py`). Here: sistema › Impostazioni: 4 (area › section: tools).

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).

## Proposals on Telegram (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 3, parity F)
Tool `settings_proposals(status?)` → `GET /api/settings/proposals` (pending by default): the owner sees on Telegram
what the assistant proposed and confirms from the notification as usual.

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Settings log».


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions, the module manual and the unknown-key hint are English. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-14 (settings in the owner's language)**: every label, help, group, unit and option label Themis serves (list, presets, options) is translated into «Language» (`themis.personal.language`) with `settings_client.translated`; the English text in the definition is the key of `locales/<lang>/messages.json`. Keys and values never change.

**2026-11-15 (catalog for the WebUI)**: `GET /api/settings/i18n?lang=` → `{language, messages}`: the fixed texts
of `locales/<lang>/messages.json` (English source → that language; English or a language without a catalog = empty
map; no `lang` = «Language»). (2026-11-16: the source flipped from Italian to English, dossier `2026-11-14-english-backend` v2.0.)
The WebUI serves it to the browser before the app starts (`/api/webui/i18n.js`).
**2026-11-16** (dossier `docs/work/2026-11-16-name-everywhere`): the catalog also carries `assistant` and `gender`
(the assistant's chosen name and she/he, never the owner's name) for `{assistant}` / `{g:lei|lui}` in the texts.
Themis's own fixed texts read the personal settings with `Themis.personal(key)` (registered as the i18n reader).

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): a proposal with no proposer is shown as the assistant's chosen name.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

Page review group 3 (2026-11-28): in the log a list or object value is said with the names it holds («Code · Gemini → Local») or «N values», never raw JSON.

Page review (2026-11-28): the settings log names the module with `moduleLabel`.

**2026-12-14 settings cleanup step 3**: Preset groups are served with each choice translated (label, help), not only the group name.

### Changes that can be taken back (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
Each row of the history carries `proposable`: whether that change can still be undone from the chat (Telegram lists only
those).

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

The language and the assistant's identity (`Themis.personal`) are needed by every translated text, five values each: they are read together and
kept until a setting changes (the revision) or `PERSONAL_SECONDS` pass. Before, a page of settings asked Archive for all the values again for
every text.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). numbers may have the comma and must be finite; a proposal is told as approved only once it is written, else it waits again; undo from the chat looks where the owner's choice lives (`Themis.owner_target`). The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403.

### Search for the assistant (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

`GET /api/settings/search` first keeps the settings with every word of the query, then the closest ones in the module asked, then
in all modules: a query in a model's words, or in the wrong module, is no longer an empty answer.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute» when the Archive does not answer.
