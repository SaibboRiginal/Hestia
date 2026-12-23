# SPEC — Full review (chat engine, site chat, Telegram, installer, modules)

| | |
|---|---|
| **Version** | 1.3 |
| **Source** | user via external chat («do a complete review of everything again, looking for bugs») |
| **Status** | Done |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Scope

Every module, the WebUI (server and pages), Telegram, the installers, the Claude plugins. Most attention to what the
earlier reviews (`2026-11-27-core-modules-review`, the Scout review, `2026-12-22-daily-use-acceptance`) never read
deeply: Oracle's engine and agent loop, the chat of the site; then everything merged on 22 and 23 December. Only plain
bugs are fixed; the choices the owner already made (Hermes internal retry timer, automatic memory decay, finished
one-offs kept) are not raised again.

Method: reading flow by flow, static checks on all the Python and TypeScript, the real runs of
`tools/cloud_test.py flows` (every page button, widget and Telegram action on the bench).

## 2. Bugs fixed

| # | Module | Fault (verified in code) | Fix |
|---|---|---|---|
| 1 | Oracle + Archive | History compaction **deleted the conversation** and wrote back a summary and the last 6 messages: the reopened chat had lost everything before, and a model that answered nothing (or was off) could leave it empty. | Archive marks the old messages `compacted` and adds the summary in one transaction (`POST /api/chat/history/{id}/compact`); the model reads the summary, the owner reads the whole chat (`full=true`). No summary = nothing changes. |
| 2 | Oracle | «Compact» of the chat used an endpoint that does not exist: it never worked. | Same path as the automatic one. |
| 3 | Oracle | The summary fell out of the context after 6 more messages. | It stays on top whatever the window. |
| 4 | Oracle | The twin-write guard compared only tool and title: «Gym» on Monday and on Friday was **saved once**. | A write is a twin only when no other value differs. |
| 5 | Oracle | Gemini may ask for several tools together: only the first one ran. | All of them. |
| 6 | Oracle | The external brain (Claude Code, Codex) did not see the turns answered by others (documents, goal rounds, her own messages) nor the notes of the message being answered; when it failed, what it had already done was lost to the fallback. | Its session reads the history again; notes and log are passed on. |
| 7 | Oracle | The brain chosen for one message wrote only part of the answer: other steps used the default one, with the default one's window. | The chosen agent and its window everywhere in that turn. |
| 8 | Oracle | A conversation goal was read before the last exchange, and not read again after a failure. | The last exchange is included; a failure is tried again. |
| 9 | Oracle | A corrected fact («not», another number) was taken for one already known and **not saved**; the memory being replaced made its own correction «already known»; the extractor read the conversation backwards. | Numbers and negations make a new fact; the replaced row is left out; right order. |
| 10 | Oracle | The log tool always returned nothing; March was called «Tue»; prices «250.000» read as 250. | Fixed, one number reader (`typed_number`). |
| 11 | Oracle | A mood capture with the model off was counted as «nothing said». | Tried again. |
| 12 | Oracle | Gateway `/api/llm/chat`: pictures to a local model failed always; llama-server had no address; local calls jumped the queue of the local model. | Pictures translated for Ollama, llama-server served, calls in line with priority and deadline (504 when the caller gave up). |
| 13 | Oracle | OpenAI-compatible cloud services got fields only local servers know: every call refused (400). | Sent to home servers only. |
| 14 | Oracle | A picture given to a chain step on Claude Code never reached it; a streamed Anthropic answer failed when «no thinking» is refused. | Described first by the model that sees; same retry as the plain call. |
| 15 | WebUI | «New conversation» **deleted the previous one** (also from Settings and on Telegram). | It stays in the history; only «Delete» deletes. |
| 16 | WebUI | A conversation opened from the history was not the current one for the server: «Regenerate» repeated the last text of another chat, gauge, «Compact» and reactions were about the other one, a reload showed the other one. | `POST /api/webui/sessions/open`; «Regenerate» says which text of which chat. |
| 17 | WebUI | Stop and send again: the end of the old stream closed the new answer; a dropped connection looked like a failed message; after 5 tries the page never connected again; what was queued meanwhile was lost. | Streams end only themselves, messages do not wait for the answer's end, reconnection never gives up, the queue is kept. |
| 18 | WebUI | File upload: an answer already running mixed with it, opening another chat wrote the answer there, texts queued never left, files with an unknown type refused. | One owner per answer, queue sent at the end, type read from the name. |
| 19 | WebUI | With Oracle down the site stayed closed up to two minutes at every start. | It opens at once; messages are queued as designed. |
| 20 | WebUI | Actions that ask the model (a gift, a week of meals) stopped at 30 s; import files over 30 MB refused; the reasoning display forgotten at every restart; choices made while a list loads were lost; «Cancel» instead of «Undo» on a changed setting. | 130 s for actions, 512 MB, kept in the browser, choices kept, right word. |
| 21 | Telegram | A double tap on «Confirm» ran the action **twice** (two expenses). | The first tap takes the action; the others find nothing to do. |
| 22 | Telegram | The result of a slow action closed the one opened meanwhile; «Back» bounced on a question with nothing to choose; a search word stayed for the next question. | Each result closes only its own action; those questions are skipped backwards; word cleared. |
| 23 | Telegram | The final answer was lost when the «Thinking…» message was gone or Telegram asked to slow down. | Waits what Telegram asks, else arrives as a new message. |
| 24 | Telegram | One `<br>` made Telegram refuse the whole message: no bold, lines joined. A `*` bullet with italics, and code with `*`, came out broken. | New line; bullets first; code left as written. |
| 25 | Telegram | A question asked while reading a file never arrived; two threads could lose the list of conversations; some words not translated. | Sent; files written whole under a lock; translated. |
| 26 | Chronos | A finished one-off moved to a future day never ran. | It is to be done again. |
| 27 | Atlas | The tool that reads a web page failed always (endpoint defaults passed as objects). | Real values. |
| 28 | Argus | Times without zone: the site read them as local («an hour ago» after a check). | Aware UTC. |
| 29 | Demeter | Dish numbers written as text by a model were dropped: no menu idea. | Read. |
| 30 | Hera | Deleting a person left the gift reminder in the calendar. | Removed too. |
| 31 | Hercules | The weight typed for a set moved to another one when warm-ups were added or the exercise replaced. | It follows its set. |
| 32 | Installer | Windows satellite with Ollama already installed never opened it to the central home; a relative folder broke Docker; uninstall with `--purge` stopped at the files written by the containers (Linux) or at the folder it was run from (Windows). | Fixed in both installers. |
| 33 | Claude plugins | An empty memory or development list said «Loading…» forever; the guard for secrets did not look at notebook cells and multiple edits. | «Nothing to show.»; every kind of edit is read. |
| 34 | Everywhere | Leftover Italian words and decimal comma fixed in the code, wrong for another language. | `tr`; one number writer (`hestia_common.display.localized`, `toLocaleString(locale())`). |
| 35 | Site backend | Eight texts written by the .NET backend had no Italian (the message left in the queue, a failed connection…): the i18n gate did not read `.cs` files. | Translated; the gate reads them. |
| 36 | Oracle | A turn that broke midway showed the technical error in the chat. | «I can't answer right now: try again later.» in the owner's language; the error stays in the log. |
| 37 | Oracle | The small notices of an answer («Remembered», «Mood noted», «Document saved»…) reached the site and Telegram in English. | Translated where they are made (`stream_emitter.emit_notice`). |
| 38 | Chronos | On the phone the bar of the assistant's agenda lay under the menu button and the settings gear: «Filters» and «Refresh» could not be touched (with the panel closed, «New» neither). | The page leaves the room the shell asks for (`--head-inset`, `--head-inset-end`). |
| 39 | Site | The round «write or talk» button covered the last control of a page («Delete» of a garment) and the send button of the «write here» box, on «Today» and on every page with that box. | The frame leaves the room (`--foot-inset`, `--say-inset`, DESIGN-SYSTEM). |

Regression tests: `Hestia-Oracle/tests/test_full_review_2026_12_23.py`,
`Hestia-Telegram/tests/test_full_review_2026_12_23.py`, and one or more in the suites of Archive, Chronos, Atlas,
Argus, Demeter and Hera. The site has no suite for its server: its chat is tried on the bench (§4).

## 3. Checked, no fault found

Oracle bus, limits, chains, usage, setup, migrations and prompt composer; Hermes, Themis, Iris, Hecate, Kairos,
Hephaestus, Calliope, Hygieia, Plutus, Psyche, Wardrobe; dashboards, command palette, setup page.

## 4. Acceptance criteria

- Each fault has a test, or a run on the bench for the site.
- On the bench: a new conversation keeps the one before; an old conversation reopened is the current one after a
  reload; «Regenerate» repeats its own text; Stop and a new message give one answer; the site opens with Oracle off.
- Precheck 0 failed, CI green.
