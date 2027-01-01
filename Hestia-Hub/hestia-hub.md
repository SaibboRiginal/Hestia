# Hestia-Hub 🔀

**Role:** Generic Service Registry + Internal Gateway
**Node:** Raspberry Pi (Always-On)
**Stack:** Python · FastAPI · Docker

---

## Responsibility

Hub is the internal control plane of Hestia.
- Registers service instances.
- Exposes capability/discovery views.
- Routes internal HTTP requests by logical service name.

Hub is **fully generic**: no domain, no DB, no user/business logic.

---

## Core Features

### Registry
- `register` / `deregister` service instances. The only entry point is `src/main.py` (the old `main_old.py` /
  `main_new.py` copies were removed on 2026-11-27).
- Keep metadata: name, base URL, health endpoint, tags, capabilities.

### Failover between instances
- A name with several instances is tried freshest first. A read (`GET`/`HEAD`/`OPTIONS`) goes to the next instance
  on any network error. A write goes to the next one **only when the first was never reached** (connection refused,
  unknown host, connect timeout): after a read timeout or a connection cut mid-answer the first one may have done
  the work, so Hub answers 503 instead of running it twice (`modules/router.py` `may_fail_over`, log
  `event=hub_no_failover_for_write`; core review 2026-11-27 §4.6).

### Persistent registry (snapshot)
SPEC `docs/work/2026-10-20-hub-persistent-registry`. Code: `src/modules/snapshot.py`.
- Hub saves its routing table to `/code/data/registry.json` (volume `./Hestia-Hub/data`), atomically: at once on
  a real change (created / updated / deregister), heartbeat-only refreshes at most every 30 s (written during the
  register call, no timer), and on shutdown.
- At startup it reloads it: instances with a heartbeat older than 24 h are dropped, the rest are routable at once
  with `restored: true` until they re-register (that clears the flag as a plain refresh). `revision` continues from
  the saved value and is bumped once (`reason=restore`) so watchers refresh. Log `event=hub_registry_restored`.
- Missing or corrupt file → `event=hub_registry_restore_failed` `[🔄]`, Hub starts empty like before; a failed
  write → `event=hub_registry_save_failed` `[🔄]`, the registry stays in memory. Always on, no settings: the file is
  read before any other service (Themis included) can answer.
- It is a cache of Hub's own table, not business data, so it does not go to Archive (which is itself found through
  Hub). Services keep re-registering every 60 s: that stays the source of truth.

### Discovery
- Provide service list.
- Provide module-tools discovery for Oracle (`domain -> endpoint`).

Each command carries `read_only` when the module declares it (a POST that saves nothing, 2026-12-24).

### Routing
- Proxy request to target service by name and path.
- Return structured unavailability errors when target is offline.

### Health Snapshot
- Poll or cache health status for each registered service.

### Machines: central and satellites (2026-10-31, `src/modules/nodes.py`, `src/modules/relay.py`)
One Hestia can run on several machines of the home network: the **central** one (always on: memory, settings,
WebUI, Telegram) and **satellites** (voice and model training near a video card). SPEC
`docs/work/2026-10-30-one-click-setup` §4.0.
- **Pairing**: `POST /api/nodes/pair` gives a code (6 digits, 12 hours, single use, burned after 5 wrong tries; the same computer linked again replaces its silent line).
  The satellite's installer sends it to `POST /api/nodes/join {code, name, address}` and gets a **token** (shown
  once; the Hub keeps only its sha256 in `/code/data/nodes.json`).
- **Registration with a token**: header `X-Hestia-Node-Token`. Unknown/revoked token → 401; a module whose
  `base_url` host is not the satellite's `address` → 403. Admitted instances carry `node: <id>`.
- **Satellite first**: when a name has both a satellite instance that re-registered in the last 180 s and the
  central's own copy, routes go to the satellite first; the central's copy is the fallback (`registry.get`).
