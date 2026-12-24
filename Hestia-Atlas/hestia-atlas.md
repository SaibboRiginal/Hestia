# Hestia-Atlas

Role: Integration service running on host OS (Windows/Linux), not in Docker.
Named after Atlas, conveying strength and support for shared fetching.

## Purpose

Provides a shared API for HTML fetching so all Hestia services can reuse one hardened fetch layer.
Primary use case: bypass bot protection by delegating to a real host Edge browser session.
Policy: Atlas is restricted to Edge CDP attach only (no plain requests, no headless fallback).

## Endpoints

- GET `/health`
- POST `/api/fetch/html`
- GET `/api/recipes` · POST `/api/recipes/{name}/run` · POST `/api/recipes/run` (site recipes, below)

Port **19030** (`FETCH_PORT`; `SERVICE_BASE_URL` must name the same one). Only `http`/`https` addresses are opened.

Request body:

```json
{
  "url": "https://www.idealista.it/immobile/35072211",
  "timeout_seconds": 30,
  "wait_ms": 3000,
  "strategy": "edge_cdp",
  "cdp_endpoint": null
}
```

Response body:

```json
{
  "status": "ok",
  "fetch_method": "cdp",
  "url": "https://...",
  "final_url": "https://...",
  "http_status": 200,
  "blocked": false,
  "content_length": 120345,
  "html": "<html>..."
}
```

## Strategy

- `edge_cdp` (default): attach to host Edge with remote debugging.
- `cdp`: alias accepted for compatibility.

- The page counts as open when its document is there; «networkidle» is waited for a few seconds only (portals with
  adverts never reach it). `http_status` is the real one: 404/410 = the listing is gone.
- `blocked` = an anti-bot marker **and** almost no words to read (`BLOCKED_MAX_WORDS`): the portals load that script on
  every page. One browser at a time (`_edge_lock`), the profile folder is locked by the running one (dossier `docs/work/2026-12-22-daily-use-acceptance`).

## Hub registration

Registers as service `atlas` in Hub with capability `fetch_html_endpoint=/api/fetch/html`.
Other services reach Atlas via Hub routing: `/api/route/atlas/api/fetch/html`.

## Host startup

Windows:

```bat
cd Hestia-Atlas
run_host.bat
```

The script auto-creates and uses: `Hestia-Atlas/data/edge_profile`

Linux/Raspberry:

```bash
cd Hestia-Atlas
chmod +x run_host.sh
./run_host.sh
```

The scripts create `.venv` and `Hestia-Atlas/data/edge_profile`, start `python -m app.main` and find the shared code of
the repo by themselves; the Hub is looked for on `http://localhost:19001`. `EDGE_BIN` names another browser.

## Notes for Docker callers

Containers should call through Hub routing (`/api/route/atlas/...`) to stay aligned with Hestia communication policy.
If direct access is needed, use host address reachable from container (`host.docker.internal` on Docker Desktop).


## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## Telegram menus
Tool titles are plain Italian without emoji; each tool says where it goes on Telegram with `telegram_group` (area) and `telegram={section, primary, summary, label}` (docs/work/2026-10-23-telegram-from-scratch §5.7, checked by `tools/governance/check_telegram.py`). Here: memoria › Web: 4 (area › section: tools).

## Site recipes (Cindy 12, `app/recipes.py`, dossier `docs/work/2026-10-24-whole-cindy-brainstorm` wave 3)
- A recipe is a JSON file in `Hestia-Atlas/recipes/` (code in the repo, versioned, Forge fixes it): params, steps
  (`goto`, `fill`, `click`, `press`, `wait`) and fields to extract (selector, `attr`, `all`, `required`, `limit`).
  Validated at load; a malformed file is skipped with a warning.
- Run in the same persistent Edge as fetches (`fetcher.run_in_edge`): no model reads the page at every step. Tool
  `atlas_recipe(name?, params?)` (no name → list); modules call `POST /api/route/atlas/api/recipes/<name>/run`
  `{"params": {...}, "timeout_seconds": 30}`.
- A step that fails or a required field that comes back empty → answer `status: broken` and the log
  `event=atlas_recipe_broken` (WARNING): Argus alerts on it and, when it repeats, proposes the fix to Forge.
- Shipped: `duckduckgo` (q → titles, links, snippets), `page` (url → title, description, headings, text).



**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge. It now follows «Lingua» at startup (`SettingsClient("atlas").follow_personal()`).

## Module agent (Oracle operating mode «agents», 2026-11-17)
The Hub registration declares `when_to_use`, `manual` and `title`: in Oracle's operating mode `agents` they are this module's agent (job area, rules, label in the clients), which works only with this module's tools. Dossier `docs/work/2026-11-06-modules-as-agents`.

**2026-12-23** (`hestia_common.errors.why`, dossier `docs/work/2026-12-23-github-notices`): a recipe asked with wrong parameters answers with the message of the check; the text of a library error stays in the log.

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): the tool that reads a page uses the endpoint's real defaults (wait, strategy, browser address): called as a function it failed on every page.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): Atlas starts again from its folder (it did not find `hestia_common`, and its
old port 19014 is Metis's); a parameter that is the whole address is no longer encoded; the browser no longer closes before
the page opens; a missing browser is a 503; `atlas_recipe` without a name lists the recipes, as its description says.
