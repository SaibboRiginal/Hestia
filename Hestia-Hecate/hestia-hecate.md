# Hestia-Hecate 📥

**Role:** Gateway + Dynamic Data Fetcher — Connector Runtime
**Node:** Raspberry Pi (Always-On)
**Stack:** Python · FastAPI · Docker

---

## Responsibility

A gateway runtime that executes provider-facing operations on behalf of domain services. Hecate owns provider auth lifecycles (Google/Outlook), exposes full calendar CRUD, runs the **one mail watcher** of Hestia (new mail → Iris, which dispatches to subscribed modules), and still supports connector-based fetch triggers (calendar).

Hecate registers itself into Hub (service name `hecate`) and remains discoverable as gateway + fetch runtime.

Hecate is the only service boundary that should hold provider OAuth credentials/tokens for Google and Outlook. Domain services must not keep token.json, credentials.json, refresh tokens, or service-account JSON as their runtime source of truth.

---

## Core Features

### Dynamic Connector Registry
- Modules register a connector on startup by providing: `connector_type`, `config` (credentials, parameters), and `owner` (the registering module's name).
- Connectors are deregistered automatically when the owning module deregisters or becomes unavailable (tracked via Hub).
- Multiple modules can register the same connector type with different configs.

### On-Demand Fetching
- A module calls Hecate with a `connector_id` and optional fetch parameters.
- Hecate runs the connector, collects raw data, and returns it directly in the response.
- For calendar sync flows, Hecate also mirrors normalized events into Archive.

### Connector Interface
All connectors implement a common interface:
```
connect() → establishes connection / authenticates
fetch(params) → returns list of raw items
disconnect() → cleans up
```
Adding a new data source = implementing this interface and registering the connector type.

**Current Connectors:**

| Connector | Type Key | Description |
|---|---|---|
| `GCalFetcher` | `gcal` | Fetches Google calendar events via Hub-routed Hecate gateway APIs |
| `OutlookFetcher` | `outlook_calendar` | Fetches Outlook calendar events via Hub-routed Hecate gateway APIs |

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Service health check |
| `GET` | `/api/logs` | Runtime log inspection (limit/level/contains) |
| `GET` | `/api/gateway/providers` | List provider runtime status + registry |
| `GET` | `/api/gateway/auth/status` | Auth/configuration state by provider |
| `GET` | `/api/gateway/outbound/mcp` | Outbound MCP servers (third-party MCP servers Hestia may use): `{servers: [{name, host, auth, status}], how_to}` from the card «External MCP servers» (and old hand-written `HECATE_MCP_<NAME>_URL/_KEY`), never a key (`app/core/outbound.py`); shown on WebUI *Accessi AI → Servizi esterni* |
| `POST` | `/api/gateway/auth/refresh/{provider}` | Re-acquire token via provider.refresh() (real OAuth refresh) |
| `GET` | `/api/gateway/auth/google` | «Google» card (Connections and the guided setup): `{client_set, linked, pending, auth_url, redirect_uri, public_redirect, error}` (never the secret) |
| `POST` | `/api/gateway/auth/google/client` | The OAuth client typed in the page `{client_id, client_secret}` or the downloaded JSON `{json}` (`installed`/`web`) → saved as `HECATE_KEY_GOOGLE_CLIENT_ID/SECRET` in Hecate's `.env` by Hephaestus (`hestia_common.connections`), used at once (`data/google_client.json` is no longer read: link Google again once) |
| `POST` | `/api/gateway/auth/initiate/{provider}` | Start OAuth flow: Google redirect URL or Microsoft device-code |
| `GET` | `/api/gateway/auth/poll/{provider}` | Poll completion of pending OAuth device-code flow |
| `POST` | `/api/gateway/auth/complete/{provider}` | Exchange auth code (or full pasted redirect URL) for token; returns `granted_scopes`, reloads Calendar + Gmail |
| `GET` | `/api/gateway/auth/callback/google` | Redirect target (localhost or Cloudflare tunnel) — verifies state, completes Google flow, returns HTML, notifies Telegram |
| `POST` | `/api/gateway/auth/verify` | Check every provider and push re-auth notifications (with button) for broken ones |
| `DELETE` | `/api/gateway/auth/initiate/{provider}` | Cancel pending OAuth flow |
| `GET` | `/api/gateway/calendar/events` | List events for a provider/calendar |
| `POST` | `/api/gateway/calendar/events` | Create event on target providers; optional `calendar_id`, `nag` (false = history events that must not remind) |
| `POST` | `/api/gateway/calendar/calendars` | Ensure a secondary calendar by name `{name, provider}` → `{status, calendar_id}` (idempotent, cached; e.g. «Workouts» owned by Hercules) |
| `POST` | `/api/gateway/maps/around` | Real ways (car, foot) from a point to the given places and to the nearest important services |
| `GET` | `/api/gateway/maps/find` | Position of an address, to the street number (`q`) |
| `GET` | `/api/gateway/weather/now` | Current weather at `place` (saved place name/id, city, or empty = Casa) |
| `GET` | `/api/gateway/weather/forecast` | Daily forecast `date_from`–`date_to` (max 16 days), `hourly=true` adds the hours; `status` ok · needs_place · place_not_found · out_of_range · error |
| `POST` | `/api/gateway/weather/at` | Many `{id, place, at}` pairs in one call → weather at that place and hour (agenda chips) |
| `GET` | `/api/gateway/weather/place` | Resolve a place (saved → lat/lon, else geocoding) |
| `GET` | `/api/gateway/weather/places` | Saved personal places resolved, as setting options `{value, label, ok}` |
| `PUT` | `/api/gateway/calendar/events/{id}` | Update event on target provider |
| `DELETE` | `/api/gateway/calendar/events/{id}` | Delete event on target provider |
| `GET` | `/api/gateway/mail/status` | Gmail state (authorized, can_send, error) |
| `GET` | `/api/gateway/email/messages` (alias `/api/gateway/mail/messages`) | Mail search: `q` = Gmail syntax, raw IMAP criteria (`FROM "x"`, translated for Gmail) or free text; `since` = ISO date; `limit`; `light=true` = headers and first words only. Gmail API (OAuth). Auth failure → `status=error`, `action_required=reauth_google` + Telegram notification |
| `GET` | `/api/gateway/email/messages/{id}` | Single message (Gmail id or Message-ID): `body` = clean text; `html=true` adds the mail as it was made and its `files` |
| `GET` | `/api/gateway/email/messages/{id}/files/{file}` | A file or picture of the mail `{data_b64, …}` |
| `GET` | `/api/gateway/email/ids` | Every mail a search finds, however many, ids only, newest first (`q`, `since`) |
| `POST` | `/api/gateway/email/headers` | `{ids}` (200 at most) → headers and first words |
| `POST` | `/api/gateway/email/change` | `{ids, what: read\|unread\|archive\|inbox\|trash\|untrash}`; 409 when `gmail.modify` was not granted. Never a deletion for ever |
| `POST` | `/api/gateway/email/send` (alias `/api/gateway/mail/send`) | Send via Gmail API (`gmail.send`) an email the owner approved: `{id, code}` of Iris' outbox, never a text (403 when not approved, 503 when Google is not linked) |
| `POST` | `/api/gateway/mail/watch/run` | One mail check (history API) → new headers pushed to Iris; body `{trigger}` (agenda job `hecate.mail_watch`) |
| `GET` | `/api/gateway/mail/watch` | Watcher state: agenda job, interval, cursor/last check/last error/pending, Pub/Sub push status |
| `POST` | `/api/gateway/mail/watch/renew` | Renew Gmail push (`users.watch` on the Pub/Sub topic); `inactive` when not configured |
| `GET` | `/api/gateway/drive/status` | Google Drive state `{connected, scope_ok, error}` (scope `drive.file`) |
| `GET` | `/api/gateway/drive/files?folder=` | Files of `.hestia/<folder>`: `[{id, name, size, created_at, app_properties}]` |
| `POST` | `/api/gateway/drive/upload/start` | `{folder, name, mime, size, app_properties}` → `{upload_id}` (Drive resumable upload) |
| `POST` | `/api/gateway/drive/upload/{upload_id}/chunk` | `{offset, data_b64}` (≤ 2 MB, multiple of 256 KiB except the last) → `{received, done, file?}` |
| `GET` | `/api/gateway/drive/files/{id}/chunk?offset=&length=` | `{data_b64, eof, size}` |
| `PATCH` | `/api/gateway/drive/files/{id}` | `{app_properties}` |
| `DELETE` | `/api/gateway/drive/files/{id}` | Move to the Drive trash |
| `GET` | `/api/gateway/garmin/status` | Garmin state `{connected, tokens, waiting_code, last_sync, last_error}` |
| `POST` | `/api/gateway/garmin/connect` | «Link Garmin»: Hermes secret form (email + password) to the owner |
| `GET` | `/api/gateway/connections` | Hecate's linkable services, shared shape `{id, label, icon, what, group, keywords, state, detail, step, actions, test}` (`?place=setup`: only the ones offered in the setup) |
| `POST` | `/api/gateway/connections/{id}` | The current step's values `{values}` → `{item, open_url?, message?}`; refused → 422 with the reason in words |
| `POST` | `/api/gateway/connections/{id}/{action}` | A button of the card (`sync`, `again`, `cancel`, `client`, `hide`) → `{item, …}`; `test` → `{result: {ok, detail, facts, at}}` |
| `POST` | `/api/connections/reload-keys` | Hephaestus wrote a `HECATE_KEY_*`: re-read them from `.env` → `{keys}` (names only) |
| `GET` | `/api/gateway/connections-overview` | Every module's connections in one list (Hub catalog + each module's `connections`) `{items, display, unreachable}`: tool `connections_status` |
| `DELETE` | `/api/gateway/connections/{id}` | Unlink → `{item}` |
| `POST` | `/api/gateway/garmin/login` | Target of the secret form and of the Garmin card in Connections `{direct?, values: {email, password} \| {code}}` → `connected \| needs_code` (second form, or with `direct` the code asked in the page) |
| `DELETE` | `/api/gateway/garmin` | Forget Garmin (delete the tokens) |
| `GET` | `/api/gateway/garmin/day?day=` | One normalised day (sleep, steps, resting HR, body battery, HRV, readiness, stress, activities) |
| `POST` | `/api/gateway/garmin/sync` | `{days}` (default 2) → feed `wearable.daily` per day (agenda job `hecate.garmin.sync`, daily 09:30) |
| `POST` | `/api/gateway/phone/push` | Phone webhook, header `X-Hestia-Phone-Token`: `{type: state, wifi, home?, charging, battery}` · `{type: notification, app, title, text}` |
| `GET` | `/api/gateway/phone/status` | Last phone state, configured, apps filter |
| `POST` | `/api/ingest/trigger` | Trigger a domain connector fetch (legacy; calendar connectors only — mail goes through the watcher) |
| `POST` | `/api/ingest/calendar/trigger` | Sync calendar events from providers into Archive |

