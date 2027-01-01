# SPEC — Limits and a busy graphics card, for each connected service

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat (2026-12-31; drawing approved 17:19 UTC) |
| **Status** | Built, tried on a test copy |

## 1. Today (verified in code)
- A service out of quota is known only after its «no» (`llm_chains.mark_exhausted`); Claude can be used up by Hestia
  while the owner needs it elsewhere.
- A program for local models says «ready» while a game or a video program holds the graphics card: Strata kept the line
  open 184 s and answered nothing (seen on the owner's PC).
- The page Models has settings per service, none about limits.

## 2. Goal
In the settings of **each connected service** (never per model, no service or program named in the code): how far it may be
used, and, for a program on a home computer, what to do when another program uses the graphics card.

## 3. Scope and design
- **Rules** (`oracle.service_rules`, Themis; `core/services/service_rules.py`): `{service: {limits: {window: n}, busy}}`.
- **What can be known**, said as it is on the page: Claude subscription = percent of the 5-hour session and of the week, told
  by the program at every answer (`rate_limit_event`), what is used elsewhere included. Free part (Gemini, Groq,
  OpenRouter) = requests a day per model of the lists: Groq tells them in its headers, the others are counted here from
  the rows of Archive. Pay as you go = dollars of the month from `oracle.pricing` (a model without a price is named, it
  is not in the count); DeepSeek tells the credit left.
- **One door**: `llm_chains.usable` says which models of a list can answer now; every list goes through it.
- **Graphics card**: Atlas on that computer (`GET /api/graphics?port=`) tells total and free memory and the programs that
  hold it, by the name a person knows. The engine is the family of the process that listens on the port of the service;
  with the programs it talks to there and what runs from a folder with its name (on the owner's PC the engine is not a child of the window); the desktop is not counted;
  busy = one other program holds 15% of the card or more. Unknown (no Atlas, no NVIDIA card) = not busy: the time limit
  on the first piece of the answer still protects. Vectors of the memory are never stopped by it.
- **busy**: `next` (default) · `wait` (the list ends there) · `force`.
- **Work on its own**: only the models of its list; when the card is what stops them it waits (up to 10 minutes, or the
  deadline of its caller), never a weaker model, never by force.
- **Chat with nobody left** only because of the owner's rules: a question written by Hestia without a model, with the names of
  that moment: «use it anyway» (10 minutes, his messages only; a slow start is not a fault then) or «answer as soon as
  it is free» (the message goes in the usual queue). A provider's own «no» cannot be forced.
- **A free service that has finished its day is normal**: grey «Resting», the hour it is back, no notice.

- **Listening and voice** (v1.1, Echo, `echo.service_limits`, `core/limits.py`): the same idea on each cloud service of
  the Voice page. Groq tells the requests of the day in its headers; ElevenLabs tells the characters of its billing month
  (its key needs «User: read», else they are counted here); the others = minutes listened and characters read this month,
  counted from the usage rows. An engine of the house has no limit. At the limit the next one of the list answers, the
  external engine included. Same element on both pages: `<hxk-limits>` of the SDK.

## 4. New feature checklist
1. Real job: the owner keeps his subscription for himself and plays or edits videos while Hestia works.
2. Owner module: Oracle (models), Echo (listening and voice); Atlas only tells facts of its computer; Archive only sums.
3. Configuration: one Themis object, edited from the page.
4. Read when a model is needed (card: at most every 15 s), no loop.
5. The owner sets the rules and forces; the assistant never does.
6. WebUI: page Models; Telegram and site: the question with buttons.
7. Undo: empty limit; «go to the next service».
8. Docs: hestia-oracle, hestia-atlas, hestia-archive, ARCHITECTURE, swagger.
9. Texts through `tr` + Italian catalog.

## 5. Acceptance criteria
- Claude at the owner's percent is skipped, and back after the reset it tells.
- A program that takes the card moves the chat to the next service, and background work waits when there is none.
- The question carries the real names, and both answers send the same message again.
- Gemini at its limit shows grey, without any alarm.
