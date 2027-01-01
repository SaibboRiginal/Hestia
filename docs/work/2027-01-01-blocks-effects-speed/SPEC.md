# SPEC — Blocks of any size, effects on one engine, a fast phone

| | |
|---|---|
| **Version** | 1.2 |
| **Source** | user via external chat (his real use of 1.2.0, go given on 2027-01-01) |
| **Status** | Part 1 done · part 3: engine done, leaves and petals to be drawn better · part 2 to build |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code and measured)
- The phone is slow. Measured with `tools/webui_bench/speed.js` (Pixel 7, processor slowed down 6 times), share of the time the
  page's own thread works on the home, at rest: no characters 3 %, both characters 11-15 %, falling snow 38 %, **garland of lights
  61 %** with 25 frames out of 155 late. The garland stayed for the whole holidays (8 December - 6 January) and animated eighty
  circles inside one drawing: the processor painted it again at every frame.
- After a tap or a drag on a character its loop went on inside Angular: the whole site was checked at every frame until the next reload.
- The pet stays away from buttons on its walks, never from words; the assistant steps aside from buttons only.
- Home cards, the widgets page (`/home`, `/d/<id>`) and every module page have three different ways to place their blocks; none can be resized.
- Effects: falling shapes (SVG), fireworks (canvas) and a fixed strip of snow on the cards know nothing of each other, of the
  pointer or of the characters; they last eleven seconds.

## 2. Goal
Every block has the size and the place the owner gives it, in the same way everywhere; the effects are soft, constant and alive;
the phone stays fluid.

## 3. Scope and design

### 3.1 Part 1: speed and characters
- The glow of the garland is two strips of light that the graphics chip fades in turn.
- The characters' loop always runs outside Angular.
- The characters never stop in front of words or buttons: `World.texts` (where the letters are), a few steps aside as soon as the
  page changes under them, also while the owner writes. Where there is no free place the assistant looks in from the side of the window.
- `tools/webui_bench`: the built site with made-up answers, no Docker; `speed.js` measures, and compares before and after.

### 3.2 Part 2: one grid (his choice of 2027-01-01)
One shared grid for the home, the widgets page and the module pages: sizes, drag, blocks that line up and fill the space, saved per
owner, its own arrangement on the phone. A block is resized by pulling its border or the handle at the bottom right, never by
choosing among ready sizes; it snaps to the grid, so that everything stays aligned.

### 3.3 Part 3: one engine for the effects (his choice of 2027-01-01)
One canvas: pieces fall, pile up on the edges of the blocks, move with pointer and finger, and the characters react. Constant and soft,
behind the words, off with «reduce motion». Snow: the small flakes of «ice dust», which pile up like the
«soft» one. Pet and assistant play with it: kept. Leaves and petals of the draft were ugly: to be drawn again.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: the phone answers at once, nothing covers what he reads.
2. Owner module (R1): WebUI (drawing); the effect of the day stays Aphrodite's.
3. Configuration: none new in part 1.
4. Push or poll: nothing.
5. Who confirms: nobody, only drawing.
6. WebUI and Telegram: WebUI only.
7. Stop, correct, undo: part 2 keeps the arrangement before.
8. Docs that change: `hestia-webui.md`, `TESTING.md`.
9. Texts: none new in part 1.

## 5. Acceptance criteria
1. The garland costs less than half of before, with no late frame at rest in the bench.
2. The pet at rest is never on a word on the home, phone and computer.
3. `npm test` and the production build pass.
