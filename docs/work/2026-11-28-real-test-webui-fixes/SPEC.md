# Real test 2026-11-28: chat queued, models page, search, layout

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (Marko's real test after the WebUI rethink, screenshots) |
| **Status** | Done |

## Goal
Fix what Marko found broken on his PC after pieces 1–4 of `2026-11-27-webui-rethink`.

## Found and fixed
1. **Every chat message answered «I can't answer right now: message queued»**. Brain mode «External» (Claude Code) with
   no usable step in the general chain: Oracle's `/api/chat` refused with 503 («no model available») although the agent
   works; the WebUI queued every message. Now external mode with the agent logged in never refuses, and `/health` reads
   `ok`. The queued notice lost its emoji (WebUI) and is no longer English on the first message after a restart (the
   WebUI waits up to 3 s for the catalog).
2. **Usage tab «unreachable»**: Archive imported the usage store router but never mounted it, so usage rows were dropped
   and the tab got 404 → 502. Mounted, plus a test that every imported router is mounted.
3. **Plugin errors shown as codes** («unreachable», «forbidden», «HTTP 500»): `host.api` now gives a sentence for people;
   server failures never show their technical text. Checks moved to `status`.
4. **Models settings as raw JSON**: providers, chains and uses show only «Change the models», which opens the Models tab
   (`/p/oracle/brain?tab=models`). Help texts of the brain settings in plain words (no env names, no module names).
5. **«Ctrl+K works, but where do I press it?»**: a «Search everything» box at the top of the side panel.
6. **Mascot over the controls**: the mascot sits in a strip the shell keeps free at the bottom (desktop and phone); the mini
   chat opens above it on the phone.
7. **Development page header overflowed** and the gear covered «New development»: one header (title, one primary action,
   «Ask»), the views and tools in a toolbar below.
8. **Three proposals for the same trouble at the same minute** (System health → Development): one proposal per service and
   kind per cooldown.

## Not in this change (next: page by page review, Marko 2026-11-28 12:19)
Every page reviewed one at a time on desktop, tablet and phone with the same style; Settings shows two navigation columns
(side panel + its own list); technical lines on the Development status card; «unknown state» badge in Settings.
