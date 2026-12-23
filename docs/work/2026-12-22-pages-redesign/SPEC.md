# SPEC — The pages of the spaces, redrawn one by one

| | |
|---|---|
| **Version** | 1.9 |
| **Source** | user via external chat (2026-12-22: chose the drawn draft of every page one at a time, then «you can start doing everything») |
| **Status** | In progress |

## 1. Today (verified in code)
- Every space opens on a list with filters; its other pages are a strip of tabs on top, while the side bar lists the spaces again.
- Nobody speaks on a module page: the sentence of the assistant and her figure exist only on «Today».
- The wardrobe has items, outfits by slot, seasons, occasions, photos and suggestions, but no way to start from one item.

## 2. Goal
Each space says at a glance what matters now, does the next thing with one button, and takes a request in words.

## 3. Scope and design
Rules for every page, from the owner's choices on the drafts:
1. **One menu, the side bar.** Inside a space it lists the pages of that space, with «All spaces» on top. No strip of tabs.
2. **Head**: the assistant's figure, a short sentence about the content (fixed text from the facts, no model), one action.
3. **Box** at the bottom: a request in words, sent to the assistant with the page as context; the answer opens next to it.
4. Two views the owner likes are two modes or two entries of the same space, never two spaces.
5. Real photos only: a product, a garment or a person without a photo shows a neutral place, never a drawing.

Pages, in the order they are built:
| Page | What was chosen |
|---|---|
| Wardrobe | Start from an item → every outfit that uses it, as whole-outfit pictures; season and occasion are filters the owner may leave alone, the occasion only sorts; an outfit opens on its big picture with its items |
| Documents | Like a file explorer: folders, path, list or icons, preview, context menu, upload |
| Calendar | Days, week and month; opens on the last one used, month the first time |
| Assistant | A diary with the buttons inside |
| Notices and planned things | Sentences with coloured words (Agenda) |
| Settings | Chapters, and asking for a change in words |
| House hunt | Grid and map as two modes; the page of one house |
| Expenses | Diary on the left, readable envelopes on the right |
| Email | Classic mail layout, groups inside the list, «I took care of these» |
| Training | Opens on the week, «Start» leads to the exercises |
| Food | Opens on today; the week at the table is its second page |
| Self care | Opens on today; products with how much is left |
| People | One person at a time: dates, tastes, gifts, things to remember, only from what the owner tells |
| Mood | Opens on today with one tap; «How I'm doing» is its second page |

Not in scope: earned trust (changes the rule «she proposes, he confirms», needs his explicit yes), Images (waits for ComfyUI),
the home display.

### 3.1 Wardrobe
- An outfit gains `look` = elegance, comfort, impact (1–5, optional) next to the weather range it already had.
- `GET /outfits?piece=<id>`; the tool `wardrobe_outfits` takes `piece` too, so the same question works in chat and on Telegram.
- The outfit's page lists the saved outfits closest to it («change one thing»).
- A product photo on a plain background is trimmed and squared for the small sizes; the original is untouched.

### 3.2 Documents
- Folders inside folders, documents of the assistant and files of the owner together, a trash that nothing leaves by itself.
- The tree is in the side bar (`host.side`, new in the SDK: a page never draws a second menu).
- The site shows the pages of PDF, Word, Excel, pictures and texts; other files are downloaded. New library: PDFium (`pypdfium2`), in the module's image.
- The assistant reads, changes (same place, same id), moves and renames; «Send it to me on Telegram» goes through Hermes.

### 3.3 Calendar
- One page for everything with a date, in layers the owner shows or hides (side bar, with a small month): commitments (Google, Outlook, or kept
  here when none is linked), reminders, week plan, deadlines, people and public holidays, and, off at first, what the assistant does by herself.
- Days, Week, Month are modes; the last one used opens. Drag to move (with «Undo»), a click on an hour or «+» to add, the box for the rest.
- A module puts a date in the owner's calendar by declaring `params.calendar = {layer, label, detail, page}` on its agenda event.
- Events deleted in Google or Outlook leave the page at the next sync; the sync looks 120 days ahead instead of 30.
- A reminder is told once, at its time; without a time, at nine in the morning. Telegram's «New reminder» writes the same thing.
- Floating panels (dialogs, menus) are never see-through: new token `--surface-float`.

