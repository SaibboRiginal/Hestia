# SPEC — A chat that can be used

| | |
|---|---|
| **Version** | 2.0 |
| **Source** | user via external chat (2026-12-31) |
| **Status** | Built; the owner's real run is pending |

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

**Part 2, new looks (chosen by the owner on pictures, 2027-01-01)**
- One writing bar for every page, model and level in one button. The model picked goes first in the order for that conversation only.
- Dictation inside the bar: text while speaking, wave, X, ✓, Send; then a model puts it in order with the conversation beside it, and one
  tap gives his words back.
- What she did: steps that open in the conversation AND a small button that opens them at the side with context and options. Three
  levels: simple, with the steps, everything.
- What she found or made: a button with preview under the answer.
- Attach: photos, files, camera (phone), drag and paste; previews that can be taken off before sending.
- «Talk» on the whole page: soft light in gradients that follows the voice. The assistant's figure stands in it only when her
  character is on the site, sharper than in the first picture and less enlarged; otherwise the light alone.

Free services only, nothing external installed. Partial texts come from the local engine; cloud ones have few requests a day.

## 4. New feature checklist
1. Real job for the owner: write, speak, attach and see what was done without fighting the page.
2. Owner module (R1): WebUI draws; Oracle knows models, levels, steps and puts dictation in order; Echo writes while he speaks.
3. Configuration: `oracle.chat.model`, `oracle.chat.thinking` (scope session), `webui.look.thinking`. No switches, no env.
4. Push or poll: steps and partial texts arrive in the streams already there.
5. Who confirms: nothing new is done alone; he sends the message.
6. WebUI and Telegram: WebUI only (Telegram draws its `display` cards already).
7. Stop, correct, undo: X, «Give me my words back», chips to take off, «Stop».
8. Docs that change: Oracle, Echo, MCP, Shared, Scout, WebUI, design system, swagger.
9. Texts: `tr` with Italian in the catalog.

## 5. Acceptance criteria
- At 1280, 900, 390 and 360 px every menu of the chat touches its button and is whole inside the window.
- The writing box ends 10 px from the bottom of the window (or of the phone's bar), and the last line of a page can still
  be scrolled above the pet.
- A dictated sentence shows words before it ends, and can be sent, kept or cancelled.
- The button offers only levels the model has; the pick changes who answers in that conversation and in no other.
- Each step opens with what was asked and what came back; the three levels look different; the side panel is a sheet on a phone.
- A house found in chat is a button under the answer that opens its page.
- «Talk» fills the window on computer and phone; reduced, the pages stay usable and the voice goes on.
