# Hestia-Argus

> All-seeing system watchman for the Hestia ecosystem.

## Purpose

Argus continuously monitors every Hestia service by polling their `/health` endpoints and
collecting runtime logs (Hub monitor API by default, Docker tailing as fallback). When an issue is detected it alerts the user
through **Hermes** (every client); Oracle only writes the text, with a fixed text when it cannot. Oracle itself down
→ *Oracle offline* (below). Argus also exposes an on-demand HTTP API so the Oracle
chatbox and Telegram commands can query the current system state at any time.

Argus is the only monitoring authority. It does not execute code fixes; instead it emits remediation intents for execution services (Hephaestus).

## Port

| Context | Port |
|---------|------|
| Docker  | **19008** |

## Architecture

```
Hub registry
    │
    ▼
Health Poller ──────────────────┐
    │                           │
Hub Monitor Logs / Docker Tails │
    │                           │
    └──────────► Monitor Loop ──┴──► Alert Worker
                                         │
                     text: Hub route -> Oracle /api/llm/generate
                           (fixed text when Oracle fails or Oracle is offline)
                     send: Hub route -> Hermes /api/events/ingest
                                         │
                               Remediation Intent Dispatcher
                                         │
                               Hub route -> Hephaestus remediation APIs
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Argus own health check |
| GET | `/api/argus/status` | Live health snapshot of all services |
| GET | `/api/argus/logs` | Recent filtered log events (params: `service`, `level`, `since`) |
| POST | `/api/argus/analyze` | Full system analysis report |
| POST | `/api/argus/remediate` | Forward remediation intent to Hephaestus via Hub route |
| POST | `/api/argus/recheck/{service}` | Repair follow-up (fired by the agenda, or *Ricontrolla* in the WebUI): up → close + recovery notice; still down → new repair request + next recheck. Answer carries `health` and a short `message` (toast) |
| GET | `/api/argus/overview` | Last monitor cycle, no network: `total`, `healthy`, `unhealthy`, `unhealthy_services[]`, `open_incidents`, `last_cycle_at`, `last_cycle_ms`, `cycles` (widget *Stato sistema*) |
| GET | `/api/argus/history` | Health per service over time (`minutes` 5–1440, default 360; `buckets` 1–240, default 60): per service `status`, `error`, `checked_at`, `strip` (one char per bucket, worst status: `u` up · `w` degraded · `d` down · `-` no data), `uptime_pct`, `incident_open` |
| GET | `/api/argus/incidents` | `open[]` and `recent[]` (closed, `limit` ≤ 50) incidents, each with `actions[]` = what Argus did (`detected`, `status`, `alert`, `remediation`, `recheck_planned`, `recheck`, `recovered`; `ok` when known) |
| GET | `/api/argus/recheck-targets` | `{items: [{id, label, icon, state, hint}]}` — one *Ricontrolla* chip per service that is not up (quick-action `source`) |
| GET | `/api/ui/manifest` · `/ui/webui/{file}` | WebUI plugin manifest and bundle (`argus.js`) |

### Query parameters for `/api/argus/logs`

| Param | Default | Description |
|-------|---------|-------------|
| `service` | — | Filter by service name (e.g. `scout`) |
| `level` | `WARNING` | Minimum severity: `WARNING`, `ERROR`, `CRITICAL` |
| `since` | `30m` | Time window: `30m`, `1h`, `2h` etc. |

## WebUI plugin (core, *Sistema*)

Tiles «Unhealthy» and «Open incidents» open their list (dossier `docs/work/2026-11-18-real-test-problems` D).

Page review (2026-11-28, `docs/work/2026-11-28-page-by-page-review`): Health (services, incidents, journal) and Performance name modules with the SDK `moduleLabel` («Account e dispositivi», never «hecate»); on the phone Performance keeps module, memory, processor and response.

Icons, never emoji (DESIGN-SYSTEM rule, `docs/work/2026-10-20-icons-in-clients`): `<hxk-icon name tone>`. Action history icons: detected alert, status arrows-v, alert bell, remediation wrench, recheck pulse, recovered check-circle; a failed action shows x-circle (danger).

Argus ships its "inside view" on the client plugin contract (`hestia_common.plugin_client`, `kind="core"`, order
110; SPEC `docs/work/2026-10-18-core-modules-and-external-mcp` §A2/A6). Manifest: `app/core/ui_plugin.py` (its
`ui_manifest`/`ui_version` go in the Hub registration capabilities). Bundle: `ui/` (Lit, `@hestia/webui-sdk`) built in
the Docker image's Node stage to `/ui/dist/webui/argus.js` (`ARGUS_UI_DIST`, outside `/code` so the dev mount does
not hide it). `api_prefix` = `/api/argus/` (no duplicate endpoints).

| Contribution | Element | What |
|---|---|---|
| Page *Salute* (`health`) | `argus-health` | KPI tiles; open incidents with the timeline of what Argus did; health strip per service over 1/6/24 h with uptime %; closed incidents; log viewer (service, minimum level, period, text search) over `/api/argus/logs`; *Ricontrolla* per service (confirm when not up: it may re-request the repair) |
| Widget *Stato sistema* (`status`, auto, s/m/l) | `argus-status-widget` | healthy / total, services not up, open incidents (`/api/argus/overview`) |
| Page *Prestazioni* (`performance`, order 111) | `argus-performance` | last sample per module (memory, processor, response time over the Themis limits in red, uptime, restarts), Hub round trip, database / blob size and growth per day vs the limits, chart of the selected module over 24 h (memory / processor / response) from `/api/argus/performance(/history)` |
| Quick action *Ricontrolla* (`recheck`) | — | `POST /api/argus/recheck/{id}`, chips from `/api/argus/recheck-targets` (only services that are not up) |

History and incidents (`app/services/health_history.py`) are **in memory**: one sample per service per minute
(worst status), 24 h kept; 50 closed incidents kept. A restart starts empty (Argus owns no DB). Fed by the monitor
cycle (`record_cycle`, `note_unhealthy`/`note_action`/`note_recovered`) and by `recheck`. Logs:
`event=argus_incident_opened` / `event=argus_incident_closed`. Module stopped → the page/widget show
"Argus non raggiungibile".

## Hub Registration

- **Service name**: `argus`
- **Tags**: `core`, `monitoring`
- **Topology tags**: `layer:foundation`, `domain:observability`, `status:stable`
- **Capabilities**: `argus.status`, `argus.logs`, `argus.analyze`
- **Telegram commands**: `system_status`, `system_log`, `system_analysis` (a repair is `hephaestus_remediate`: the
  `system_remediate` tool was its double and was removed on 2026-11-14; the endpoint `/api/argus/remediate` stays)
- **External AIs** (MCP access, 2026-10-18): `system_status` and `system_log` are marked `"external"` (read only)
- `system_status` says what it is not for (2026-12-31): «do you understand me?» and the link from outside home are not health.

## Environment Variables

Env holds only infrastructure; every tunable is a central setting (below).

| Variable | Default | Description |
|----------|---------|-------------|
| `HUB_API_URL` | `http://hestia_hub:19001/api` | Hub base URL |
| `ARGUS_SERVICE_BASE_URL` | `http://hestia_argus:19008` | This service's externally reachable URL |
| `ARGUS_PORT` | `19008` | Listening port |
| `ORACLE_ROUTE_PATH` | `api/llm/generate` | Hub-routed Oracle path for alert narration/analysis (plain generation; no classifier/tools; use case `argus.analysis`, named by its area and never «Argus» on the pages, declared in the Hub registration, chain chosen in Oracle → Modelli) |
| `HESTIA_DOCS_PATH` | `/hestia_root` | Repo mount used to load project docs as Oracle context |
| `STARTUP_WAIT_TIMEOUT_SECONDS` | `0` | Wait for Hub readiness at startup (0 = indefinitely) |
| `LOG_LEVEL` | `INFO` | Boot log level only (live: `argus.log.level`) |
| `ARGUS_UI_DIST` | `/ui/dist` | WebUI plugin bundle folder (set in the Dockerfile; infra only) |