### 3.4 Assistant
- Three pages: Diary, What I know about you, What I noticed. Under them, reached from there: Recap, What I learned. «Thoughts» and
  «Signals» are for who wants to look inside: they move to Settings → System. Shared files stays.
- Diary: on the left she (bigger, `data-zoom` on her seat), how she is, three numbers; on the right the day on one line of time. Her
  questions are on top with their buttons; each thing says «Why?» when the reason is known. Nothing new is stored: it is read from
  notices, recap pieces (`handled` with `at`, `why`, `page`), learning log, observations and first messages.
- What I know about you: by area, correct and forget in place; she asks to confirm what she learned in the last two weeks, one at a time.
- «How much I do by myself» is not here: it changes a rule and waits for the owner.

### 3.5 Notices and planned things
- One page in Agenda for all the assistant tells or does by herself, one sentence per line. A coloured word is a value: touched, it
  opens the smallest editor that fits (days, hour, number, one of a few, words). A switch stops the line. Replaces «Routine».
- Groups: «By the clock», «When something happens», «Paused». Under a line: next time, last time of the owner's own ones, its page.
- Nothing new is stored. A module gives a rule its sentence with `tells(text, on=, page=)`: `{days}`, `{time}`, `{until}` are the rule's,
  `{a.setting.key}` is a setting. The switch is the setting `on` when there is one, else the pause of the rule.
- The box takes a wish in words. The model answers with a new line or with the change of one already there; the owner sees the sentence
  («I understood this» / «I would change this one») and says yes. Without the model the ready ideas still work.
- One time only = a reminder of the calendar, not a line here.
- New setting `scout.notifications.enabled`, so that «When a house… comes out» can be switched like the others.
- Telegram: `planned_list`, `planned_change`.

### 3.6 Settings
- The side bar of Settings holds the chapters, there is no second menu: «For you» (You, Notices, Voice and answers, Look, Your spaces) and
  «System» (How it is going, Models and usage, Connections, Updates and copies, Development). The nineteen system pages sit under the
  five system chapters, listed only under the open one. `features/settings/chapters.ts` says what goes where; a new module falls by
  itself in «Your spaces» or in «Development».
- First page: one card per chapter with the three or four rows people change, one line of help, and the way to the rest. A chapter shows
  everything as cards in two columns. Search and «Only changed» list the matches of every chapter. Old addresses keep working.
- The box: the owner says what he would like different. Themis `POST /api/settings/understand` picks at most three settings and the new
  values (checked like a hand-made change); the page shows old and new and saves on «All right». Choices that live in the browser
  (theme, style…) travel with the words. A matter of hours goes to the notices of the agenda (§3.5), same card.
- The model proposes, the owner says yes: rule unchanged. Without the model the page says so and everything stays reachable by hand.
- Telegram: already there, `settings_propose` and `planned_change` do the same from the chat.

### 3.7 House hunt
- One page, two modes: **Grid** (big photo, price, heart, ✕, one line that says the most useful thing) and **Map** (a price on every house,
  the owner's places as dark labels, the list beside). The mode is remembered. Side bar: to evaluate, favourites, visits, left out,
  discarded, prices of the area, what you look for.
- **What you look for** = settings `scout.wish.*` (towns, highest price, rooms, surface, things it should have), so Settings, chat and page
  change the same thing. On the page it is a sentence with coloured words; a touch opens the one window that changes them.
- `domain/wish.py` compares, no model: each check is yes / no / «not written, ask». Town, price, rooms and surface decide whether a house is
  to evaluate or left out; the things only order. Nothing set = every house is to evaluate.
- The notice follows the wish: Scout marks the event `wanted` and keeps one alert (`scout-wish`) in the list of the alerts, written only when
  the owner changes what they look for (a notice turned off stays off). Hermes tells a house once even when two alerts match it.
- One house: how it compares, old price (kept from now on: `price_history`), the average of its town among the houses seen (three or more),
  straight-line distance from the owner's places, what to ask. «Ask for a visit» prepares the message for the contact form (nothing is
  sent from here); the day of the visit goes on the house and in the calendar with its hour.
