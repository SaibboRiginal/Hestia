# SPEC — «Today», the page the assistant writes

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (2026-12-22: evaluation of the interface, then ok to the drawn draft as «the hero piece of the site», as a new page that does not replace the Home he already has) |
| **Status** | In progress |

## 1. Today (verified in code)
- The site opens on Home: quick actions and one widget per module. The owner puts the day together himself.
- Every module already serves a daily piece (`hestia_common.recap`), Chronos has the calendar and the weekly plan,
  Hermes has the notices waiting for an answer. Nothing reads them together but the evening recap.
- Google/Outlook events are used by the plan but shown on no page.

## 2. Goal
Opening Hestia answers three questions without a tap: how is my day, what needs me, what did you do for me.

## 3. Scope and design
1. **Page `/today`**, the first page of the site (logo, rail «Today», app start). **Home stays as it is** at `/home`,
   listed right under Today in the panel and linked in the page's header (also on the phone).
2. **Her sentence**: at most two short sentences written by the model from the day's facts (`athena.today`, chain fast,
   `voice: true`). Written again only when the next thing, what is done or the part of the day changes; until it
   arrives, or with the model unavailable, a fixed sentence from the same facts. The facts never wait for the model.
3. **Your day**: one line of time with the owner's calendar, his reminders and the weekly plan, a mark for «now», what is
   done or past dimmed. Below, what has no time (weather, deadlines, supplements) and what is already done.
4. **Needs you**: the notices waiting for an answer, answered in place with their own buttons; a question, a
   secret or a form opens the notice. In the evening the offers of the modules («How are you?») are below.
5. **I took care of it**: what the assistant did alone today. New list `handled` in the recap piece; the evening recap
   reads it too.
6. **Box**: writes to the assistant without leaving the page (mini chat), or starts Talk.
7. **The assistant's figure** sits next to her sentence (`data-assistant-seat`) while the page is open and goes back where
   the owner put her on the others. Dragged away, she stays away for that visit. Hidden characters → no empty seat.
8. **Telegram**: the «Today» button shows the same day (tool `day_view`).

Who does what: Chronos answers for the timed day (`GET /api/agenda/day`), modules for their piece, Athena puts them
together and has the sentence written (`GET /api/athena/today`, `POST /api/athena/today/headline`), Hermes keeps the
notices.

Not on the page: lines «not done» of a day that is not over, and the assistant's own technical jobs.

## 4. New feature checklist
1. Real job for the owner: see the day and clear what waits, in one place.
2. Owner module: Athena (as for the recap); times by Chronos; notices by Hermes.
3. Configuration: none new.
4. Push or poll: read when the page opens or comes back in view, and when a notice arrives.
5. Who confirms: nothing is changed by the page except the owner's own answers.
6. WebUI and Telegram: both.
7. Stop, correct, undo: Home is one tap away.
8. Docs: hestia-athena, hestia-chronos, hestia-webui, hestia-telegram, hestia-hermes, swagger, AI-GUIDE, DESIGN-SYSTEM.
9. Texts: English + Italian catalog.

## 5. Acceptance criteria
- `/` opens Today; Home is unchanged and reachable in one tap on computer and phone.
- A Google event, a reminder and a planned workout are on the same line of time, in order.
- An answered notice leaves the list and the count.
- Model off → the page is complete, with the fixed sentence.
- No horizontal overflow at 390, 820, 1366 px.