- **Relay mode** (the satellite's own Hub): env `HUB_UPSTREAM_URL` (central Hub API), `HUB_NODE_TOKEN`,
  `HUB_NODE_ADDRESS` (its LAN address), written by the installer on `--join`. An ASGI middleware forwards every
  `/api/*` call (except `/api/logs`) to the central, streams included; registrations get the token and their
  addresses rewritten `http://hestia_echo:19021` → `http://<HUB_NODE_ADDRESS>:19031/host/<key>/echo` (base URL and
  absolute URLs in capabilities). The central reaches the module through this Hub; `<key>` comes from the token
  (`relay.host_key`) and never goes in a log. Central unreachable → `502 {"detail": "central Hub unreachable"}`,
  log `[🔄] event=hub_relay_upstream_unreachable`.
  **Programs outside Docker** (`HUB_HOST_MODULES`, `atlas:19030`): Atlas listens on its computer only, so the relay
  registers it the same way; other names → 404, not running → 502. The satellite's modules keep `HUB_API_URL=http://hestia_hub:19001/api`.
- **Two doors** (2026-12-24, `modules/door.py`, started by `python -m src.serve`): port `19001` is published on this
  computer only, for the containers and the programs beside them; the home network sees `19031`, where the central
  answers to `/health`, `/api/nodes/join` and, with a linked machine's token, to `/api/*` (never `/api/nodes*`); a
  satellite only to `/host/<key>/…`. Anything else → 403, log `event=hub_lan_refused`. The door is told by the port of
  the socket, never by the `Host` header. A machine linked before this version must be linked again.
- **Scollega**: `DELETE /api/nodes/{id}` revokes the token and drops that satellite's instances from the table.
- Docker Desktop hides the caller's IP, so the token, not the source address, is what admits a satellite.

---

## API (MVP)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/registry/register` | Register/update one service |
| `POST` | `/api/registry/deregister` | Deregister one service |
| `GET` | `/api/registry/services` | List registered services |
| `GET` | `/api/discovery/module-tools` | Domain to module-tool endpoint map |
| `GET` | `/api/discovery/commands` | Commands from inline `capabilities.commands` + MCP tools (`?client=`); each carries `telegram_group`, `telegram` hints (section, primary, summary, label) and, for MCP tools, the full `input_schema` (clients build their inputs from it) |
| `GET` | `/api/discovery/catalog` | **One catalog** organized by client × type (`?client=webui&type=page,widget&module=scout`): `tool` (MCP, client `*`), `command`, and the UI contributions `page` · `widget` · `quick_action` · `settings_panel` (a panel inside the module's own settings, 2026-10-21) · `connection` (the module's linkable services, `hestia_common.connections`, each with its `source`, 2026-11-19) · `search` (a provider for the WebUI «Search everything» box: `{label, path, icon, order}`, 2026-11-28) · `bundle` (also for a module with connections and no bundle file, `entry: ""`, so the WebUI proxy knows its `api_prefix`) read from each module's `capabilities.ui_manifest` (cached 5 min, refetched when `ui_version` changes). Offline modules keep their last manifest with `online: false`. Each module carries `kind` (`domain` · `core`: the WebUI shows core modules under *Sistema*) and pages may carry `badge {source, field}`. Contract: `docs/work/2026-10-17-client-plugins/SPEC.md` §4.2 |
| `ANY` | `/api/route/{service}/{path:path}` | Proxy request to named service/path. Two styles: **envelope** (POST `{method, headers, query, body, timeout_seconds}`) or **direct passthrough** (real method + query string + raw JSON body; timeout via `X-Hub-Timeout-Seconds`, default 8s). Response is always `{status_code, service, target, payload}`. The target receives `X-Hestia-Deadline` (epoch seconds when the caller stops waiting = now + timeout) |
| `GET` | `/api/ui/map` | *Mappa* read model (WebUI plugin): every service (newest instance, `instances` count) **plus Hub itself**: `online` (re-registered in the last 180 s), `node` (`capabilities.node` or base-URL host), `version`, `last_heartbeat`, `age_seconds`, `topology_tags` + parsed `topology`, `has_ui`, `has_mcp`; top level `revision`, `updated_at`, `online_count`, `offline_count`. `?probe=true` also calls each health endpoint in parallel (`health`: healthy · degraded · unavailable) |
| `GET` | `/api/ui/manifest` | Hub's own plugin manifest (also folded into the catalog in-process) |
| `GET` | `/ui/webui/{file}` | Hub's plugin bundle file (`hub.js`) |
| `POST` | `/api/nodes/pair` | Pairing code for a new satellite `{code, expires_in}` |
| `POST` | `/api/nodes/join` | Satellite installer: `{code, name, address}` → `{node_id, token, name}` (token shown once); 403 wrong/expired code |
| `GET` | `/api/nodes` | Satellites (no token hash) with `modules [{name, online}]` and `online` |
| `DELETE` | `/api/nodes/{node_id}` | «Unlink»: revoke the token, deregister its modules |
| `GET` | `/health` | Hub health |

---

## WebUI plugin (core, *Sistema*)

Hub ships its own "inside view" on the client plugin contract (`hestia_common.plugin_client`, `kind="core"`,
order 100; SPEC `docs/work/2026-10-18-core-modules-and-external-mcp` §A2). Code: `src/modules/inside.py` (manifest +
read model), bundle `ui/` (Lit, `@hestia/webui-sdk`) built in the Docker image's Node stage to `/ui/dist/webui/hub.js`
(`HUB_UI_DIST`, outside `/code/src` so the dev mount does not hide it). `api_prefix` = `/api/ui/`.

| Contribution | Element | What |
|---|---|---|
| Page *Mappa* (`mappa`) | `hub-map` | Every service: online/offline, node, version, last heartbeat, topology tags, instances, UI/MCP badges; group by layer / node / type, search; *Verifica salute* = `GET /api/ui/map?probe=true`. Tiles Services / Online / Offline open their list. Hub unreachable → "Hub non raggiungibile" state |
| Widget *Servizi online* (`online`, auto, s/m) | `hub-online-widget` | online / total + the offline ones by name |

Hub never registers with itself, so two things are done in-process:
- **Catalog**: `discover_catalog(..., local_manifests={"hub": manifest})` adds Hub's manifest (always `online`;
  wins over a registered service with the same name).