- Not done, on purpose: minutes of travel and shops nearby (they need an outside service that would get the owner's addresses). The map's
  pictures come from OpenStreetMap to the browser; no house data goes there.
- Chat and Telegram: `scout_mark` (like, discard, visit) and `must` in `scout_search`.

### 3.8 Expenses
- **This month**: the sentence says how much can still be spent, after the confirmed recurring payments that still have to leave
  (`summary.free`, `per_day`, `coming`); without amounts it says what was spent and where the pace leads. Diary by day on the left, one
  envelope per category on the right (first on the phone): what remains, filled with its colour, amber when over. A touch on an envelope
  leaves only its expenses in the diary.
- «What was it?» on what could not be recognised: one touch on the category; «always so» teaches the merchant and answers the others of the
  same merchant still waiting.
- Side bar: this month, envelopes, subscriptions; to understand: month by month, search, bank statements, what goes where. Drawn by the
  module on every page of it.
- The hour is shown only for email and phone movements: the others know the day only.

### 3.9 Email
- **Today** is a mail program: the list on the left (by group or by date), the mail on the right, one at a time on the phone. First who
  waits for an answer, with what they want in a few words; then what arrived since yesterday, by group. The sentence on top counts both.
- **Who waits** is decided by a small model on headers and first words, many mails per call; Gmail's own labels and the modules' rules come
  first, so most mails never reach it. A robot's address never waits. No model: the mails stay in their group and are asked again later.
  Answered or put away in Gmail = it stops waiting here too (seen at the next look, every five minutes while the page is used).
- **What was handled**: a mail rule may name its group, what was done (`group`, `done`, `icon`, `color`, `page` in `mail_rule`); the card
  «I took care of these» leads to the page where the result is. An address is a stronger sign than a word in the subject.
- **The answer** is prepared when the mail is opened: what they want in one sentence, two answers that differ in substance; or the owner
  says in the box what to answer. It leaves only with «Send», inside its conversation.
- **Nothing leaves without the owner's tap**, not even from the page: every email and every answer is prepared in Iris' outbox and leaves
  from the card that shows it whole (rule R10, `docs/work/2026-12-23-nothing-leaves-without-ok/`). Pressed twice, sent once.
- The body of a mail is never copied: Iris keeps headers, first words and its own notes for 30 days, the rest is read when opened. The model
  that reads a stranger's mail has no tools.
- Side bar: today, all, sent; rules: what I check for you.
- Found on the way: a module asking something in its own domain (`service.action_required` with a domain other than `system`) reached nobody;
  Hermes now holds the permanent subscription for every module.

### 3.10 Training
- **The week**: seven days on top (done, today, meant, missed, skipped, rest; runs and walks in the same day), the chosen day below with its
  exercises and what can be done: start, little time, not in shape, move, already done, skip. Beside it how the loads go: the heaviest set of
  each session of the three exercises trained most in eight weeks.
- **Move**: press it and touch the day (or drag). A day that has its own workout changes place with it: before, that one was lost.
- **Start** opens the live page, one exercise at a time: the list on the left, the set to do now on the right with its numbers to touch and
  correct, «Done», «I did fewer», «Too heavy» (the sets left go down a step), «Change exercise»; the rest timer above. Next set, next exercise
  and the other one of a superset come by themselves. Warm-up, order, rest and sets are behind «Adjust». It works without network as before.
- **How is the day** (`hercules-adapt`): time, energy, what hurts; the workout as it would become changes at each touch.
- Side bar: this week, plans, exercises; how I'm doing: progress, workouts done, weight and measurements.
- Found on the way: the repetitions asked by the progression were dropped at save, so after more kilos the page asked for the top of the range.

### 3.11 Food
- **Today**: how much is left for the meal that comes, what was eaten (touch to correct), the dish that comes, calories and protein as levels
  that go down, the supplements to tick. Those «only on workout days» show only when the week plan has a workout.
- **An idea for the next meal**: one, prepared when the page is opened and nothing is planned for lunch or dinner; «That's fine» plans it,
  «Another one», «I'm eating out», «I decide». It respects the diet, its rules, what was eaten and planned lately. Never planned by itself.
- **The week at the table**: lunch and dinner of seven days; «Fill the empty ones» draws proposals dashed, they are planned after a yes, all
  or one by one; how many are at the table; eating out. A planned dish is eaten with one press and becomes a meal.
- **Shopping list**: made by the dishes still to be eaten plus what the owner adds. What was bought covers until the last day it was
  needed for: needed again later, it comes back. A dish the owner writes gets its calories and foods from the model a moment later.
- **How I'm eating**: thirty days, averages only over the days written in full; a day opens what was eaten.
- Everything from chat and Telegram: `food_week`, `food_plan`, `food_ideas`, `food_week_ideas`, `food_week_accept`, `food_shopping`,
  `food_shopping_add`, `food_bought`. New model use «ideas for meals» (`demeter.menu`).

### 3.12 Self care
- **Today**: morning and evening side by side, one tick per step and, under a step that is not for today, why. «All done» ticks the rest,
  «Not tonight» skips. A routine is done when every step needed is done. What is running out («I bought it again», «Try another one»),
  what expires, «How is your skin?» in one press (becomes the diary scores of the face).
- **My products**: tiles with the real photo and, on it, a bar with how much is left; under it how long it still lasts or, when that comes
  first, when it expires. In use, in stock, finished. Without a photo an empty frame that takes one: a product is never drawn.
- **How much is left**: full when opened, or the level the owner said and the day it was said. Speed from past packs, else from that level,
  else about how much one use takes for that kind of product (`PER_USE`) times the uses written, said as «about». Unknown is said as unknown.
- **A photo of the pack** fills name, brand and size of a new product; sent in chat with words like «new cream» it does the same.
- **What works on me**: diary scores before a product was opened and after two weeks of use, at least three notes on each side. Products
  opened in the same days are named: the diary cannot tell them apart.
- Vitamin C in the morning no longer keeps retinol off the evening: that pair clashes only at the same time of day.

### 3.13 People
- One person at a time: on a computer the people (family, friends, work, others) stay at the left and the chosen one at the right; on a phone
  each has a page. Under a name the near date, else the last thing told, else a taste.
- Only what the owner tells her: no messages, emails or calls are read, so nothing says «answer» or «call back». «Remind me to get in
  touch every N days» exists only for who asks it, inside «Edit».
- A person has tastes, things better avoided, things **to remember** (a new job, what to ask next time), dates, gifts. Every «remove» can be undone.
- **A gift**: idea → to get (a reminder in the calendar about a week before the date) → given (stays, with the year). When a date is near and no
  gift is set, the assistant thinks of one from tastes, things told and past gifts, and says from what; it stays a proposal until taken.
- Special dates: all of them by month. Gift ideas: to get, ideas, already given.
- Found and fixed: Chronos looked only at dates written in the calendar, so the ones of people were never listed, announced nor removed.

### 3.14 Mood
- **Today**: five faces with their colours; one touch writes the day, another one corrects it, words and causes are added as they are touched,
  «I write two lines» holds a note, energy and stress. «Now it goes differently» writes a second moment. The arrows open the days of the past.
- What was written from the chat is said («you told me «…»: I wrote it down») until the owner says «All right» or «Take it away».
- **How I'm doing**: five weeks from Monday to Sunday with a face per day, the seven days of the week, and one thing that comes together with
  heavy or good days, from the causes the owner marked: at least three times and clearly more often than on the other days. The draft spoke
  of hours slept: that figure belongs to another space, and is compared by the weekly reflection. «It is not so» and it is not said again.
- **My diary**: every entry by month with the owner's words, searchable, removable with «Undo».

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: decide what to wear, find a document, see the week… without reading a list.
2. Owner module (R1): each page stays in its module; the shell gives menu, seat and box.
3. Configuration: none new, except where a page says so (house hunt: `scout.wish.*`).
4. Push or poll: pages read when opened and when the host says something changed.
5. Who confirms: unchanged.
6. WebUI and Telegram: every new question is a tool parameter too.
7. Stop, correct, undo: as today for each module.
8. Docs: DESIGN-SYSTEM, SDK README, hestia-webui, the module's doc, swagger.
9. Texts: English + Italian catalog.

## 5. Acceptance criteria
- On every module page the side bar lists the pages of the space, on computer and phone, and no tab strip is drawn.
- From an item, two taps lead to a whole outfit; an occasion never hides an outfit.
- No horizontal overflow at 390, 820, 1366 px.