### Google setup (one-time, ~5 min)

> **Every owner creates their own Google app** (Marko 2026-12-14): Hestia ships none, so no client secret is in the
> repository or in the public images. The card in Connections shows these steps.

> History: the old flow used the "out-of-band" redirect (`urn:ietf:wg:oauth:2.0:oob`).
> Google blocked OOB in January 2023, so the consent page always failed with
> `Error 400: invalid_request`. The current flow uses a **loopback redirect + PKCE**.

1. Google Cloud Console → *APIs & Services* → enable **Google Calendar API**.
2. *OAuth consent screen* → User type **External** → add your Google account to *Test users*.
   Then press **Publish app → In production**. In *Testing* mode Google kills refresh tokens
   after **7 days** (`invalid_grant`). Unverified "In production" is fine for personal use:
   you just click *Advanced → Go to app (unsafe)* on the consent page.
3. *Credentials* → *Create credentials* → *OAuth client ID* → type **Web application**, and in *Authorized redirect
   URIs* add exactly `https://saibboriginal.github.io/Hestia/google.html` (`google_oauth.RETURN_PAGE`). Google sends the
   browser to that page, which brings it back to the Hestia the owner was using: it works from any device.
   A client of type **Desktop app** (the old guide) goes on working, but Google sends the browser to `localhost`: it
   completes by itself only on the computer where Hestia runs, elsewhere the address of the last page is pasted by hand.