The same trouble (service, kind, level, event: numbers and ids left out) is written by the model once a day; the next
notices about it use the same words and cost no model call (`alert_worker._tell`).

## Central settings

Declared to Themis in `app/core/argus_settings.py` (`GET /api/settings/effective`, `POST /api/settings/reload`);
read at use time, so changes apply live unless marked *restart*. Safety switches are `oracle=read`
(the assistant can read them, never propose a change).

| Key | Type | Default | Notes |
|-----|------|---------|-------|
| `argus.poll.interval` | int (s) | `60` | Seconds between monitor cycles |
| `argus.logs.source` | enum | `hub` | `hub` (Hub `/api/monitor/logs`) or `docker` (socket tail) |
| `argus.logs.hub_limit` | int | `200` | Max log rows per service per poll/report (hub source) |
| `argus.logs.seen_cache_size` | int | `5000` | Dedupe memory for hub-sourced log events (min 500) |
| `argus.logs.ignore_health_access` | bool | `true` | Drop `/health` access lines (docker source) |
| `argus.logs.ignore_patterns` | list | `["Outlook not linked"]` | Substrings whose lines are dropped (docker source) |
| `argus.logs.buffer_size` | int | `500` | Log events kept per container (docker source) — *restart* |
| `argus.logs.backfill_minutes` | int (min) | `0` | Past logs read on first poll of a container (docker source) |
| `argus.alerts.cooldown` | int (min) | `60` | Minimum time between repeated alerts with the same fingerprint |
| `argus.alerts.batch_window` | int (s) | `20` | Quiet time before a burst is sent as one notification |
| `argus.remediate.mode` | enum | `ask` | When a part stops: `tell` (notice only), `ask` (repair prepared, waits for the owner's ok), `alone` (run at once with `auto_approve`, never in prod) — `oracle=read` |
| `argus.remediate.environment` | enum | `dev` | `dev`/`staging`/`prod` forwarded to Hephaestus — `oracle=read` |
| `argus.remediate.timeout` | int (s) | `15` | Hub-routed timeout of the remediation request |
| `argus.repair.recheck` | int (min) | `10` | First agenda recheck after a service goes down (doubles each attempt) |
| `argus.repair.recheck_max` | int (min) | `360` | Backoff cap for agenda rechecks |
| `argus.oracle.grace` | int (s) | `60` | Oracle down this long → presence signal `oracle.offline` + Hermes notice (0 = at once); also used for «Limited» |
| `argus.repair.max_restarts` | int | `3` (0–5) | Immune system: container restarts of a down module before giving up (0 = never restart) — off with `remediate.mode = tell` |
| `argus.repair.restart_after` | int (s) | `120` (30–3600) | Immune system: down this long → first restart; then the wait doubles |
| `argus.forge.enabled` | bool | `true` | Recurring errors become Forge fix proposals — `oracle=read` |
| `argus.forge.threshold` | int | `3` | Occurrences of one signature inside the window |
| `argus.forge.window` | int (s) | `3600` | Counting window |
| `argus.forge.cooldown` | int (s) | `86400` | One proposal per signature per cooldown |
| `argus.log.level` | enum | `LOG_LEVEL` | Live log level |

## Docker

When `argus.logs.source=docker`, Argus requires access to the Docker socket for log streaming:

```yaml
volumes:
  - /var/run/docker.sock:/var/run/docker.sock:ro
```

## Alert Flow

1. Monitor loop detects a service is down or degraded (or new WARNING+ log lines).
2. `alert_worker.send_alert()` dedupes (cooldown) and batches (`argus.alerts.batch_window`).
3. The batch text is written by Oracle (`/route/oracle/api/llm/generate`, plain generation, `voice: true`: Oracle writes as the assistant; the prompt holds only what to say, the data and the format, never a language: Oracle writes in the personal «Language»); if Oracle fails or is
   offline, a fixed grouped text is used at once.
4. Argus publishes the event to **Hermes** (`service.health`, `_message` = the text): Hermes delivers it to every
   client (Telegram, WebUI). Argus never talks to Telegram directly (Hermes is the only outbound messenger).
5. Optional: Argus emits a structured remediation intent for Hephaestus (policy-gated) and plans agenda rechecks.

## Oracle offline (Oracle down)

SPEC `docs/work/2026-10-19-oracle-offline` (v2.0), code `app/services/oracle_watch.py`, fed by the monitor cycle and
`recheck/oracle` (no loop of its own).
- Oracle unhealthy or missing from the Hub registry for `argus.oracle.grace` s (60) → presence signal
  `oracle.offline = true` (meta `reason` unreachable/unhealthy/unregistered, `since`; refreshed every 10 min, TTL 30
  min) → Chronos overlay «⏳ Unavailable» (effect `chat.reply = queued`, proactive work deferred).
- The first healthy check after a restart of Argus clears the signals of the run before. A module that moved is checked at
  the address it registered last (Hub keeps the old one): until 2026-12-23 Oracle could stay «Unavailable» while it answered.
- Same moment, one Hermes notice with fixed text (event `service.action_required`, the system subscription every
  client always has, unlike the opt-in `service.health` alerts; `replaces: "system.oracle"`, one live notice). Oracle back → signal
  cleared and the notice closed (`closes: "system.oracle"`) with «✅ Di nuovo disponibile dopo N min». Chronos then asks
  the chat clients to answer the messages they queued (`chat_queue_drain`).
- Oracle's generic `service.health` alert/recovery is not sent (the Oracle notice replaces it); repair requests and
  agenda rechecks stay as for any service. A shorter outage (restart, deploy) says nothing.
- While offline Argus never asks Oracle to write a text (no 60 s waits). Logs: `event=oracle_offline`,
  `event=oracle_online`.
- Oracle's `/health` carries `models` (`ok` · `limited` · `none`, v3 E). `none` (no model left in any chain) counts as
  offline with reason `no_models`. `limited` (only fallback models answer) for the grace time → signal
  `oracle.limited` (overlay «Limited»: heavy work deferred, short answers) and one notice «🔋 Limited…»
  (`replaces: "system.oracle"`); back to `ok` → signal cleared and «✅ Fully back» (`closes`).

## Immune system (v3 B, `app/services/immune.py`)

Each monitor cycle calls `immune.observe(service, healthy)`. A module down for `argus.repair.restart_after` s (120) is
restarted through the Hub on Hephaestus (`POST /api/hephaestus/restart`, Docker socket), then again after double the
wait, up to `argus.repair.max_restarts` (3). Never acts on argus, hephaestus or hub; a module Forge is deploying is
skipped (does not use up a try). After the last try: one Hermes notice «A part of Hestia does not restart by itself»
(key `system.repair.<svc>`); back healthy → «Back in order» closes it. Restarts run in a thread, logs
`event=immune_restart`, `event=immune_gave_up`.

## Journal (v3 F, «Logs» in the Salute page)

The incidents of `health_history` (down, restart, restart result, gave up, recovered) are the journal of notable
events. They persist in Archive (`/api/argus-store`, kind `incident`; the last 200 closed kept) and are reloaded at
startup, so the «Logs» survives restarts. Hermes notices stay for what needs you; the journal is the history,
shown with an icon per action (`/api/argus/incidents?limit=` up to 200).

## Forge fix proposals

Recurring errors become fix *proposals* for Hephaestus Forge (`app/core/forge_proposer.py`):
- Same error signature (exception line, numbers/ids/quoted values stripped) from one service
  ≥ `argus.forge.threshold` (3) times within `argus.forge.window` (3600 s).
- Argus posts to `/api/hephaestus/forge/tasks` (source `argus`) with the log sample as context.
  Forge's permission mode decides (`ask` / `auto` / `full_auto`, defaults local=auto, cloud=ask).
- One proposal per signature per `argus.forge.cooldown` (86400 s). Failed posts retry on next occurrence.
- Disable with setting `argus.forge.enabled=false`. Hephaestus/Argus own errors are excluded.
- **Recurring fallbacks count too** (2026-11-18, dossier `docs/work/2026-11-18-real-test-problems` F): a `[🔄]` line
  (a recovery path, usually WARNING) that keeps coming means the main path stopped working, mostly because something
  outside changed (a provider's answer, an API, a model). Same threshold/window/cooldown; the request asks to find why
  the main path broke. Nothing is declared in advance («si rompe? si aggiusta»).
- The proposal carries a `title` for the owner (one short model call `argus.analysis` with `voice: true` from the
  redacted log line, in his language, no module names; a plain sentence when the model does not answer) and an
  `origin` (kind, service, area, count, window, first/last seen, redacted line + sample) shown by the Development
  page as «Where it comes from». The proposal runs off the monitor loop (thread).
- Log dedupe key now includes the row timestamp: each occurrence counts once (alert spam still bounded by alert cooldown).

## Repair follow-up (assistant agenda)

A service that stays unhealthy is never forgotten: when Argus requests the repair it also plans
**`argus.repair.<service>`** in Hestia's agenda (`argus.repair.recheck` = +10 min, then 20, 40 … max `argus.repair.recheck_max` = 6 h). Chronos fires
`POST /api/argus/recheck/{service}` through Hub; still down → new Hephaestus repair request and next recheck;
recovered → entry completed and recovery notice. Visible/movable/cancellable from the agenda.

## Remediation Contract

1. Argus detects and classifies incidents.
2. Argus requests remediation via Hub-routed Hephaestus endpoints.
3. Argus verifies post-remediation health/log recovery.
4. Argus never mutates source code or executes git/deploy operations directly.


## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## Assistant presence

Argus reports the number of degraded services to Chronos presence (`health.degraded_services`, on change or every 10 min, ttl 30 min): enough of them make the assistant «Tired». Oracle down past the grace → `oracle.offline` (see *Oracle offline*): overlay «Unavailable».

## Telegram menus
Tool titles are plain Italian without emoji; each tool says where it goes on Telegram with `telegram_group` (area) and `telegram={section, primary, summary, label}` (docs/work/2026-10-23-telegram-from-scratch §5.7, checked by `tools/governance/check_telegram.py`). Here: sistema › Salute e log: 3; sistema › Riparazioni: 1 (area › section: tools).

## Redaction (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 19)
Log samples sent to Oracle for analysis and the context of Forge proposals pass through
`hestia_common.redact.redact` first: keys, tokens, emails, phone numbers, chat ids, home paths become placeholders.

## Performance and storage growth (Cindy D16 + 25, `app/services/performance.py`, dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 3)
- Every `argus.performance.every_cycles` cycles a sample runs in its own thread: per module CPU % (delta between
  `stats(one_shot)` samples), memory (usage − inactive file cache), start time, restarts (read-only Docker socket),
  the `/health` response time (`HealthReport.ms`), the Hub round trip; at most hourly the data size from Archive
  `GET /api/blobs/usage` (database bytes, blobs per module). Without the Docker socket only response times.
- History in memory: 24 h of samples per module, 7 days of storage sizes.
- Alerts (kind `performance`, batched and deduplicated per `service + metric` by the alert worker) over the Themis
  thresholds of group «Performance»: `argus.performance.memory_mb` (1500), `.cpu_percent` (90) and `.response_ms`
  (3000) for `.cpu_samples` (3) samples in a row, `argus.storage.database_gb` (10), `argus.storage.growth_mb_day` (500).
- API: `GET /api/argus/performance` (last sample + thresholds) · `GET /api/argus/performance/history?service=&hours=`.
  Tools: `system_performance`, `system_incidents` (remediation history; Telegram «Health and logs» / «Repairs»).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Health»; recheck rows say «Ricontrolla <name for people>» with «not answering / answering slowly / unknown state» instead of the raw error; agenda template title «Recheck {service}»; widget offline text «System health not reachable».


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and answer instructions are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-14 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the module follows the personal setting «Language» (`settings.follow_personal()`), so the fixed texts it shows go out in the owner's language through `hestia_common.i18n.t`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): monitor messages are titled «{assistant} Monitor» (Italian «Monitor di …») with the chosen name.

## Module agent (Oracle operating mode «agents», 2026-11-17)
The Hub registration declares `when_to_use`, `manual` and `title`: in Oracle's operating mode `agents` they are this module's agent (job area, rules, label in the clients), which works only with this module's tools. Dossier `docs/work/2026-11-06-modules-as-agents`.

**2026-11-19** (dossier `docs/work/2026-11-19-telegram-real-test-errors`): monitor notices carry a plain `_title` («Something is not working», «Working again») and name the **area** (`module_label`, e.g. «Agenda»), never the module; no raw log lines and no HTML code in the fallback text (one line per area: not answering / slow / had errors · N times). The model is told: no module, file or code names, no raw errors. The «{assistant} Monitor» heading is gone.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### One proposal per trouble (2026-11-28)

Recurring errors and backup paths become at most one Development proposal per service and kind (error / backup path) per cooldown, even when the log lines differ. Dossier `docs/work/2026-11-28-real-test-webui-fixes`.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: repair and fix-proposal help texts say «maintenance» / «development» instead of module names; log source option «Central door».

**2026-12-14 settings cleanup step 2 (`docs/work/2026-12-14-settings-cleanup`)**: developer knobs (logs, caches, timeouts) are `technical` (Settings › Technical settings). The periodic Google/Outlook access check is gone from here: the accounts module (Hecate, `hecate.auth.recheck_interval`) checks and notifies once.

**2026-12-14 settings cleanup step 3**: «Automatic repair» + «Simulation only» became one choice `argus.remediate.mode` (simulation on by default meant nothing was ever repaired). Presets on «Checks»: Calm / Normal / Watchful (poll interval, measurement frequency).

### Texts for people (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
The state of a service is named by `health_history.status_text` in the owner's language in cards and notices.
A service whose log cannot be read (its computer is off) is named once in Argus' own log, not at every cycle.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

One proposal per event even when more services report it: the areas already covered are claimed together and released together if the proposal
fails. The title is written without the assistant's voice, in the owner's language.

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): every time in the reports and alerts carries its zone (UTC): without it a page read it as local time.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): the proposals to Forge wait until the services have had time to start (a slow start of the computer gave one task per service), and what recovers by itself is not proposed. Durations are written in the owner's language and never «1 h 60 min». The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. the filter of the log shows the names people read; the agenda template is declared in English and translated where it is shown. `GET /api/argus/status` is 502 when the Hub gives no list of services (it was «0 services, all well»).

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

`system_analysis` is read-only (`MCPTool(read_only=True)`): a question gets it and no «Done» appears.

**Port** (2026-12-24): published on `127.0.0.1` only. It answers to Hestia's containers and to the computer where it runs, never to the home network (`docs/ARCHITECTURE.md`, «Ports»).

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute»; sizes on «Performance» come from the SDK (`bytes`).

**2027-01-01** (dossier `docs/work/2027-01-01-a-build-for-every-change`): messages say what happened without naming Docker or Ollama; the name of the program stays only where the owner chooses it.
