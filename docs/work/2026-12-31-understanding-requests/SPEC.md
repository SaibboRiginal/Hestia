# SPEC — The assistant understands what is asked (tunnel, lists, no JSON) and the app follows the address

| | |
|---|---|
| **Version** | 1.3 |
| **Source** | user via external chat (2026-12-31, go given in the same message) |
| **Status** | Implemented, the owner's real run pending |

## 1. Today (read in the real conversations and logs of the owner's Hestia 1.2.0, then verified in code)
- **The link of the tunnel.** The right area was chosen and `away_status` was among the ~55 tools offered, six times out of
  six; never called. Its description had none of the words people use (link, tunnel, Cloudflare, phone, app), while
  `machines_code` begins with «A link code». `when_to_use` and the manual of Hephaestus do not name the way from outside
  either. Then six empty `settings_search` became «no tunnel is configured»: an empty search read as a proof.
- **The list of all the houses.** `scout_search` was called three times with the filter of the first question. Its answer
  said `count: 1`, not that a filter was on nor how many houses there are in all; the rules say «many records → show the best».
- **Facts lost on the way.** After the tools the model writes its answer, then the loop asks for the same answer a second
  time and keeps the second: twice the requests, and in the real case a right sentence became a wrong one.
- **JSON.** The «Done» box under an answer (`changes` frame) carries the first 160 characters of the tool's raw result; on
  Telegram and on the site. The «Detailed» trace of the site prints it whole, with the tools' internal names.
- **The app.** It knows `hestia.local` (many phones cannot resolve it) and the last address of the tunnel, which changes at
  every start of the machine; it was told a new one only after «Connect me». A failed first connection does not say
  what to do from outside.

## 2. Goal
What the owner asks in plain words reaches the right tool, whatever the area; a list is the whole list; nothing technical
is shown; the app finds Hestia again by itself after a restart.

## 3. Scope and design
1. **Every tool result says its limits** (agent loop, all modules and tools): the filters of a reading call are written
   next to a list («only what matches …»), an empty one says it proves nothing about what exists.
2. **Three tool rules** (added, nothing of the prompt shortened): the latest message decides (an old filter does not
   survive «the list», «all»); «not found» is never «does not exist»; an objection means the last answer was wrong.
   Rule 7 keeps «show the best» except when they ask for the list.
3. **One answer per turn**: the text written after the tools is the answer; the second request stays only when it is empty.
4. **Descriptions in people's words**: `away_*`, `machines_*`, `when_to_use` and manual of Hephaestus, `scout_search`,
   `coach_add_busy`, `system_status`. `away_status` also gives `app_link`.
5. **scout_search** says `total` and what was applied, writes the wished features it matched, returns up to 50 houses.
6. **Never raw JSON**: the «Done» detail is what the owner named (title, name, text) or nothing. The site's trace shows
   the tools' titles.
7. **The app**: `GET /connect` on the site's own address leads to the app with the addresses inside (short enough to be
   written in a chat). The app also learns Hestia's number address at home, for phones without `.local`. When the address
   of the tunnel changes, Hestia tells the app by itself (push); without notifications the app learns it at home, or with its
   «Connect me» button, that opens the bot (no message on Telegram at every restart).
   A failed first connection says what to do; an https address typed by hand is taken as the way from outside.
8. **The best free model stays for the owner**: `athena.strategy` and `athena.reflection` move from the list «Hard questions» to
   «What I do on my own». No list changes; a use can still get a list of its own in the page Models.

Not here: houses' data and pages, Strata, the thinking level (their own threads).

## 4. New feature checklist
1. Real job: open Hestia on the phone, get a right answer at the first question. 2. Oracle (loop), Hephaestus, Scout, WebUI.
3. No new setting. 4. Push at the change of address, looked at with the registration to the Hub (no new timer).
5. The assistant turns the tunnel on only when asked. 6. Telegram and site read the same frames. 7. The tunnel is turned
off as before. 8. Module docs, swagger, AI-GUIDE. 9. `tr` + Italian catalog.

## 5. Acceptance criteria
- «dammi il link del tunnel», «collega il telefono», «indirizzo da fuori» → `away_status`, address and app link in the answer.
- A question with a filter, then «dammi la lista» → a call without the filter, all the houses.
- No `{` of a tool's result in any frame a client draws.
- After a restart of the tunnel an app with notifications gets the new address without a tap.
