# SPEC — The day in one tap: living home, path of the day, quick gestures

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat (2026-12-24 18:18, go given 18:44) |
| **Status** | Done, merged with PR #225 |

## 1. Today (verified in code)
- First page = «Today» (`/today`, Athena `GET /api/athena/today`); `/home` = dashboards of widgets.
- Theme, style, size and pace of the characters, reasoning display live only in the browser (`localStorage`).
- Falling effect of a holiday on the first pages for 11 s; the page itself does not change.
- Wardrobe suggests, Hygieia ticks a whole routine, Hercules marks a workout done: three pages, none made for one tap.
- Meals: text only, no remembered dish or restaurant. Training: no quick interview at the end.
- The past shows what was not done: week status `missed`/`skipped`, signal `missed_streak`, `missed` in summary and recaps.

## 2. Goal
Open Hestia on phone, tablet or computer and do the day in one tap: get dressed, face, training, food; see the day as a
path when asked. Fast, clear, in the style the site already has, with the assistant and the pet on it.

## 3. Scope and design
### 3.1 The owner's look follows him
Every look preference is a user setting in Themis under ONE prefix, **`webui.look.*`** (`theme`, `style`, `characters`,
`thinking`, `home`), saved on the client layer. The browser keeps a copy only to draw at once and when Hestia cannot be
reached; a choice made meanwhile is sent at the next read. First run: the choices already in the browser are moved up.
Local on purpose: widths of panels, because they belong to one screen.
### 3.2 Home (`/today`)
- Two views in one page, both drawn: **Home** and **Day**. Two buttons on top; on touch also a sideways swipe. The address
  is `/today` and `/today?view=day`.
- Home: the assistant with a balloon that says what counts now, «What do I do today?» and the first gesture still open;
  living cards of the favourites; icons of everything else; what waits for an answer; the box to write to her.
- **Living card** = contract of a page in the manifest: `page(..., tile={"source", "rank"})`. The module answers
  `hestia_common.tiles.tile(...)`: one line, and one figure (`ring`, `fill`, `dots`, `photo`). The site draws it, the core
  knows no module. Last answer kept in the browser so the page is there at once, unless the module says `keep: false`
  (money, never on a device).
- Tap opens the page; holding it (right click) opens the quick actions of that module, «Favourite» and «Reorder». Done today = green tick.
- `/home` (widgets) stays as it is, reachable from the side bar.
### 3.3 The path of the day
- Contract `hestia_common.day_steps`: a module declares `day_endpoint` and answers its steps of a day (`id, title, detail,
  icon, page, slot|at, rank, state, do, undo, skip`). Athena puts them on one line with the calendar (Chronos) and the pieces
  she already reads. Order inside a part of the day by `rank`: face (10) before clothes (20).
- Prepared every morning by an agenda job (`athena.today.prepare`), silently, kept in Athena; made again when the page is
  opened or something changes.
- A step not done and past its time disappears; a skipped one too. Done steps stay, with the pet's jump. Dashed = only a suggestion.
### 3.4 Holidays change the page
Every profile of the look says its `decor` (lights, snow caps, pumpkins, eggs, balloons, hearts, leaves, petals, sun) and a
`greeting` she uses. The home draws them; standard = nothing.
### 3.5 The four gestures
- **Get dressed** (`/p/wardrobe/today`): three ideas for the weather of today, «I'm wearing this»; chips to the other two ways.
- **Face** (`/p/hygieia/today`, already there): one press for the whole routine; the other routines below, any of them can be done.
- **Training** (`/p/hercules/done`): which one (his plans, run, walk, stretching…), last weights shown, «All the same» or only what
  changed, then easy / right / hard; the record is told. In the chat and on Telegram the same thing is a short interview (tool
  `training_done`). Fixed buttons, so it needs no model.
- **Food** (`/p/demeter/eat`): the dishes he eats are buttons, by place (home, a restaurant); a new dish is written or said once and
  remembered with rough calories. Never grams.
### 3.6 Only what is true about the past
A plan is a suggestion for the future. No `missed`/`skipped` line on days gone by in Training, Self care, the weekly plan, the
recaps and the signals; what counts is what he did, and the next suggestion starts from there.
### 3.7 Contract with the app on phone and tablet
Writes of the gestures take `id` made on the device (sent twice = saved once) and `at` (when it was really done). Reads carry
`updated_at`. Shortcuts: `/p/wardrobe/today`, `/p/hygieia/today`, `/p/hercules/done`, `/p/demeter/eat`.

## 4. New feature checklist
1. Real job: the morning and the evening of every day in a few taps. 2. Owners: WebUI (home, look), Athena (path), each module its
card, steps and gesture. 3. Themis: `webui.look.*`; no switch. 4. Pushed by an agenda job in the morning, read again on opening.
5. The owner does the gestures; the assistant may fill them after his words. 6. Icons with a tone; Telegram: `day_view`,
`training_done`, `food_usual`. 7. Every gesture has an undo. 8. Module docs, swagger, ARCHITECTURE, AI-GUIDE, DESIGN-SYSTEM,
MARKO-RULES. 9. `tr` + catalog.

## 5. Acceptance criteria
- A theme chosen on one browser is there on another one.
- The home shows the last known cards at once and with the server off; changing view does not load anything.
- At 390 px, 820 px and 1440 px nothing overlaps; light, dark and Christmas.
- Face comes before clothes on the path; «not today» on the workout removes it; yesterday never says «not done».
- Workout, meal, outfit and routine each saved in at most three taps, and sent twice they are saved once.
