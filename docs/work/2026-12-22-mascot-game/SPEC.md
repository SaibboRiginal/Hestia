# SPEC — Two characters that live on the site (the assistant and a pet)

| | |
|---|---|
| **Version** | 1.7 |
| **Source** | user via external chat (2026-11-19 vision, 2026-12-22 answers and explicit go) |
| **Status** | Implemented (9 PRs); run with the real ComfyUI and the whole stack by the owner pending |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code)
- One mascot (`Hestia-WebUI/frontend/src/app/layout/mascot.component.ts`): SVG shapes (`builtin:ember|cat|owl`) or
  three pictures, docked to the left or right side. Sleep hours are fixed in the code (23–7).
- The site side exists (dossier `2026-11-27-webui-rethink` piece 4): `MascotService.react(kind, text?, action?)`, page
  events, click = mini chat, hold = Talk.
- Aphrodite owns the looks (`pet`, `choice` per client) and asks Apollo for three poses.

## 2. Goal
Two characters, as the owner described them: **the assistant made visible**, who watches and judges, and a
**hyperactive pet** that uses the blocks of the page like a 2D platform game. A game engine moves them; the model only
gives an order now and then («go there», «do this»).

Owner's decisions (2026-12-22): the pet never shakes or moves the blocks; the assistant can stay anywhere on the page;
the phone is the same as the PC; real drawn characters (pixel art or made with ComfyUI), never flat shapes; the pet
plays with the mouse but never moves all the time, respects the edges of the blocks, does not choose at random, uses little CPU
and is easy to hide; characters can be customised, changed and added.

## 3. Scope and design

### 3.1 Characters (Aphrodite)
- A character = `{id, name, role: assistant|pet, sheet, frame: {w, h}, scale, animations: {name: {row, frames, fps,
  loop}}}`. One format for all: a PNG sprite sheet, one row per animation. Built-in ones are committed
  PNG files (two spirits, four cats) drawn by `tools/mascot_art` (Pillow only there, never in the module).
- Missing animations fall back (`run → walk → idle`), so a pack with few poses works; the engine adds the motion.
- `GET /now` returns `assistant` and `pet`. The choice per client has both, each can be `none`.
- The old shapes and the three-picture pets go away. The call overlay shows no face: the assistant is already there.

### 3.2 Engine (WebUI, `layout/characters/`, no model)
- **World**: top edges of the visible blocks are one-way platforms, plus the floor. Read again on scroll, resize,
  page change and DOM change (throttled). `data-perch="off"` excludes a block; the message box is always excluded.
- **Physics**: fixed step; gravity, walk, ballistic jump, fall, pick up and throw. A character standing on a block
  follows it when the page scrolls.
- **Path**: graph of platforms (walk, jump, drop) + A*.
- **Pet brain**: needs (energy, boredom, curiosity, affection) score the behaviours: wander, sit, chase the cursor,
  look at what is new, play near the assistant, groom, sleep. Every choice has a reason.
- **Pace**: calm (default), lively, wild, per browser: how long it rests between trips. No trips while the owner writes.
- **Pointer**: looks at it, gives a paw, purrs when stroked, chases it only when teased.
- **Menu of the pet** (right click, hold on the phone): pace, change the character, hide with undo.
- **Edges and controls**: the whole body stays on the block; it does not stop in front of something to press.
- **CPU**: few steps a second when nobody moves, none with the tab hidden.
- **Assistant**: floats, so she can stay anywhere; keeps the place where the owner puts her. Shows thinking, talking,
  listening, sleeping (from presence, no fixed hours), looks at the pet or the cursor, judges what the pet does,
  plays the reactions of `MascotService`.
- Size of the characters: chosen per browser.
- Never in the way: only the sprite takes the pointer, nothing on the page is pressed or moved. Loop only while the
  tab is visible; «reduce motion» = still poses.

### 3.3 Orders from the model
- Vocabulary: who (`pet`, `assistant`), what (`go, sit, sleep, play, chase, wave, point, look, judge, cheer, come`),
  where (`nav:<page>`, `block:<text>`, `chat`, `cursor`, `notifications`, `assistant`, `pet`).
- **In chat**: a marker in the answer, stripped by Oracle like the reaction one and sent as a `signal` frame
  `mascot.stage`. The prompt line is added only when the client says that characters are on screen.
- **Director**: when the owner comes back or the assistant writes first, the site sends a short scene to Aphrodite,
  which asks Oracle for 1–3 orders. Daily limit and minimum gap are Themis settings. No random timing.

### 3.4 Packs, editor, ComfyUI
- Page «Look»: gallery by role, live preview of every animation, create a character from own images or from ComfyUI.
- Pictures become frames in Aphrodite (Pillow), not in the browser, so a character can be made from the chat and Telegram too:
  flat background and ground shadow removed, poses brought to one size and near colours, every animation made from the nearest
  pose, pixel style (few colours, outline) or drawn style.
- From a sentence: one picture per pose, each starting from the ready-made character in that pose (grey, flat background): tried
  with a real model, a text alone gets neither the pose nor the background right.
