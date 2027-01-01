# Hestia-Atlas

Role: Integration service running on host OS (Windows/Linux), not in Docker.
Named after Atlas, conveying strength and support for shared fetching.

## Purpose

Provides a shared API for HTML fetching so all Hestia services can reuse one hardened fetch layer.
Primary use case: read a page the way the owner's own Edge shows it. A site that refuses is not got round.
Policy: only the owner's real Edge (no plain requests, no headless browser), with its window minimised: `run_in_edge` minimises it as soon
as it exists and works in that one tab: a new tab, a background one too, brings the window in front of the owner's
work (`tests/edge_window_check.py` measures it on Windows). A page that asks «are you a person?» is given back as
`blocked` and the window stays where it is: that listing waits for the owner to open it (below, «Pages the owner opens»).

## Endpoints

- GET `/health`
- GET `/api/web/search?q=&read=3` (below)
- POST `/api/web/read` `{url, timeout_seconds}` → `{title, url, text}`: the words of one page
- POST `/api/fetch/html` (the HTML, for modules)
- GET `/api/recipes` · POST `/api/recipes/{name}/run` · POST `/api/recipes/run` (site recipes, below)
- GET `/api/graphics?port=` → `{known, total_mb, free_mb, addresses, engine_found, programs[{name, mb, engine}]}`: who uses the graphics card
  of this computer (`app/graphics.py`; NVIDIA). `engine` = the program that answers on `port`, with its family. Names only: command lines are
  never returned nor logged. Oracle asks before a local model.

Port **19030** (`FETCH_PORT`; `SERVICE_BASE_URL` must name the same one). Only `http`/`https` addresses are opened.

## Web search (`app/search.py`, dossier `docs/work/2026-12-23-web-search-own-browser`)

- Tool `web_search(q, read?)`: the engines are recipes (`duckduckgo`, then `bing`) opened in Edge; the first `read` pages
  (default 3, max 5) are read as text, one after the other. No account, key or service in the middle.
- `status`: `ok`; `empty` = nothing was found (the engine says so, or every engine
  answered only about something else); `unavailable` (HTTP 503) = nobody could search. The next
  engine is tried when one is blocked, too slow, unreadable (`event=atlas_recipe_broken`) or off topic
  (`event=web_search_off_topic`: results without a word of the question).
- Everything fits in 26 s, because the assistant waits 30 for a tool. Own profile `data/search_profile`: a search never waits
  for listings being read. Addresses of the home network are never opened from a result.

`/api/fetch/html` request body:

```json
{
  "url": "https://www.idealista.it/immobile/35072211",
  "timeout_seconds": 30,
  "wait_ms": 3000,
  "strategy": "edge_cdp",
  "cdp_endpoint": null,
  "pictures": 0
}
```

`pictures` (0-4): how many of the pictures the page declares as its own (product, article) come back as bytes,
`pictures: [{url, mime, data_b64}]`, taken by the same browser; only from public addresses, also through redirects. Who reads the page
with `hestia_common.product_page` (name, brand, price, materials of a shop page) does not open the shop a second time.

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

- `edge_cdp` (default) and `cdp` mean the same: the owner's Edge.
- The page counts as open when its document is there; «networkidle» is waited for a few seconds only (portals with
  adverts never reach it). `http_status` is the real one: 404/410 = the listing is gone.
- `blocked` = an anti-bot marker **and** almost no words to read (`BLOCKED_MAX_WORDS`): the portals load that script on
  every page. One browser at a time per profile (`_edge_locks`), the profile folder is locked by the running one (dossier `docs/work/2026-12-22-daily-use-acceptance`).

## Pages the owner opens (`extension/`, `app/opened.py`)

Some sites answer Atlas with their check, and Hestia does not get round it. When the owner opens a listing in their own Edge
(or Chrome), the small extension of this folder hands that page to Atlas: `POST /api/fetch/opened {url, html}` →
`{status: started | check}`. Atlas gives it through the Hub to the module that reads that site (`READERS`, today Scout).

