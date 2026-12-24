# SPEC — Web search from the owner's own computer

| | |
|---|---|
| **Version** | 1.3 |
| **Source** | user via external chat, 2026-12-23 |
| **Status** | Built, owner's run pending |

## 1. Today (verified in code)
- `web_search` asked the DuckDuckGo «Instant Answer» API: 0 results on 4 ordinary questions out of 4. A real search existed
  only as a recipe nobody used by default.
- `fetch_url` gave the model the whole HTML of a page.
- Atlas (opens the owner's Edge, outside Docker) had to be started by hand, on the port Metis already takes on Windows.

## 2. Goal
Ask something in chat and get an answer read on real pages, with their links, from the owner's computer and connection.
No third-party service, account or key; no new module (owner: «we already have Atlas»). Part of 1.1.0 (owner, 2026-12-24).

## 3. Scope and design
1. `app/search.py`: DuckDuckGo then Bing as site recipes in the owner's Edge; first pages (default 3, up to 5) read
   one after the other as plain text. All within 26 s: the assistant waits 30 for a tool.
2. **Honest outcome**: `ok`, `empty` (the engine says nothing was found), `unavailable` (503). Results that share no word
   with the question are refused: Bing answered a headless browser asking for running shoes with sudoku pages.
3. **Real Edge, minimised window**, not headless: engines refuse a headless one. The search has its own profile, so it
   never waits for a round of listings. Edge ignores `--start-minimized` and a new tab brings the window in front: it is
   minimised as soon as it exists, and one tab does all the work.
4. A result never opens an address of the home network.
5. `POST /api/web/read` = the words of a page, now what `fetch_url` gives; `/api/fetch/html` stays for Scout.
6. **Starts by itself**: `host.py` (standard library only) prepares the environment, keeps Atlas running and is stopped with
   a request file, never by killing processes. The installer adds Python 3.12 when missing and a shortcut in the
   Startup folder (no administrator). **Nothing hidden**: named, minimised windows. The first version ran without a window and
   put Edge off-screen; on the owner's PC the files could not be written any more: Bitdefender had stopped it for its behaviour (`Atc4.Detection`). On Windows Atlas listens on this computer only.
7. **Hestia on a Raspberry, Edge on the PC**: the installer starts Atlas on a satellite too; Atlas still listens on the PC
   only and the satellite's Hub hands it the calls (`/host/atlas`, `Hestia-Hub/hestia-hub.md` «Machines»).
8. «Do a research for me» = the same tool: several searches, five pages each, then `document_create`.

Limit, told to the owner: a search engine is still asked, as when they search by hand. Considered and left out: SearXNG
(another program, same engines, blocked by them at times). Linux: `run_host.sh` by hand, as before.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: answers about today's world, with sources.
2. Owner module (R1): Atlas.
3. Configuration: none.
4. Push or poll: only on request; routines (news radar) use the same tool.
5. Who confirms: nobody, it only reads.
6. WebUI and Telegram: chat, and Web › Search on Telegram, already there.
7. Stop, correct, undo: `host.py --stop`; `-Uninstall` removes the start entry.
8. Docs that change: Atlas, SETUP, ARCHITECTURE, AI-GUIDE, swagger.
9. Texts: English, Italian catalogs.

## 5. Acceptance criteria
- An ordinary question gives results and read pages on the owner's PC, without a window coming in front; no antivirus exception needed.
- No engine reachable → the assistant says so. Atlas comes back after a restart of Windows.