- A drawn character is a cartoon, never a half real doll (the owner found the first one unsettling), and keeps its hair, colours
  and clothes in every pose: a person's poses start from its own first drawing, an animal's from the ready-made pose in its colour.
- Apollo: jobs can start from a picture; ready-made workflows with the model chosen from the installed ones, so uploading one
  is optional; jobs wait while ComfyUI is off.
- Not in this version: the assistant composing ComfyUI workflows by itself.

### 3.5 Telegram
- Poses of the assistant and the pet chosen for the site as stickers. The model orders them with the same hidden marker of the
  site (one per answer, only when the moment deserves it or the owner asks); at least 30 minutes between two, as a setting.

One PR per phase: 1 = 3.1 + 3.2 · 2 = 3.3 · 3 = 3.4 · 4 = 3.5.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: the assistant is present on the site, shows what it does and where things are.
2. Owner module (R1): Aphrodite (looks, director), WebUI (engine), Oracle (only the brain), Apollo (pictures),
   Telegram (its own rendering).
3. Configuration: per-client choice of the characters (allowed display choice); director limits in Themis.
4. Push or poll: page events and signals; no poll.
5. Who confirms: the characters only move; nothing on the page is pressed.
6. WebUI: no emoji; Telegram: stickers.
7. Stop, correct, undo: drag them anywhere, choose «none».
8. Docs: `hestia-aphrodite.md`, `hestia-webui.md`, `hestia-oracle.md`, `hestia-apollo.md`, `hestia-telegram.md`,
   DESIGN-SYSTEM §9, swagger, ARCHITECTURE, AI-GUIDE.
9. Texts: English source + Italian catalog.

## 5. Acceptance criteria
- The pet reaches a block chosen on the page by walking, jumping and dropping, and never stops on the message box.
- Scrolling moves it with its block; when the block leaves the window it falls and lands on another one.
- Both can be dragged anywhere, on PC and phone; the assistant's place is remembered on that browser.
- Clicks on the page keep working; the loop stops with the tab hidden; «reduce motion» = still.
- Calm pace: at rest for most of the time; a pointer that only passes is never chased; the loop costs little CPU at rest.
- Hidden with two clicks from the pet itself, and back with one.
- An order from the chat moves the right character to the right block; a wrong order is ignored.

## 12. New ready-made characters (v1.6)
The owner found the pixel art ones ugly and chose from numbered pictures:
- **Assistant** = a grown woman of true proportions, always slim: white hair with a red streak and a side ponytail, red eyes, white
  shirt, black suit. One full drawing and seven more faces put on the same head; breath, tilt of the head and hair are
  motion made by `tools/mascot_art/woman.py`. The arms keep one posture: the gestures are
  told by face, head and body. An assistant that is a «he» keeps the spirit with short hair.
- **Pet** = invented creatures, not a normal animal: Moss (default), Snow, Drop, Sprout, Ember, Fluff, Mochi, Soot. One drawing each;
  `tools/mascot_art/creature.py` bends it like jelly and redraws only eyes and mouth, so it is the same creature in every pose.
- The cats and the spirit with long hair are no longer offered; who had chosen one gets the new default. One cat and the spirits stay
  as `guide`: the studio starts the poses of the owner's own characters from them.
- The drawings (`tools/mascot_art/drawings/`) come from a free image model run once; Hestia needs no model to show them.
- **Window resized**: the ground and the blocks are updated at every step, whoever is on a block stays on it, nobody can be below the
  ground; the page is read again only when the size stops changing, a few milliseconds a frame.

## 13. One size for all, more to do together (v1.7)
- **Same size, same area to click**: on the page every assistant is 116 px tall and every pet 60 px, like the first ones, whoever drew
  them. The site measures the still body in the sheet, not the frame (`PAGE` in `sprite.ts`); the area that takes the pointer and the
  body of the physics are the same for every character of a role. The size chosen by the owner still multiplies all.
- **Pet and pointer**: a click is a caress, more of them a hop and a game, six in five seconds and it sulks, turns its back and goes
  elsewhere (stroking it makes peace). Clicked while asleep it is startled. After a click it runs along with the pointer for at most 6 s. It
  hops to a pointer that stops over its head. A click on an empty place of the page calls it, with a pause between two calls. Shaken in the
  hand it is dizzy when it lands. Never while the owner writes; no new game starts by itself.
- **Assistant and pointer**: a wave to who comes near after two minutes, a smile when stroked (the third time it judges), an eye-roll when
  the pointer is shaken in front of it or it is clicked four times in a row. The click still opens the chat.
- **The two together** (`together.ts`): the pet that goes to the assistant gets a caress, a trick on request or gives a fright, in turn. Left in
  the assistant's arms it stays there 3 s; the assistant put next to it strokes it. Nothing of this when the assistant is busy.
- Small signs over the head (heart, note, !, ?, stars, puff) say what they feel. New animations: surprised (both), dizzy and sulk (pet); a
  character without them uses the nearest one.
