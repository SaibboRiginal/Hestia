# SPEC — A chat that can be used

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (2026-12-31) |
| **Status** | Part 1 (faults) built; part 2 (new looks) waits for the owner's choice on pictures |

## 1. Today (verified in code and on the running page)
- The menu of the mode opens about 300 px to the right of its button: `hx-popover` is `position: fixed` inside the
  writing box, whose blur (`backdrop-filter`) makes the box, not the window, the reference of what is fixed in it.
- A 76 px band stays empty under the writing box: `main.with-mascot` takes it from every page so that the pet has where
  to walk.
- While recording nothing shows that the voice arrives and the text comes only at the end; «Talk» is a line over the box;
  the level of reasoning cannot be chosen; «Attach» opens only the files; the steps of an answer cannot be opened.

## 2. Goal
Write, speak, attach and see what was done as easily as in the chats the owner finds usable (Claude, Strata).

## 3. Scope and design
**Part 1, faults**
- `ui/beside.ts` is the one rule for the place of every menu and panel: under the button or above it, lined up with it,
  always whole inside the window. `hx-popover` and `hx-menu` are drawn in the browser's top layer, so no block around them
  can move or cut them.
- No band taken from the page: the room for the pet is `--foot-inset`, inside what scrolls. In the Chat on a phone the two
  characters are not drawn: the conversation takes the whole width and they covered buttons and words.

**Part 2, new looks (pictures first, the owner picks)**: one shared writing bar for every page (recording with the wave
and the text while speaking, text put in order with the context, attach menu, level of reasoning with only the levels the
model has), voice mode on the whole page, steps of an answer that can be opened. Free services only.

## 4. New feature checklist
Filled in with part 2, after the choice.

## 5. Acceptance criteria
- At 1280, 900, 390 and 360 px every menu of the chat touches its button and is whole inside the window.
- The writing box ends 10 px from the bottom of the window (or of the phone's bar), and the last line of a page can still
  be scrolled above the pet.