4. WebUI → **Connections** → Google: type the client ID and secret (or paste the JSON). Hestia saves them as
   `HECATE_KEY_GOOGLE_CLIENT_ID/SECRET` in Hecate's `.env` (never by hand) and uses them at once.
5. Authorize — pick one:
   - **From the site, any device:** Connections → Google → «Link Google»; after the consent the browser comes back to
     the card by itself, linked.
   - **From Telegram:** ask "collega Google Calendar", open the link, grant access; the last page has a button that
     copies its address: paste it in the chat.
   - **Host script (Desktop app client only):** `google-oauth.bat` (Windows) or `./google-oauth.sh` (Linux/RPi with browser).
     Writes `data/google_token.json` and hot-reloads Hecate via `POST /api/gateway/auth/refresh/google`.
6. Check: `GET /api/gateway/auth/status` → `runtime.active` contains `google`.

**Troubleshooting**

| Symptom | Cause / fix |
|---|---|
| `Error 400: invalid_request` (OOB) | Old code. Update Hecate. |
| `redirect_uri_mismatch` | The *Web application* client lacks the redirect address: add `https://saibboriginal.github.io/Hestia/google.html`. |
| `access_denied` | Consent refused, or account not in *Test users*. |
| `invalid_grant` after ~7 days | Consent screen in *Testing* → publish *In production*, re-authorize. |
| `invalid_grant` on complete | Code already used/expired (~10 min) → initiate again. |
| No `refresh_token` returned | Remove the app at myaccount.google.com/permissions, re-authorize. |
| `state mismatch` | URL from an older attempt → use the latest link. |

### Connections: one list, one card (2026-11-07, shared contract 2026-11-19)

