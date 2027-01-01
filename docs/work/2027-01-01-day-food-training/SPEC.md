# SPEC — My day, food, supplements, self care and training after the real use of 1.2.0

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat (his faults and wishes after using 1.2.0, go given on 2027-01-01) |
| **Status** | In progress |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code)
- A supplement has a name, a dose and ONE part of the day; each one is ticked alone, also on the path, in the week plan and on
  Telegram. Nothing about brand, size, what is left, expiry, price, link, photo, period, as needed.
- A self care product keeps one price (the last) and one link; no main/spare, no «returned».
- The diet has kcal, protein, rules and notes; what he cannot eat can only be a sentence among the rules.
- A set of a workout has weight, repetitions, effort; no side, tempo or hold; a replaced exercise does not say why; a run has
  minutes and kilometres only; his physical limits have no place.
- Meals: a dish is saved exactly as typed and a plain model answer gives the calories. Breakfast is on the path only after it was
  written three times in two weeks, and never in the week. After 18:00 everything is dinner.
- The path (`Hestia-Athena/app/core/path.py`) places a step without an hour at the START of its part plus its rank: the houses
  (any, rank 70) end at 18:10, after an event of 18:00. The card of the home takes the first three open steps: three things of
  08:00 at ten o'clock.
- The line of the path runs behind the cards and its bends are hidden: a straight dotted line is all that shows.
- «So far · spent 80 €» does not say that it is today.

## 2. Goal
Taking the supplements, eating, washing the face and training are written with one tap, in the order in which the day really goes,
and Hestia knows enough about them to be useful (what is running out, what he may eat, what he can lift today).

## 3. Scope and design

### 3.1 Supplements (`Hestia-Demeter/app/core/supplements.py`, new)
- Fields: `name, brand, dose, moments[], group, as_needed, days[], training_days_only, with_food, unit, size, per_dose, left,
  expires_at, price, currency, shop, url, links[], prices[], photo, status, periods[], start_after, notes`.
- `moments` (morning, midday, afternoon, evening, any) is a list: the same supplement may be taken more than once a day.
- **Group** = the supplements with the same `group` name and the same moment; without a name the moment itself is the group.
  One tap takes the whole group; the group opens and a single one is ticked or unticked. A group taken with one unticked stays
  *done* (row `intake_group`): the past shows only what was taken, never what was not (R12).
- The moment is advice: a group can be taken at any hour, the real hour is kept. `as_needed` ones are in no group and are never
  waited for.
- `left` goes down by `per_dose` at each intake and comes back when it is taken back (the amount is written on the intake).
- States: `active, paused, spare, finished, removed`. Every start and stop is kept in `periods`. `start_after` = another
  supplement: it starts by itself on the day that one is finished.
- The week plan gets one need per group; the path one step per group; Telegram one button per group.

His choice (v1.1): groups as in picture A, and inside a group each product ticks on its own, because he does not always take everything; one taken is enough, a moment with nothing in it is not shown. Self care has the same shape.

### 3.2 Prices and links (`hestia_common/prices.py`, new)
One small helper: `prices[] = {date, price, currency, shop}` grows when the price or the shop changes, and `links[] = {url, shop}` are
the other places. Used by the supplements and by self care.

### 3.3 Self care (Hygieia)
`role` main | spare, `links[]`, `prices[]`, state `returned` (it ends, but it was not finished: not counted among the used up).

### 3.4 Diet (Demeter)
`target_weight`, `intolerances[]`, `foods {yes, careful, no}`: in the page, in the tool and in every request for ideas.

### 3.5 Training (Hercules)
- Sets: `per_side`, `tempo`, `hold_s`, planned and done. A replaced exercise keeps `replaced_reason`.
- `limit` rows (what hurts or cannot be done: area, note, from, until): every adaptation and every suggestion respects them.
- Activities: `hr_avg`, `hr_max`; the pace is computed from minutes and kilometres.
- **No fixed plan.** «What do I train today»: read from the days before (muscles trained and when, effort, limits): which workout of his
  list fits today and why, or rest. The step of the path and the tool say it; nothing is scheduled by itself.

### 3.6 Meals
- What he writes stays as said (`said`), and becomes a standard entry: short proper name, icon, portion in words, kcal, protein. Never
  grams. When his calories are far from the normal ones (more than double or less than half) the card says so and offers the usual number.
- Breakfast is a meal like the others, in the day and in the week; the usual breakfast is one tap. A snack has its row when there
  is one. A meal written late in the evening with dinner already eaten is a snack.
- «No goal set» is a button that sets it there.
- Food knows the training of the day, the training knows nothing about food (each module its own job).

### 3.7 The order of the day (Athena) and the card of the home
A step without an hour stands at the start of its part, or now if that has passed, always BEFORE what has an hour after that. The card of the
home shows the next things of the same order, the next appointment always among them.

### 3.8 The look
The path like the approved drawing: curves that leave the side of a card and land on the next, full coloured icons, green for what is
done, the next one larger. Supplements and self care routine share one shape (pictures first, he chooses).

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: fewer taps for what he does every day; Hestia knows what runs out and what suits him.
2. Owner module (R1): supplements, diet, meals Demeter; products and routines Hygieia; training Hercules; order Athena.
3. Configuration (Themis tunables only, no switches, no env for tunables): none new.
4. Push or poll; automatic and manual: reads on request; the week plan is told with `coach.changed`/`done`.
5. Who confirms; what the assistant may do alone: it writes what he says he did; a different number of calories is only offered.
6. WebUI (icons, no emoji) and Telegram (tool + display): both, group buttons on Telegram.
7. Stop, correct, undo: take back a group or a single one, edit every field, states and periods are kept.
8. Docs that change: the four module docs, swagger, AI-GUIDE where it describes them.
9. Texts (model English, people texts via `tr` + English catalog, `docs/LANGUAGES.md`): yes.

## 5. Acceptance criteria
1. Three supplements of the morning: one tap «Taken», one unticked, the group stays done and shows two; on Telegram the same button.
2. What is left goes down and comes back with the undo; the same intake sent twice counts once.
3. A price changed twice shows both, for a product and for a supplement.
4. An intolerance and a «no» food reach every request for ideas.
5. At 10:14 the card of the home does not show three things of 08:00 and shows the event of 18:00; the houses stand before it.
6. Breakfast has its cell in the week and its step in the day from the first day.
7. «pasta pomodoro» becomes a proper name with an icon; 5000 kcal is pointed out.
8. «What do I train today» answers from the last days without any programme.
9. Pages looked at on phone, tablet and PC, light and dark.
