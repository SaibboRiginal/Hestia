# Hestia-Lares 💡

**Role:** The house on Home Assistant («Home») — lights, switches, covers, climate, sensors, scenes, quick actions,
who is at home
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · `websockets` · `hestia_common.module_kit`
**Port:** 19024 · Dossier: `docs/work/2026-10-24-whole-cindy-brainstorm/` (W5, brainstorm A3)

---

## Responsibility

- The only module that talks to Home Assistant. Linked from the **Home Assistant** card on the WebUI page Connections
  (`hestia_common.connections`): address = Themis setting `lares.home_assistant.address`, long-lived access token =
  `LARES_KEY_HOME_ASSISTANT` (written by Hephaestus into Lares' `.env`, re-read live). A new address or token
  reconnects the push stream (`HomeAssistant.configure`); «Test» answers with version, home name and device count.
  Not linked → «the home is not linked», nothing else breaks.
- **Push, not poll**: a websocket to `/api/websocket` (auth, `subscribe_events state_changed`) keeps an in-memory
  mirror of the entities of the domains `light, switch, cover, climate, fan, media_player, lock, scene, script,
  sensor, binary_sensor, person`; one full `GET /api/states` on every (re)connect; reconnect with backoff 5 s → 5 min
  (`[🔄] event=lares_ws_lost`).
- Commands = HA services (`turn_on/off/toggle`, `open/close_cover`, `lock/unlock`, `set_temperature`, brightness in %).
  Devices are found by entity id or by name (exact, then partial; ambiguous → the list of matches).
- **Presence**: the person entity chosen in Themis `lares.person` (options read live from HA) → presence signal
  `home.present` (true when `home`). Hecate's state «Outside home» reads it next to `phone.home`.
- Quick actions (favourites: device, label, room, command) in Archive `home-store`; export/import section `favorites`.

## API (`/api/home`)

`GET /status` · `GET /entities?domain=&q=` · `POST /entities/{entity_id}/{command}` `{value?}` · `GET/POST /favorites`
· `POST /favorites/{id}/run` · `DELETE /favorites/{id}` · `GET /persons/options` (Themis options source). For the WebUI page:
`GET /quick` (quick action chips).

## Tools (Telegram area «Home»)

`home_status`, `home_devices`, `home_command` (undo = the opposite command), `home_scene`, `home_favorite`,
`home_favorite_run`, `home_favorite_delete`.

## WebUI plugin

Page **Casa** (`lares-home`: status, quick actions to run or remove, devices by type with their controls, star = save as quick action); widget «Home»; quick action «Home» (chips from `GET /quick`, Home strip and Ctrl+K) runs `POST /favorites/{id}/run`. Built from `ui/` in the image (`hestia_common.module_kit` `kit.webui`).

## Tests

`Hestia-Lares/tests/test_lares.py`, `tests/test_connection.py` (fake Home Assistant, no network).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: The Casa widget no longer repeats «Home» under the frame title and calls `markEmpty()` when there is nothing to show.


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

**2026-11-19 (unified connections, dossier `docs/work/2026-11-19-unified-connections`)**: Home Assistant is linked from the Connections page; `LARES_HA_URL/TOKEN` are gone. Endpoints of the shared contract under `/api/home/connections` and `POST /api/connections/reload-keys`.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

**2026-12-22 (dossier `docs/work/2026-12-22-connections-review`)**: the saved token is read from `.env` at start (before, a container restart lost it); a Home Assistant turned on later becomes «linked» by itself; an unreachable home is said in plain words.

**2026-12-23** (`hestia_common.errors.why`, dossier `docs/work/2026-12-23-github-notices`): the state of the link says why it failed with the message written for the owner, never the text of a library error.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

A device, a room or a quick action is found in the owner's words (`hestia_common.search.named`).

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): every kind of device has its own services (shutters, locks, thermostats) and an impossible command is refused with words; when the push line falls the house is read again at most every 30 s and ``connected`` says the truth; a silent line is probed every minute; an entity removed in Home Assistant goes away; «at home» is said again every 6 h; no «Undo» where the opposite command would not take it back.

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers; never a command to the house (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`).

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): an unknown error of the page says its cause (the sentence of `host.api`). A refused token is told as «The token of Home Assistant is not valid».

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): the blocks of the page home sit on the WebUI's shared grid (`<hx-board>`): the owner moves and resizes them with «Arrange the blocks».
