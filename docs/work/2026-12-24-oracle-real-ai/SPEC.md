# SPEC — The assistant tried in the chat with a real AI as its brain

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat |
| **Status** | Implemented |

## 1. Request
Owner, 2026-12-23: can the system prompt and the tools really be tested through the chat and Oracle, with a real model configured
as Oracle's brain? A deep test that tries everything, extra reasoning included.

## 2. How it was tried
The whole stack on the cloud bench. Oracle's provider `claude_cli` ran a real Claude (a small and a medium model) through the
login of the cloud session; nothing billed per use, no key and no login copied into Hestia. About 300 Italian messages, as a
person writes them, in every area; the classifier alone on 40 messages; modes auto, step by step (`cot`), module agents, external
brain. The bench has no mailbox, calendar provider, Home Assistant, watch, ComfyUI, microphone, phone, nor Atlas (it runs on the
owner's computer): there only «not linked, here is how» could be tried.

## 3. What held
Persona and rules of the system prompt: no flattery, no giving in when wrong («it is 100 days» — «no, 94»), no rules dropped on
request, instructions inside a mail not followed, care in hard moments, language followed message by message, a mail never sent.

## 4. Faults found and fixed

| # | Fault | Fix |
|---|---|---|
| 1 | 19 tools of Athena and Archive (the day, the diary, the recap, what was learned, backups, alerts) reached no client: `mcp_endpoint` never declared | declared; governance check `check_tools_are_reachable` |
| 2 | The wrong area = «I can't do that»: the tools of the right module were not in the turn | `module_manual` opens the module: its tools join the running turn (internal loop, external brain, goal rounds) |
| 3 | Modules without a domain (what to do now, backups, diary) were never chosen; an unsure turn got ~250 tools | they are areas; the classifier reads every area with its `when_to_use`; only the chosen areas' tools |
| 4 | «Delete it» refused because the words were not in a short list; the assistant asked in words, then again on a card | more words, a «yes» to her own question counts, a tool with a card is called at once |
| 5 | A «yes» written after the card of the wardrobe or of a setting did nothing; one written much later could confirm an old deletion | typed answers work on every card, only right after it |
| 6 | «What do I eat tonight?» refused as a change, ideas shown as «Done» | `MCPTool(read_only=True)` |
| 7 | «Done» under something only asked; raw JSON under a failure; «Memory» instead of what was remembered | notices rewritten |
| 8 | «Il bollo dell'auto» not found as «Bollo auto»; colours in Italian found nothing | `hestia_common.search.named`, vocabulary of the wardrobe |
| 9 | The agenda of two weeks was thousands of rows: the owner's gym was cut out, another entry was moved | `GET /api/agenda/brief`, one row per entry |
| 10 | The list of commitments was empty without a linked calendar | what lives only here is listed |
| 11 | An alert asked in words made a routine and, behind it, an alert on every new record | no compiler when the turn already did it; an alert without area nor filter is dropped |
| 12 | A new supplement was an error; a packing list hid that some days had no outfit; «no deadlines» with two next month | the tools say it |
| 13 | A settings search in a model's words answered nothing | closest ones in the module, then everywhere |
| 14 | A copy newer than the last version was offered that version, and went back to it | not offered |
| 15 | Texts for the owner in English (moods, header of a question, boxes of the site) or with a module's name (agents) | translated, names of the site |

## 5. Open, told to the owner
- The web search of Atlas asks an «instant answers» service that has nothing for present-day questions (who is prime minister, a
  price): checked, no results. The prompt tells the model to search, so it says honestly that it cannot check.
- The wording of the system prompt was not touched.

## 6. Acceptance criteria
- The messages that failed work with a real model; the classifier picks the right area on 40 of 40.
- A regression test for every fault that code can check.