Every account or device Hecate links is a **connector** on the shared contract `hestia_common.connections`
(`app/connections.py`, dossier `docs/work/2026-11-19-unified-connections`): Hecate declares them with
`PluginClient.webui(entry="", api_prefix="/api/gateway/").connections(hub)`, and the WebUI page **Connections**
(`/connections`, SDK element `<hxk-connections>`) draws them next to the ones of every other module (Apollo's
ComfyUI, Lares' Home Assistant…), grouped Accounts / Devices / Home services, with a «Test» button on each card.
The guided setup shows the ones with `in_setup`. Hecate has no WebUI bundle of its own any more (the old
Devices page and `ui/` are gone; `/p/hecate/devices` redirects to `/connections`).

A typed secret is saved by Hephaestus into Hecate's `.env` as `HECATE_KEY_<NAME>` and re-read live
(`POST /api/connections/reload-keys`); sign-in tokens stay in `data/` (`google_token.json`, `outlook_token.json`,
Garmin tokens).

| Connector | Group | Steps |
|---|---|---|
| `google` | account | OAuth client of Google Cloud (id + secret or the JSON → `HECATE_KEY_GOOGLE_CLIENT_ID/SECRET`, and its type `web`/`desktop` → `HECATE_KEY_GOOGLE_CLIENT_KIND`; none saved = `desktop`) → «Link Google» opens Google's page → waits (the browser comes back with the answer; pasted by hand with a Desktop client) → connected; actions «Link again», «Change Google Cloud access». Optional inside it, when linked: «New emails at once» (`GmailInstant`, Gmail Pub/Sub): topic + subscription (Themis `hecate.gmail.push_topic` / `hecate.gmail.push_subscription`) + the service account JSON (`HECATE_KEY_GMAIL_PUBSUB_ACCOUNT`, base64) → the stream restarts. One entry, not two (2026-12-24) |
| `outlook` | account | the Microsoft app (client ID, tenant default `common`, optional secret → `HECATE_KEY_OUTLOOK_CLIENT_ID/_TENANT/_CLIENT_SECRET`, short guide + link) → Microsoft's device code shown in the card, polled → connected (refresh token in `data/outlook_token.json`, kept on rotation); actions «Change the Microsoft app», «Unlink» |
| `garmin` | device | email + password (used once, never stored) → the two-step code when Garmin asks → connected, first read in background; actions «Read now», «Unlink» |
| `external_mcp` | home_service | third-party MCP servers, N of them: name + address (setting `hecate.mcp.servers`) + optional key (`HECATE_KEY_MCP_<NAME>`) → «Add and test» (MCP `initialize`); actions «Add a server», «Remove <name>»; «Test» tries each one. Old `HECATE_MCP_<NAME>_URL/_KEY` lines are adopted once (`ExternalMcpConnector.adopt`, `[🔄] event=external_mcp_adopted_from_env`); not in the setup |
| `phone` | device | «Know when I am at home» (Android): «Prepare the links» makes `HECATE_KEY_PHONE` and shows one link for each thing to tell, to paste in MacroDroid (the only program named, with its Google Play page); waits for the first signal, «Show the links again» afterwards; not in the setup |

The old endpoints (`auth/google*`, `auth/initiate|poll|complete/google|microsoft`, `garmin/*`) stay for Telegram,
the assistant tools and the secret forms; the connectors call the same code.

### OAuth Flow (API)

**Google (redirect flow — default):** authorization code + PKCE (`core/google_oauth.py`).
1. **Initiate**: `POST /api/gateway/auth/initiate/google` → `auth_url`, `redirect_uri`, `public_redirect`.
   Redirect URI: `GOOGLE_OAUTH_REDIRECT_URI` (when public) → `RETURN_PAGE` with a *Web application* client → Cloudflare tunnel URL (`GOOGLE_TUNNEL_URL_FILE`,
   default `/code/data/tunnel-url.txt`, written by `cloudflare-tunnel.bat`) → `localhost:19003`.
   The pending session (state + PKCE verifier) is persisted to `data/google_oauth_pending.json`
   (TTL 15 min): a restart between initiate and complete does not break the flow.
2. **Complete**, any of:
   - *Web application* client, started from the site → Google opens `RETURN_PAGE` (`Hestia-WebUI/phone-app/google.js`,
     GitHub Pages). `state` = `<random>.<base64url {o: address of the site, l: language}>`, the address told by the card
     (`?browser=`, `hestia_common.connections.browser_address`). Home addresses are opened at once, any other is shown
     first and opened by the owner; without an address (chat) the page offers to copy its own. The site receives
     `/connections?open=hecate.google&back=<answer>` and the card posts it as `code`. The page keeps nothing; the code is
     worth nothing without the client secret and the PKCE verifier, that never leave Hecate.
   - tunnel running → open the link from ANY device (phone too), grant Calendar + Gmail:
     the browser returns through the tunnel to `/api/gateway/auth/callback/google`, done. **Zero manual steps.**
   - no tunnel, browser on the Docker host → same callback via localhost, done.
   - no tunnel, phone → final localhost page does not load (expected): paste the full URL
     (or the `code=` value) in Telegram, or `POST /api/gateway/auth/complete/google {"code": "<url|code>"}`.
   `state` is validated when present. Errors return `{"detail": {"error", "hint"}}`.
3. Token → `GOOGLE_TOKEN_FILE` (volume, survives restarts); Calendar registry and Gmail reloaded;
   confirmation pushed to Telegram (warns if Gmail scope was not granted).

> Quick-tunnel URLs change at every restart: with a *Web application* client add the current
> `…/api/gateway/auth/callback/google` to the authorized redirect URIs (or use a fixed named tunnel
> and `GOOGLE_OAUTH_REDIRECT_URI`). *Desktop app* clients accept any localhost redirect but not the tunnel.

**Google (device_code flow — requires Desktop/TV client type):**
Set `GOOGLE_OAUTH_FLOW_MODE=device_code`. Returns `user_code` + `verification_url`; Hecate auto-polls
in background and notifies success/failure/timeout on Telegram. Google rejects it for "Web application" clients.

**Microsoft (device_code flow):** `user_code` + `verification_url`, poll for completion.

**Poll**: `GET /api/gateway/auth/poll/{provider}` → `authorized | pending | no_pending_flow | error`.

MCP/Hub tools: `gateway_auth_status`, `gateway_auth_verify`, `gateway_auth_initiate_google`,
`gateway_auth_complete_google`, `gateway_auth_initiate_microsoft`, `gateway_auth_poll` (the generic
`gateway_auth_complete` tool was a double of the Google one, removed 2026-11-14; the endpoint
`/api/gateway/auth/complete/{provider}` stays). `connections_status` (section «Linked accounts»): every module's
connections and their state, from `GET /api/gateway/connections-overview`.

### Token Refresh

`POST /api/gateway/auth/refresh/{provider}` now calls `provider.refresh()` which:
- Google: re-calls `_load_credentials()` → triggers `creds.refresh(Request())` → rebuilds the API service client
- Outlook: re-calls `_setup()` → MSAL re-acquires access token with refresh token or client credentials

Falls back to full registry reinit if no providers are active.

### Periodic Auth Re-Check

Hecate re-checks provider auth status every `hecate.auth.recheck_interval` seconds (central setting, default 3600 s = 1 hour, 0 = only at startup; live). If a provider is still unavailable, a fresh `service.action_required` notification is pushed via Hermes. Hermes dedup for recurring events is time-limited so persistent failures are re-notified instead of being permanently silenced.
Since 2026-12-24 (dossier `docs/work/2026-12-24-real-test-fixes`): only for an account that was linked; calendar and mail
both out = one notice; the mail alone out says why (`mail_gateway.trouble()`: `scope` · `api_off` · `access`), and the
Google card says the same (`mail_trouble` of `GET /api/gateway/auth/google`). The button carries `connection:
"hecate.google"`: the site opens the card and starts the sign-in, Telegram runs the command. Hecate closes the notice
(`closes: hecate.<action>`) when Google works again or is unlinked.

### Token Persistence & Recovery

**Token persistence (Google):** After every successful credential refresh or OAuth completion, the refreshed token (access + refresh) is automatically serialized to:
the volume-mounted file at `GOOGLE_TOKEN_FILE` (default `/code/data/google_token.json`), the only place the
token lives, readable only by the account Hestia runs with. The client secret is not in it: its one place is the key saved by the card
(an old file that is the only one to hold its client is left as it is). An old `GOOGLE_REFRESH_TOKEN` / `GOOGLE_TOKEN_JSON` written by hand in `.env` is moved into that file at
start (`providers.google.adopt_env_token`, only when there is no file yet), and an old `GOOGLE_CREDENTIALS_JSON` /
`GOOGLE_SERVICE_ACCOUNT_JSON` into the key `HECATE_KEY_GOOGLE_SERVICE_ACCOUNT` (base64); then those lines are emptied
through Hephaestus (`[🔄] event=google_env_lines_adopted`). The token's own granted scopes are used (asking for scopes
it never had → `invalid_scope`). A cached access token is reused only when its stored `expiry` is in the future.
Client id/secret come from the card's keys and win over the token file.