- **Routing**: `/api/route/hub/<path>` (unicast, when no service named `hub` is registered) is answered by
  `inside.local_route` — `GET /api/ui/manifest`, `GET /api/ui/map`, `GET /ui/<client>/<file>` (non-JSON as
  `{"raw": text}`, like a proxied module); other paths 404, other methods 405. `target` = `"local"`.
  This is what the WebUI plugin proxy and bundle loader use (`RouteRawAsync("hub", …)`).

---

## Constraints

- No database dependency: only the local registry snapshot, and Hub works without it.
- No domain logic.
- Restart-safe: the snapshot restores routes at once; services still re-register every 60 s.


## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## Registration validation (read this when a service "disappears")

Hub **rejects** a registration (422) when topology tags repeat a dimension or use a value outside
`ALLOWED_TOPOLOGY_DIMENSIONS`, or when `tags` miss the `service_type`. The service only logs a warning and is
unreachable through Hub. Argus (duplicate `layer:`/`domain:` + `domain:system`) and Metis (`domain:improvement`,
`status:alpha`) were rejected this way; fixed by tag cleanup and by adding `system`, `improvement`, `alpha`.
Themis (`settings` tag, `layer:core`, `domain:settings`) and Metis (`improvement` tag) had the same fate: `settings` and
`improvement` added to `ALLOWED_TAGS`, `settings` to `domain:`, Themis moved to `layer:foundation`. The unit test
`tests/test_compose_registration_tags.py` validates every compose service's tags against these lists (W5: the tags
and `domain:` values `images, appearance, home, people, food, office, deadlines` of the seven new modules were
added after CI caught them, and the test also checks each `module_kit` registration). Plutus
(`finance`, 2026-10-19, then `voice` for Echo on `layer:cognition`, 2026-10-22) were the latest: a new domain module adds its tag to `ALLOWED_TAGS` and `domain:` here. 2026-10-30: `mood` (Psyche, «Mood»).

Tag `coach` (2026-10-20): a module that serves `GET /api/coach/needs` (`hestia_common.coach`) carries it; Chronos
finds the coaches of the weekly plan with `GET /registry/services` filtered on this tag. `test_coach_modules_carry_the_coach_tag`
checks Hercules, Hygieia and Plutus.

`capabilities.owns_tool_domains: [...]` lets a non-`layer:domain` service own a tool domain in Oracle's tool
filtering (Argus and Hephaestus own `system`, so Forge/system tools reach the LLM).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «System map»; catalog tool/command entries carry `summary` and `telegram_group` (area, `hestia_common.areas`); map offline text «Map not reachable».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): texts and page descriptions that spoke of «Hestia» as the assistant use the chosen name (`{assistant}`).

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Plain errors in the plugin (2026-11-28)

The plugin decides «offline» / «not available» on `r.status` (the host now gives `r.error` as a sentence for people, not a code). Dossier `docs/work/2026-11-28-real-test-webui-fixes`.

### Connections kept open (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
uvicorn runs with `--timeout-keep-alive 75`: with its default of 5 seconds the Hub closed a connection a client was about
to use again, and now and then a page or a module got «connection reset» (502/503) for no reason.

`GET /api/discovery/commands` also returns `silent`: the services whose tools could not be read (starting, or off). They are
asked again after 3 seconds; an empty answer used to be kept like a good one. When missing
tools arrive the registry revision grows (reason `tools`) and the clients that keep a list (Telegram) read it again.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

The map says how long ago in the owner's language and shows the names of the modules, not their ids.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): the address of a routed call is encoded again before it leaves, so names with spaces or `#` reach the service; an envelope that is not valid is a 422; a service that is off no longer slows the list of tools of the others (1.5 s, asked again after 30 s). The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. the standalone compose of the module builds again (from the repository: the shared code lives outside its folder).

**Copy on the devices** (2026-12-24): the `bundle` entry of the catalog carries the module's `offline` block as declared (`hestia_common.plugin_client.on_device`).

**2026-12-25** (dossier `docs/work/2026-12-24-real-test-fixes`): `src/serve.py` opens the two doors with `socket.create_server`; who reaches them is decided by the ports compose publishes.

**2026-12-25** (dossier `docs/work/2026-12-25-from-zero-and-power-cut`): The registry and the machines are written with `safe_file` (whole after a power cut).

**2026-12-31** (dossier `docs/work/2026-12-31-all-listing-data`, step 4): a relay can run outside Docker beside Atlas (`Hestia-Atlas/link.py`). Env only for that: `HUB_PORT` (19001), `HUB_LAN_PORT` (19031), `HUB_LOCAL_ADDRESS` (empty = every address; there `127.0.0.1`, so the open door stays inside the computer), `HUB_DATA_DIR` (`/code/data`).

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): the Hub's own refusals carry `problem`: `off` (not registered, no instance answers) or `slow` (it took too long). `hestia_common.failures` and the site turn it into words.

**2027-01-01** (dossier `docs/work/2027-01-01-a-build-for-every-change`): `/api/route/hub/health` answers 200 like every module; an update asks it there.