- The extension runs only on the listing pages of Idealista and Immobiliare.it. It opens, clicks and changes nothing, has no
  permission of the browser besides calling this computer (`127.0.0.1:19030`), and leaves out what follows the `?` of the address.
- Only the listing leaves the browser: `page.js` builds a new page with the parts Scout reads (`PARTS`), of the site's data only the
  house, of the gallery only the addresses of the photos. Menus, forms, other scripts and whatever says who is logged in stay there.
  When a reader of Scout learns a new part, add it to `PARTS` too.
- If the site moved to another page in the same tab before the listing was drawn, nothing is handed over.
- Because the whole page does not leave, «sold» written elsewhere on the page is not seen this way.
- Atlas takes a page only from that extension: its id comes from the `key` of the manifest, and a web page cannot send that
  origin (403); a call from another computer is refused too. A page that is not a listing of the two sites is a 422. The page itself is not kept nor logged: the module keeps the house only.
- The mark on the icon: a tick = handed over; a dash = left out (a rental, or no house on the page), the title says why; «!» = Atlas is off or Hestia did not take it, the title says which.
- Set up once by hand, because Edge lets no program add an extension that is not in its store: double click `extension.bat`, switch
  on «Developer mode», «Load unpacked», the `extension` folder. Keep the folder where it is. After an update of Hestia press the
  reload arrow on the extension's card when its version changed.

## Hub registration

Registers as service `atlas` in Hub with capability `fetch_html_endpoint=/api/fetch/html`.
Other services reach Atlas via Hub routing: `/api/route/atlas/api/fetch/html`.

## Host startup (`host.py`)

- Windows: the installer prepares it and puts it among the start-up apps (`link.py --start`: `HKCU\…\Run`, value «Hestia - Atlas»,
  a small `Hestia - Atlas.exe` beside this folder that opens no window). The Task Manager lists it and can switch it off. It is not
  a service: a service has no desktop and could not show the owner a site's check in Edge. What it does is in
  `data/atlas.log`; `python host.py --stop` stops it, `unlink.bat` takes it off (start, firewall, link).
  Keep it in one fixed folder: an antivirus may ask about it, and that folder is what the owner allows. By hand: `run_host.bat`. It listens on this computer only: Docker Desktop reaches it anyway.
- On a satellite (Hestia on a Raspberry, Edge on this PC) it starts too, and the PC's small Hub hands it the calls of the
  central home (`/host/atlas`, see `Hestia-Hub/hestia-hub.md` «Machines»).
- Atlas alone for a central home, without Docker and without stopping the Hestia of this PC: `python link.py hestia.local`
  asks for the code (page «Computers and phones», whose file does it all: `install.ps1 -Helper`) and Windows asks once to confirm the firewall rule (the older shortcut goes away in the same step); then Atlas starts by itself, now and with Windows (`link.bat` = the same with a double click); on Linux `python host.py` starts
  Atlas and a small Hub of its own (`19041` inside the PC, `19042` on the home network, key needed). The link is kept in
  `data/link.json` (a secret); delete it, and unlink the machine on the central home, to go back. A new address of the PC
  needs a new link. While it is linked, this Atlas works for the central home: a Hestia on this PC does not have it.
- Linux: `./run_host.sh` (Microsoft Edge needed).
- `host.py` makes `.venv` (again when `requirements.txt` changes), starts Atlas, restarts it if it stops, one at a time.
  `python host.py --stop` ends it. Log: `data/atlas.log`.
  The shared code of the repo is found by itself; the Hub is looked for on `http://localhost:19001`. `EDGE_BIN` names
  another browser.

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
- An extracted field with `fields` gives one record per node (title, url and snippet of a result stay together).
- Shipped: `duckduckgo` and `bing` (q → results: title, url, snippet), `page` (url → title, description, headings, text).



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

**2027-01-01** (dossier `docs/work/2026-12-31-all-listing-data`): extension 1.1.0 also tells when the site answers 404 or 410 to a listing the owner
opened (address and answer only, no page); `/api/fetch/opened` takes `status`.