**`invalid_grant` recovery:** a revoked/expired refresh token is dropped (file deleted), so the next
sign-in from the Google card starts clean. With no valid candidate a `service.action_required` notification with the
"🔑 Riautentica Google" button is pushed (startup + every `hecate.auth.recheck_interval` seconds).

`POST /api/gateway/auth/refresh/{provider}` refreshes active providers and fully reloads the
registry when any provider is still unavailable (e.g. token file just written by the host script).

### Central settings (Themis)

Tunables are declared in `app/core/hecate_settings.py` (owner `hecate`) and changed from WebUI/Telegram;
they are not env vars. All apply **live** (read at use time).

| Key | Type | Default | Effect |
|---|---|---|---|
| `hecate.calendar.backfill_days` | int (giorni) | `7` | Days back fetched on each calendar sync |
| `hecate.archive.route_timeout` | int (s, advanced) | `8` | Timeout for Hub-routed Archive writes |
| `hecate.archive.calendar_write_timeout` | int (s, advanced) | `10` | Timeout for calendar item writes to Archive |
| `hecate.auth.recheck_interval` | int (s) | `3600` | Periodic provider auth re-check + re-notify (0 = only at startup) |
| `hecate.auth.notify_cooldown` | int (s, advanced) | `300` | Min gap between identical action-required notifications |
| `hecate.mail.watch_interval` | int (s) | `900` | Default recurrence of agenda job `hecate.mail_watch` (min 60) |
| `hecate.mail.safety_interval` | int (s, advanced) | `21600` | Recurrence of `hecate.mail_watch` when Gmail Pub/Sub push is configured (safety net) |
| `hecate.weather.cache_minutes` | int (min, advanced) | `30` | Forecast cache per place; a stale copy answers when Open-Meteo is down |
| `hecate.phone.home_wifi` | list | `[]` | Home Wi-Fi names: the phone on one of them = «at home» (empty = the phone sends `home`) |
| `hecate.phone.app` | list | `[]` | Apps whose phone notifications are passed on (feed `phone.notification`); empty = every app the phone sends |
| `hecate.log.level` | enum | boot `LOG_LEVEL` | Log verbosity |

Hecate also follows the personal setting `themis.personal.places` (Casa, Lavoro, Palestra…: name, address, kind,
optional lat/lon).

Endpoints: `GET /api/settings/effective`, `POST /api/settings/reload` (used by Themis).

### Environment Variables

Env holds only secrets, infrastructure and credential-bound deployment choices
(provider enable flags, OAuth flow mode/scopes, Outlook user id).


| Variable | Default | Description |
|---|---|---|
| `HUB_API_URL` | `http://hestia_hub:19001/api` | Hub routing base URL |
| `HECATE_SERVICE_BASE_URL` | `http://hestia_hecate:19003` | URL reported to Hub registry |
| `HECATE_SERVICE_VERSION` | `1.0.0` | Version reported to Hub |
| `HECATE_KEY_MCP_<NAME>` | — | Key of an external MCP server (optional, sent as Bearer), written by Hestia from Connections; name and address are the setting `hecate.mcp.servers`. Old hand-written `HECATE_MCP_<NAME>_URL/_KEY` still work and move into the card on the next start |
| `HECATE_KEY_GOOGLE_CLIENT_ID` | — | Google OAuth client ID, written by Hestia from Connections → Google (never by hand) |
| `HECATE_KEY_GOOGLE_CLIENT_SECRET` | — | Google OAuth client secret, written the same way |
| `GOOGLE_REFRESH_TOKEN` · `GOOGLE_TOKEN_JSON` | — | Not needed (Connections → Google). Old lines written by hand are moved into the token file once, then emptied |
| `GOOGLE_TOKEN_FILE` | `/code/data/google_token.json` | Persistent token cache (volume-mounted `data/` dir) |
| `GOOGLE_OAUTH_REDIRECT_URI` | `http://localhost:19003/api/gateway/auth/callback/google` | Loopback redirect used by the OAuth flow |
| `GOOGLE_OAUTH_SCOPES` | `calendar gmail.readonly gmail.send gmail.modify drive.file` (full URLs) | Space/comma separated scopes |
| `HECATE_KEY_GOOGLE_SERVICE_ACCOUNT` | — | A Google service account (base64 JSON), only when one was used before: an old `GOOGLE_CREDENTIALS_JSON` / `GOOGLE_SERVICE_ACCOUNT_JSON` line is moved here once, then emptied |
| `HECATE_KEY_OUTLOOK_CLIENT_ID` · `_TENANT` · `_CLIENT_SECRET` | — | The Microsoft app, written by Hestia from Connections → Outlook (never by hand); sign-in token in `data/outlook_token.json` |
| `GOOGLE_OAUTH_FLOW_MODE` | `redirect` | `redirect` (PKCE; any device with the Cloudflare tunnel, paste-URL fallback otherwise) or `device_code` (Desktop/TV clients only) |
| `GOOGLE_TUNNEL_URL_FILE` | `/code/data/tunnel-url.txt` | Public tunnel URL written by `cloudflare-tunnel.bat`, used as redirect base |
| `GOOGLE_OAUTH_REDIRECT_URI` | `http://localhost:19003/api/gateway/auth/callback/google` | Redirect URI for `redirect` flow mode |
| `HECATE_MAIL_WATCH_STATE` | `/code/data/mail_watch.json` | Mail watcher state file (history cursor, pending ids) |
| `HECATE_KEY_GMAIL_PUBSUB_ACCOUNT` | — | Gmail instant notices: the service account JSON (base64), written by Hestia from Connections; topic and subscription are Themis settings |
| `GARMIN_EMAIL` · `GARMIN_PASSWORD` | — | Not needed (Connections → Garmin). An old pair written by hand is used once, only when there are no tokens yet |
| `HECATE_GARMIN_TOKENS` | `/code/data/garmin` | Garmin tokens (`garmin_tokens.json`, garminconnect ≥ 0.3), data volume |
| `HECATE_KEY_PHONE` | — | The phone's key (sent in `X-Hestia-Phone-Token`), created in Connections → Know when I am at home; empty = phone webhook off (503) |
| `LOG_LEVEL` | `INFO` | Boot log level only; runtime level = setting `hecate.log.level` |

