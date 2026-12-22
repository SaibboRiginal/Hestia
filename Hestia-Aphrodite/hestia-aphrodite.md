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
  pumpkins, stars`) and an optional background picture.
- **Which one is on** is decided here: today's special moment of the owner (pushed by the calendar,
  `special_moment_endpoint` = `/api/appearance/moment`; other people's dates do not decorate) > dated profiles >
  holidays (Easter computed) > season.
- **Per client** (`choice`, e.g. `webui`): `auto` off = the standard look (the owner's only switch), and who
  lives there (`assistant`, `pet`). Clients only call `GET /api/appearance/now?client=`.
- **Characters** (`app/core/characters.py`, dossier `docs/work/2026-12-22-mascot-game`): two roles, `assistant` (the
  assistant made visible) and `pet`. One format: a PNG **sprite sheet** (one row per animation, one column per frame,
  looking right) plus `frame {w, h}`, `scale` (screen px per sheet px), `feet` (row of the feet) and `animations
  {name: {row, frames, fps, loop}}`; only `idle` is needed, clients fall back to the nearest one they find. Built-in ones
  (`builtin:spirit_she`, `builtin:spirit_he`, `builtin:cat_tabby|grey|black|white`) are pixel art files in
  `app/assets/characters`, drawn by `python -m tools.mascot_art.build`; they cannot be changed or deleted. Own ones keep
  their sheet in Archive blobs (PNG, max 4 MB, frame max 256 px). A client that never chose gets the built-in ones (the
  figure follows the assistant's gender), `none` = nobody, a deleted one falls back to the built-in one. How they move is
  the client's job: here there is only how they look.
- **Pictures** are asked to the image module (`POST /route/apollo/api/images/jobs` with a callback to
  `/api/appearance/images/done`): a profile background.
- **Little direction** (`app/core/director.py`): the characters live on their own; when the owner is back or the assistant
  wrote first the client sends a scene to `POST /direct` and the model (`api/llm/generate`, use case `aphrodite.director`,
  fast chain) answers with 1–3 orders (`hestia_common.stage`). Themis settings `aphrodite.director.daily` (12) and
  `aphrodite.director.gap_minutes` (20); the count of the day is a row of kind `director`, written before asking. Limit
  reached or no answer = no orders, nothing else changes.
- Archive `appearance-store` (`profile`, `character`, `choice`, `moment`, `director`); export/import section `look`.

## API (`/api/appearance`)

`GET /now?client=` · `GET/POST /profiles` · `PUT /profiles/{key}` · `GET/POST /characters` · `PUT/DELETE /characters/{id}` ·
`GET/PUT /choice/{client}` · `GET /upcoming?days=` · `POST /direct` (a scene → orders) · `POST /moment` (calendar push) · `POST /images/done` (image push). For the WebUI page:
`GET /image/{id}` (a background or a sheet, `builtin:<key>` too; only pictures this module uses).

## Tools (Telegram area «Images and look»)

`look_now`, `look_choice`, `look_next`, `look_characters`, `look_generate`.

## WebUI plugin

Page **Aspetto** (place `system`, under Settings › System; `aphrodite-look`: the look now and why, automatic themes on or off for the site, the characters with moving previews (`ui/src/characters.ts`) and the choice of who lives on the site, profile editor with colours, effect, dates, picture prompt, upcoming themes). The WebUI shell draws palette, effect and characters from `GET /now`. Built from `ui/` in the image (`hestia_common.module_kit` `kit.webui`).

## Tests

`Hestia-Aphrodite/tests/test_aphrodite.py` and `tests/test_webui_plugin.py` (FakeArchive with a fake image module).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
Names and reasons of the built-in themes and characters are translated where they are shown.
