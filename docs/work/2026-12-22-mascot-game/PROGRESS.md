# Progress

## Phase 1 — characters and engine
- [x] Aphrodite: character format, built-in pixel art (assistant, cat), PNG sheets, `/now` and choice with two roles
- [x] WebUI: sheet player, world, physics, path, pet brain, assistant, drag, bubble and mini chat next to her
- [x] Settings: two choices (assistant, pet)
- [x] Look page: choice with moving previews
- [x] Engine tests (`npm test`, CI job), docs, texts
- [x] PR green and merged (#161)

## Phase 2 — orders from the model
- [x] Oracle marker → `mascot.stage` signal; WebUI executes
- [x] Director (Aphrodite + Themis limits)
- [x] PR green and merged (#162)

## Phase 3 — packs, editor, ComfyUI
- [x] Apollo: start from a picture, ready-made workflows, model from the installed ones, jobs wait while ComfyUI is off
- [x] Aphrodite: cut-out, sheet from few drawings, poses drawn one after the other, own drawings, tools
- [x] Page «Look»: new character, editor of the poses with previews; the site updates at once
- [x] Docs, swagger, texts, tests
- [x] PR green and merged (#164)

## Phase 4 — Telegram stickers
- [x] Oracle: the same marker as a sticker (`stage.stickers`), one per answer
- [x] Aphrodite: `/sticker` (WebP 512, white line around)
- [x] Telegram: sends it after the text, never more often than the minimum gap (setting)
- [x] Docs, swagger, texts, tests
- [x] PR green and merged (#165)

## Phase 5 — calm, pointer, CPU (SPEC v1.4)
- [x] Three paces, calm by default; still while the owner writes; not in front of controls; whole body on the block
- [x] Pointer: look, paw, purr, chase only when teased
- [x] Menu of the pet: pace, change the character, hide with undo; row in the settings
- [x] Loop slower at rest, measured in the browser before and after
- [x] Docs, texts, engine tests
- [x] PR green and merged (#167)

## Phase 6 — nicer own characters (SPEC v1.5)
- [x] Words and refusals for a cartoon, tried with two real models (a general one and one for anime)
- [x] Colours and clothes of the first drawing in every pose
- [x] Help of «Image model», docs, texts, tests
- [x] PR green and merged (#171)

## Phase 7 — new ready-made characters (SPEC v1.6)
- [x] Versions shown to the owner, choice made (eight creatures, the first woman of true proportions)
- [x] Creatures: cut-out, eyes and mouth, 13 animations each
- [x] Woman: seven expressions
- [x] Woman: 16 animations with one posture of the arms (redrawn postures gave a third arm or another person: dropped)
- [x] Aphrodite: list, names, defaults, guides of the studio
- [x] Resize: never out of sight, reading of the page in small pieces, measured before and after
- [x] Docs, tests, check on the page (computer, phone, page «Look»)
- [x] PR green and merged (#180)

## Phase 8 — one size, more interactions (SPEC v1.7)
- [x] Size measured on the body: same height and same area to click as the first characters
- [x] Pet: clicks, game after a click, hop, call, dizzy; assistant: wave, strokes, patience; scenes of the two; signs
- [x] New animations for the ready-made ones and for the studio
- [x] Docs, texts, engine tests, check on the page (computer, phone, page «Look»)
- [ ] PR green and merged