**Google setup without expiring values:** the client (`HECATE_KEY_GOOGLE_CLIENT_ID/SECRET`) is typed in
Connections → Google, the refresh token lands in `data/google_token.json` after «Link Google». Neither expires; on every
cold start Hecate asks Google for a fresh 1-hour access token. Nothing of it is written in `.env` by hand.

### Google Drive files (`providers/drive.py`)
Generic file API for other modules (first user: Archive's backup, later «Importa ed esporta dati»). Scope
`drive.file`: Hestia sees **only the files it created**. Everything lives under one root folder `.hestia`
(found again by `appProperties.hestia=root`, created on first use); callers name a subfolder (`backup`, `export`…;
`[a-z0-9_-]`). Bytes travel base64 in ≤ 2 MB chunks so the Hub envelope stays small; uploads are Drive resumable
sessions kept in memory (`upload_id`). Errors → `{error, message}` with codes `drive_scope_missing` (409, re-authorize
Google), `no_token`, `drive_api_disabled` (enable *Google Drive API* in the Cloud console), `drive_forbidden`,
`not_found`, `bad_folder`, `bad_chunk`, `bad_offset`, `unknown_upload`. Hecate sends no notification here: the caller
does. Logs `event=drive_upload|drive_download|drive_delete …`. Setup: enable *Google Drive API* and add the scope
`.../auth/drive.file` to the consent screen, then re-authorize Google once.

### Weather (`providers/weather.py`) — dossier `docs/work/2026-10-20-weather-hecate`

Open-Meteo (free, no key): forecast (current, daily, hourly, 16 days, `timezone=auto`) and geocoding (city level:
an address resolves through its city; saved lat/lon skip geocoding). `WeatherService` caches per rounded lat/lon and
answers a stale copy on failure (`[🔄] event=weather_stale`). WMO codes → Italian condition + icon name (sun,
cloud-sun, cloud, fog, drizzle, rain, snow, storm). Tools `weather_now`, `weather_forecast` (tool domain `weather`,
owned by Hecate). Daily recap: `GET /api/module/recap` (capability `recap_endpoint`) gives the piece «Weather» (asked with `next` = today, as «Today» does, it speaks of today)
with one line «Domani a Casa: 10–18°, pioggia 15–17» (warning tone when rainy; no Casa → empty piece). Modules
read it through Hub with `hestia_common.weather_client` (Wardrobe, Chronos, Hercules).

### Devices: Garmin and the phone (`providers/garmin.py`, `devices_api.py`) — dossier `docs/work/2026-10-24-whole-cindy-brainstorm` W4

Hecate owns the devices and only passes data on, as **device feeds** (`hestia_common.feeds`): modules declare
`capabilities.feeds = {kind: path}` in their Hub registration, Hecate discovers them and POSTs each item through the
Hub. Kinds: `wearable.daily` (Hercules: activities + morning check-in; Hygieia: sleep), `phone.notification`
(Plutus: bank app notifications → transactions to review), `phone.state`. The first push after a restart always
reads the Hub registry (an empty cache is never taken as fresh, regression test in `tests/test_devices.py`).

- **Garmin** (B10, `garminconnect`, unofficial): «Link Garmin» in the Connections page opens the form right in the
  card (email, password, then the two-step code there too: `POST /api/gateway/garmin/login {direct: true, values}`),
  so there is no notification to chase; from Telegram or the assistant (tool `garmin_link`) a Hermes secret form
  is sent instead. The password is used once and never stored, only the tokens in `HECATE_GARMIN_TOKENS`. Agenda job `hecate.garmin.sync` (daily 09:30, movable) reads yesterday + today and pushes them; presence
  signal `wearable.woke_at`. A missing part (e.g. HRV on an older watch) is skipped, the day stays.
  Login uses `garminconnect ≥ 0.3.20` (its own Garmin login; the old `garth` one stopped working when Garmin
  changed its sign-in, so old `oauth1/oauth2_token.json` files count as not connected and are removed on the next
  link). A refused login answers 422 with the reason in words (`GarminService.explain`: wrong email/password,
  too many attempts, Garmin not answering) and logs `[🔄] event=garmin_login_failed error=<type>`.
- **Phone** (Cindy 32): since 2027-01-01 the phone opens `GET <site>/api/webui/phone/<key>?home=yes|no` (or `app`, `title`, `text`; `charging`, `battery`, `wifi`): the WebUI
  hands it here as the POST below, because this port answers only on its own computer. «Out» arrives only through the tunnel. The POST `/api/gateway/phone/push` has the header
  `X-Hestia-Phone-Token: <the phone's key>` (Connections → Know when I am at home, kept as `HECATE_KEY_PHONE`). On Wi-Fi change: `{"type":"state","wifi":"%WIFII_SSID",
  "charging":true,"battery":80}` → presence signals `phone.home`, `phone.charging` (overlay state «Outside home», no
  effect; it is on when `phone.home` **or** the house signal `home.present` from Lares is explicitly false — a source
  that never sent anything does not count, fixed in W5) + feed `phone.state`. On a notification of a chosen app: `{"type":"notification","app":"%an","title":"%ntitle",
  "text":"%ntext"}` → feed `phone.notification` when the app is in `hecate.phone.app`.
- Tools (Telegram + WebUI, section «Devices»): `garmin_status`, `garmin_link`, `garmin_sync`,
  `garmin_day`, `garmin_unlink`, `phone_status`. Tests: `tests/test_devices.py`. `phone_status` and `connections_status` say in their description that the app on the phone is linked with `away_status`.
- WebUI: the cards of Garmin and the phone are on the **Connections** page (shared contract above); the old
  Devices page and its bundle are gone.

### Mail (`providers/mail.py`)

Gmail only, via the Google OAuth token (no IMAP, no app passwords): read with `gmail.readonly`, send with
`gmail.send`, read/unread, archive and bin with `gmail.modify` (all in the default scopes). A token from before 2027-01-01 has no
`gmail.modify`: everything is read as before, `can_modify` is false and the Google card asks to link again once.
The text given to models and modules is clean (`hestia_common.mail_text`): no code, no styles, no hidden characters.
`GOOGLE_API_URL` (environment, empty = Google) points Hecate at the invented mailbox of the test bench.
IMAP-style criteria (`FROM "x"`, `SUBJECT "y"`, `SINCE 01-Jan-2026`, `UNSEEN`) are translated to
Gmail search. Auth failure → `status=error`, `action_required=reauth_google` + Telegram re-auth button.

### Mail watcher (`core/mail_watch.py`) — push to Iris

The **only** place in Hestia that looks for new mail; no module polls mail (rule: push, poll only when unavoidable).

- Trigger: Chronos agenda job **`hecate.mail_watch`** → `POST /api/gateway/mail/watch/run` (recurrence from
  `hecate.mail.watch_interval`, default 900 s; editable/pausable in the agenda, re-registered when the setting changes).
  With Gmail Pub/Sub configured each notification also triggers a run, and the job slows to `hecate.mail.safety_interval`.
  Concurrent triggers collapse (the running check runs once more).
- Light check: Gmail **history API** from the stored `historyId` (`messageAdded`); nothing new = one tiny call, no
  search, no body, no LLM. Cursor + state in `HECATE_MAIL_WATCH_STATE` (`data/mail_watch.json`).
- First run (no cursor) initialises the cursor and rings Iris with no mails (`source: first`): she reads the last month on her own.
- New messages → **headers only** (`id, message_id, thread_id, subject, from, to, date, snippet, labels`) →
  `POST route/iris/api/email/incoming {messages, source}`. Iris decides who gets what.
- Iris unreachable → cursor **kept**, ids saved as `pending` and offered again at the next check (nothing lost).
- History expired (Gmail keeps ~a week) → `[🔄] event=mail_watch_history_expired`: search since the last good check
  (`-in:sent -in:drafts`) and a fresh `historyId`.
- Gmail not authorized / auth error → run recorded as `skipped` with `action_required=reauth_google` (no crash loop). The owner gets ONE notice (`_title` «Gmail not connected», `dedupe_key hecate.<action>`) in plain words with the sign-in button — never the internal reason («no refresh token…», which stays in the log).
- Logs: `event=mail_watch_pushed new= source= trigger=`, `[🔄] event=mail_watch_push_failed`, `event=mail_watch_initialized`.

### Gmail push via Pub/Sub (`core/gmail_pubsub.py`, optional)

Inactive until «New emails at once» in the Google card (Connections) has topic, subscription and the service account. Hecate keeps one
**streaming pull** open on the subscription (outgoing connection → real push without a public URL); every message
just runs the normal watcher. `users.watch` expires after 7 days → daily agenda job **`hecate.mail_watch_renew`**
(`POST /api/gateway/mail/watch/renew`), registered only when configured and retired otherwise. Stream errors →
`[🔄] event=gmail_pubsub_stream_failed` with backoff; the periodic check stays as safety net.

#### Gmail Pub/Sub setup (optional, one-time)

1. Google Cloud Console, same project as the OAuth client → enable **Cloud Pub/Sub API**.
2. *Pub/Sub → Topics* → **Create topic** (e.g. `hestia-gmail`). Note `projects/<project>/topics/<topic>`.
3. Topic → *Permissions* → **Add principal** `gmail-api-push@system.gserviceaccount.com` with role
   **Pub/Sub Publisher** (lets Gmail publish on it).
4. *Subscriptions* → **Create subscription** on the topic, delivery type **Pull**. Note
   `projects/<project>/subscriptions/<sub>`.
5. *IAM → Service accounts* → create one with **only Pub/Sub Subscriber** (on the subscription is enough) →
   *Keys* → add a JSON key.
6. WebUI → **Connections** → Google → «New emails at once (optional)»: paste topic, subscription and the JSON key → «Save and turn on»
   (the stream restarts by itself; the JSON is saved as `HECATE_KEY_GMAIL_PUBSUB_ACCOUNT`, never by hand).
7. Check `GET /api/gateway/mail/watch` → `push.configured=true`, `push.active=true`, `push.watch_expiration` set.

## Provider Credential Ownership

- Google and Outlook OAuth material belongs in Hecate runtime configuration only.
- Chronos and Iris may reference Hecate through Hub routes, but they must not store provider tokens as their own source of truth.
- If provider access fails, the first place to inspect is Hecate provider config and logs, not downstream domain modules.



---

## Constraints

- Hecate owns provider auth/runtime and provider gateway orchestration (Google/Outlook); domain modules route provider-facing operations through Hub-routed Hecate endpoints.
- Iris remains the email-domain owner for business APIs (search/send/thread); Hecate may proxy/provider-orchestrate email flows through Iris contracts.
- Generic connector fetches return raw data and remain domain-agnostic.
- Calendar gateway operations can mirror events into Archive to support downstream domain workflows.
- Hecate does not publish notifications directly; downstream services handle dispatch logic.


## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## Telegram menus
Tool titles are plain Italian without emoji; each tool says where it goes on Telegram with `telegram_group` (area) and `telegram={section, primary, summary, label}` (docs/work/2026-10-23-telegram-from-scratch §5.7, checked by `tools/governance/check_telegram.py`). Here: giornata › Calendario: 1; sistema › Account collegati: 5; sistema › Avanzate: 3; giornata › Meteo: 2 (area › section: tools).

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Accounts and devices»; agenda job titles «Check new emails» and «Renew the Gmail watch» (no module name).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): the Google sign-in result page and the sign-in texts use the assistant's chosen name.

