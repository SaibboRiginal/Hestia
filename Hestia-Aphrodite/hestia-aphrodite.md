# Hestia-Aphrodite 🌸

**Role:** How the clients look («Look») — themes of holidays, seasons and special days, light effects, the characters that live there
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · `hestia_common.module_kit`
**Port:** 19023 · Dossier: `docs/work/2026-10-24-whole-cindy-brainstorm/` (W5, brainstorm A2)

---

## Responsibility

- **Profiles**: built-in (standard, birthday, special day, new year, christmas, valentines, easter,
  halloween, the four seasons) plus the owner's own dated ones (`when: {from: MM-GG, to: MM-GG}`). A profile is an
  accent palette over the client's light/dark theme, an effect (`snow, leaves, petals, sun, hearts, confetti,
  pumpkins, stars, fireworks`; New Year has the fireworks, a birthday the confetti) and an optional background picture.
- **Which one is on** is decided here: today's special moment of the owner (pushed by the calendar,
  `special_moment_endpoint` = `/api/appearance/moment`; other people's dates do not decorate) > dated profiles >
  holidays (Easter computed) > season.
- **Per client** (`choice`, e.g. `webui`): `auto` off = the standard look (the owner's only switch), and who
  lives there (`assistant`, `pet`). Clients only call `GET /api/appearance/now?client=`.
- **Characters** (`app/core/characters.py`, dossier `docs/work/2026-12-22-mascot-game`): two roles, `assistant` (the
  assistant made visible) and `pet`. One format: a PNG **sprite sheet** (one row per animation, one column per frame,
  looking right) plus `frame {w, h}`, `scale` (screen px per sheet px; below 1 = a drawing, shown smooth; the site then brings every body of a role to one height), `feet` (row of the feet) and `animations
  {name: {row, frames, fps, loop}}`; only `idle` is needed, clients fall back to the nearest one they find. Built-in ones
  (assistant: `builtin:woman`, `builtin:spirit_he`; pets: `builtin:moss|snow|drop|sprout|ember|fluff|mochi|soot`) are files in
  `app/assets/characters`, made from a few drawings by `python tools/mascot_art/build.py`; they cannot be changed or deleted. Those
  marked `guide` in `characters.json` are not offered: the studio starts the poses of new characters from them. Own ones keep
  their sheet in Archive blobs (PNG, max 4 MB, frame max 640 px). A client that never chose gets the built-in ones (the
  figure follows the assistant's gender), `none` = nobody, a deleted one falls back to the built-in one. How they move is
  the client's job: here there is only how they look.
- **Own characters** (`app/core/studio.py`, `app/core/drawing.py`):
  - From a sentence (page «Look», `look_create` in chat): the description becomes English tags (`api/llm/generate`, use case
    `aphrodite.describe`; without an answer the owner's words are used), then Apollo draws one picture per pose: `idle` first,
    when it is there the others (pet: run, sit, sleep, jump, play; assistant: talk, think, happy, judge, sleep). A text alone gets
    neither the pose nor the empty background, so each picture **starts from another one** on a quiet grey background (light for a
    dark character), strength 0.75: the ready-made character in that pose, in the colours of the description (an animal its first
    colour, then the one of its `idle`; a person hair, skin, top and trousers, `PARTS`; it gets legs, because the ready-made one
    floats and a model would draw somebody in a sack). The other poses of a **person** start from its own `idle` (`FROM_FIRST`,
    strength about 0.7): only face and arms change, body and clothes stay. Same seed for all, asked again = another seed.
  - It asks for a **cartoon** (`FACE`, `STYLE`) and refuses the realistic: a half real face on a small body is unsettling. The words
    «mascot» and «sticker» stay out: some models draw a second character. A model made for cartoons or anime gives the best ones.
  - From the owner's drawings: PNG, WebP, JPEG or GIF with a plain or transparent background; one is enough; several, or an
    animated GIF, are the frames of that pose.
  - `drawing.py` (Pillow only, no model): cuts the character out (its own transparency, or the flat background found on the
    edges, also shaded; the shadow on the ground goes too; a photo is refused with the reason), brings all the poses to the same
    bulk and near colours, and makes the sheet with **every** animation: the motion is made here (breath, steps, hops, tilts)
    from the nearest pose there is. Styles: `pixel` (28 colours, hard edges, dark outline) and `drawn` (the drawing, smaller).
  - The row (`character`): `name, role, look, words, style, seed, poses {pose: [files]}, mirror [poses], making {pose},
    failed {pose: why}, sheet, frame…, pictures` (all its files). It is usable after the first drawing and gets better at every
    one that arrives; the owner is told once, at the end. No sheet yet = it cannot be chosen.
- **Pictures** are asked to the image module (`POST /route/apollo/api/images/jobs` with a callback to
  `/api/appearance/images/done`): a profile background, the poses of a character (`ref` = `character:<id>:<pose>`).
- **Little direction** (`app/core/director.py`): the characters live on their own; when the owner is back or the assistant
  wrote first the client sends a scene to `POST /direct` and the model (`api/llm/generate`, use case `aphrodite.director`,
  fast chain) answers with 1–3 orders (`hestia_common.stage`). Themis settings `aphrodite.director.daily` (12) and
  `aphrodite.director.gap_minutes` (20); the count of the day is a row of kind `director`, written before asking. Limit
  reached or no answer = no orders, nothing else changes.
- **Stickers** (`GET /sticker?who=&act=&client=`): who lives on the site in one pose, as WebP 512 px with a white line around, for
  a client without a page (Telegram). A drawn character uses its own pose picture, a pixel one a frame of the sheet.
- Archive `appearance-store` (`profile`, `character`, `choice`, `moment`, `director`); export/import section `look`.

## API (`/api/appearance`)

`GET /now?client=` · `GET/POST /profiles` · `PUT /profiles/{key}` · `GET/POST /characters` · `PUT/DELETE /characters/{id}` ·
`PUT/DELETE /characters/{id}/poses/{pose}` (own drawings) · `POST /characters/{id}/draw` (draw again) ·
`GET /sticker` · `GET/PUT /choice/{client}` · `GET /upcoming?days=` · `POST /direct` (a scene → orders) · `POST /moment` (calendar push) · `POST /images/done` (image push). For the WebUI page:
`GET /image/{id}` (a background, a sheet or a pose, `builtin:<key>` too; only pictures this module uses).

## Tools (Telegram area «Images and look»)

`look_now`, `look_choice`, `look_next`, `look_characters`, `look_create`, `look_draw`, `look_delete` (asks with a button first),
`look_generate`.

## WebUI plugin

Page **Aspetto** (place `system`, under Settings › System; `aphrodite-look`: the look now and why, automatic themes on or off for the site, the characters with moving previews (`ui/src/characters.ts`) and the choice of who lives on the site, «New» and the editor of the own ones: every pose with its drawing, to draw again, replace, turn or delete, profile editor with colours, effect, dates, picture prompt, upcoming themes). The WebUI shell draws palette, effect and characters from `GET /now`. Built from `ui/` in the image (`hestia_common.module_kit` `kit.webui`).

## Tests

`Hestia-Aphrodite/tests/test_aphrodite.py`, `tests/test_studio.py` (cut-out, sheets, poses one after the other) and `tests/test_webui_plugin.py` (FakeArchive with a fake image module).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
Names and reasons of the built-in themes and characters are translated where they are shown.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). The days ahead have limits (1 to 400). sheets with impossible sizes, characters deleted while they are drawn, a first drawing that fails and rows without poses are all handled; profile dates can be removed; colours are always `#RRGGBB`. «Draw it again» is offered on a pose only once the still one is there: the others are drawn from it.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

The area says what it is for (themes on and off, effects, characters), so the chat finds it. In the chat `look_delete` is asked on Oracle's card, a typed «yes» works.

**On the owner's devices** (2026-12-24): a phone or tablet may keep its answers (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`).

### Holidays on the home (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
`GET /now` also says `decor` (`garland` lights · balloons · flags · hearts · eggs · pumpkins, `topping` snow · petals · leaves: names, the client draws them; the topping falls too when the day has no effect of its own, as after the fireworks of the new year) and
`greeting` («Merry Christmas»; empty = the client greets by the hour). A look made by the owner takes them from its effect.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): an unknown error of the page says its cause (the sentence of `host.api`).