**2026-11-27 (connections leftovers, dossier `docs/work/2026-11-27-connections-leftovers`)**: external MCP servers are a
card in Connections (old `.env` lines keep working and are moved in once); Google/Outlook have no on/off switch any
more (`HECATE_ENABLE_PROVIDER_*` removed: listed once their app is typed, configured once signed in); Garmin is
linked only from its card or Telegram (an old `GARMIN_EMAIL/PASSWORD` pair is used once if there are no tokens).

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: Gmail instant notices translated; new email check help without module names.

**2026-12-14 settings cleanup step 2 (`docs/work/2026-12-14-settings-cleanup`)**: `GET /api/gateway/calendar/calendars/options` (calendars of every linked account, main one first; providers `list_calendars()`) feeds «Calendar to import» of the agenda; `GET /api/gateway/phone/wifi/options` offers the Wi-Fi names the phone reported (memory only, last 5) for «Home Wi-Fi». Only this module checks the linked accounts (the duplicate check of system health was removed). Cooldowns and caches are `technical`.

**2026-12-22 (dossier `docs/work/2026-12-22-google-env-leftovers`)**: the old manual Google lines in `.env`
(refresh token, token JSON, service account) are no longer read: moved once into the token file / the key
`HECATE_KEY_GOOGLE_SERVICE_ACCOUNT`, then emptied. Google is linked only from its card in Connections.

**2026-12-22 (dossier `docs/work/2026-12-22-connections-review`)**: Google has «Unlink» (token file and service account
deleted, the typed client stays); every form opened by «Change…» and Garmin's code have «Cancel»; «Link again» while
linked shows the paste field; errors of Google, Outlook, ComfyUI and Home Assistant are sentences, the technical reason
goes to the log; a token that cannot be written to `data/` keeps its old `.env` line.

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
What a client reads when mail, calendar or Drive is not linked is how to link it (`_mail_problem`); the technical reason stays
in the log.

### All-day events (2026-12-22, dossier `docs/work/2026-12-22-pages-redesign` §3.3)

`PUT /api/gateway/calendar/events/{id}`: `updates.all_day` true sends whole days (Google `date`, Outlook `isAllDay`), false a time; a change between the two works.
Outlook's all-day events are created and read as bare dates like Google's, and its times say they are UTC.

in the log. The same when Google fails for another reason: «Google does not answer: try again in a minute.»

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): weather: no network is an answer, not an error page; the places kept in memory are not mixed up between languages, alphabets and number of candidates; an hour with its zone is read in the place's own time; after midnight «today» is today. A linked account that does not answer at start-up is tried again every minute, and only a real refusal asks to link again (`providers/google.py: is_transient`, `was_revoked`); each thread has its own Google connection; Outlook renews its access and reads repeated events; update/delete of an event answer 404 when it is not there and 502 when the provider refuses. `GET /api/gateway/email/threads/{thread_id}` = a whole conversation; the mail headers carry `reply_to`. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. the standalone compose of the module builds again (from the repository: the shared code lives outside its folder). The weather compares names of places in every alphabet.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

The reads that need a POST (`sync_calendar`, `garmin_sync`) are read-only for the chat: they fetch, they change nothing of the owner's.

**2026-12-24** (dossier `docs/work/2026-12-23-github-notices`): an unexpected error is answered with `hestia_common.errors.why`; its whole text is only in the log.

**Port** (2026-12-24): published on `127.0.0.1` only. It answers to Hestia's containers and to the computer where it runs, never to the home network (`docs/ARCHITECTURE.md`, «Ports»). The Google sign-in returns to `localhost`, so it is done on that computer (or the address is pasted on Telegram).

**2026-12-25** (dossier `docs/work/2026-12-24-real-test-fixes`): an error on the last page of the Google sign-in is written with `hestia_common.errors.why`.

**2026-12-25** (dossier `docs/work/2026-12-25-from-zero-and-power-cut`): Google and Outlook sign-ins and the watcher's point are written with `safe_file` (whole after a power cut).

### Maps (`providers/maps.py`, 2026-12-31, dossier `docs/work/2026-12-31-all-listing-data` §8)

Free services on OpenStreetMap data, no key and no card: `routing.openstreetmap.de` for the ways, `overpass-api.de` for the
services, Nominatim for addresses. One request a second, answers kept in `data/maps.json`. `complete: false` = a service did not
answer. Only positions leave the home, never a name; the caller asks only when the owner agreed.

## Linking Google, what 1.2.0 got wrong (2026-12-31, dossier `docs/work/2026-12-31-faults-of-1-2-0`)

`hecate.mcp.servers` is a **list** (it was declared an object, so Themis refused every external MCP server). Microsoft's codes and traces go to the log, the card gets `providers.outlook.refusal()` in words.

- `google_oauth.parse_code_input`: a text is an address only when it **starts** with `http(s)://`. Google's `scope` holds `https://`, so the
  automatic return was read as an address without a query and the whole of it was sent as the code: every link with a client of type «Web
  application» failed. The automatic return is refused without the `state` it left with; a code pasted by hand may come alone.
- The card tells the return address (with a copy button, why it is that one) and what to do if Google refuses it **before** Google
  opens; while it waits it says what the owner must do; a refusal brings the card back with its reason (`failure`).
- `core/google_services.py`: after the link, mail, calendar and Drive are tried one by one; each one switched off in the owner's
  Google Cloud project has its button to the page that switches it on (`services_off`, read again by the card until it works).
- Every refusal of the mail carries `problem` (`not_linked` · `scope` · `api_off` · `offline`) and `fix_url`.
- Errors say their cause in words (`hestia_common.failures`), never «try again in a minute» (weather, Garmin).

**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`): an activity of the watch also carries its highest heart rate (`max_hr`).
