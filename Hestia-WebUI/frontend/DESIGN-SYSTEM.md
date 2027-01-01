# Hestia WebUI — Design system & module guide

Rules for humans and AI models adding UI to Hestia. Angular 19, standalone components, signals,
new control flow (`@if`, `@for`, `@switch`). Default look = theme **Aurora** (teal + blue, sans headings) with the **Glass** style; logo = `<hx-logo>` (hearth ring, theme colours, never the mascot).

## 1. Golden rules

1. **Never hardcode a color, font or radius.** Use theme tokens: `var(--surface)`, `var(--text-2)`, `var(--accent)`…
2. **Use the kit before writing CSS.** Buttons, inputs, modals, popovers, menus, toasts, badges, empty states
   already exist (`src/app/ui`). New generic widget → add it to the kit (+ this file), not inside a feature.
3. One feature = one folder `src/app/features/<name>/` + one line in `src/app/app.modules.ts`.
4. Data comes from the WebUI backend (`/api/webui/...`), which talks to services **only via Hub**.
5. Italian UI copy, short and concrete. Icons from `<hx-icon>`, **never emoji** (also not ★ ✓ ⚠): a stroke icon
   coloured by intent with `tone` (success · warning · danger · info · accent · muted). Telegram keeps emoji (no icons
   there); data meant for both carries `emoji` for Telegram and `icon` + `tone` for the WebUI. Checked by
   `tools/governance/check_icons.py`. Times always 24h (`fmt.time`).
6. Must work at 390 px (phone) and in light + dark themes. Check both.
7. `npx ng build` must pass with **no warnings** before committing.
8. No build-time network: web fonts are a `<link>` in `index.html` and `fonts.inline=false` in
   `angular.json` (the Docker build cannot reach Google Fonts). Never `@import url(https://…)` in SCSS.

## 2. Tokens (defined per theme in `src/app/core/theme/themes.ts`)

| Token | Use |
|---|---|
| `--bg` / `--bg-subtle` | page background / sidebars |
| `--surface`, `--surface-2`, `--surface-3` | cards & popovers / hover & inputs / pressed & selected |
| `--border`, `--border-strong` | dividers / control borders |
| `--text`, `--text-2`, `--text-3` | primary / secondary / muted text |
| `--accent`, `--accent-hover`, `--accent-contrast`, `--accent-soft` | main action, its hover, text on accent, tinted background |
| `--accent-2` | second accent of a graphic profile (birthday, holidays; set by `ThemeService.setPalette`, may be unset: use `var(--accent-2, var(--accent))`). The profile overrides the accents only, never surfaces or text |
| `--danger|success|warning|info` (+ `-soft`) | semantic states |
| `--focus-ring`, `--overlay`, `--shadow-1..3` | focus outline, modal backdrop, elevation |
| `--user-bubble`, `--user-bubble-text` | chat user message |
| `--cal-1..8` | categorical palette (calendar owners, charts) |
| `--font-sans`, `--font-mono` | the one typeface of the site (Inter) / code. `--font-serif` and `--font-chat` still exist and point to `--font-sans`: one typeface everywhere, no serif (2026-11-28) |
| `--radius-xs..xl`, `--radius-full` | corner radii |
| `--dur-fast`, `--dur`, `--ease` | motion |

| `--glass` | blur for floating panels (`none` without transparency): use class `hx-glass` or `backdrop-filter: var(--glass, none)` |
| `--backdrop` | page background (plain `--bg`, or a soft shading with transparency on); `body` paints it, pages stay transparent |
| `--scroll-thumb`, `--scroll-track` | scrollbar colours (`scrollbar-color` on `<html>`, inherited by plugin shadow roots) |
| `--tap` | 44px on touch screens (`pointer: coarse`), unset elsewhere: `min-height: var(--tap, 0px)` |
| `--head-inset` | phone only: room for the shell's menu button on a plugin page's first line |
| `--say-inset` | room at the right of a «write here» box at the bottom of the page, for the shell's round button (0 when the button is not there) |
| `--foot-inset` | room under the last line of a page for the shell's round button and for the pet: bottom padding of what scrolls (`var(--foot-inset, 32px)`), never a strip taken from the page; plugin pages get it from `.page`, except with a `hxk-say` at the bottom |

**New theme** = one `makeTheme(id, label, mode, pair, { bg, surface, text, accent })` line in `THEMES`
(every other colour is derived with the same steps as the Aurora pair), or a full entry for hand-tuned colours.
`pair` is the same family in the other mode. It appears in Impostazioni automatically. `ThemeService.set(id)` /
`toggleMode()` (keeps the family); `'auto'` follows the OS. Tip for tints: `color-mix(in srgb, var(--c) 15%, transparent)`.

### Styles (second axis, `core/theme/looks.ts`, 2026-10-29)

Over the colours the user picks a **style** — `classic` (soft corners, full surfaces), `glass` (default) (translucent blurred panels on a shaded
backdrop, rounder, lively motion), `net` (sans everywhere, almost square corners, strong borders, no shadows) — and
can change its four knobs one by one: **corners** (radius scale), **borders** (`--border*` lighter/stronger),
**transparency** (`--surface`, `--bg-subtle`, `--surface-2` with alpha + `--glass`), **animations** (`--dur*`;
`none` stops every animation, `lively` adds card hover and a page entrance). Saved for the owner on every device
(`webui.look.style`, `OwnerPrefsService`), written as tokens + `data-style` / `data-glass` / `data-motion` on `<html>`.
Rules for components: never hardcode radii, durations or opaque page backgrounds (`var(--bg)` on a page root hides
the backdrop); a floating panel gets `hx-glass` (blur on `::before`, so the panel never becomes the containing block
of its `position: fixed` popovers) or, when it holds no fixed children, `backdrop-filter: var(--glass, none)`.

### Scrollbars

Thin and theme-coloured everywhere (`scrollbar-color` / `scrollbar-width`, `::-webkit-scrollbar` only as a fallback
for browsers without them). Inside plugins the SDK kit sets `scrollbar-width: thin`; colours inherit. Don't style
scrollbars per component.

## 3. Kit (`import { ... } from '../../ui'` or `imports: [...UI]`)

| Component | Usage |
|---|---|
| `<hx-logo size>` | the app logo (hearth ring in `--accent`, fire in `--accent-2`): rail, setup, about. Never draw the mascot as logo |
| `<hx-icon name size stroke tone>` | stroke icons; list in `icon.component.ts`. Add an icon to it **and** to the SDK `kit/basics.ts` (same name and path). Every icon a plugin names in its manifest (pages, widgets, quick actions) must be here, or the navigation shows «Info» — `python tools/cloud_test.py flows plugins` checks it |
| `<button hx-btn variant size icon iconRight iconOnly block loading>` | variants `primary · secondary · ghost · subtle · danger`; sizes `sm · md · lg` |
| `.hx-input`, `.hx-select`, `.hx-textarea`, `.hx-check` (+ `.mono`) | global form classes |
| `<hx-field label hint error required>` | label/hint/error wrapper around a control |
| `<hx-toggle [(checked)] label (changed)>` | switch |
| `<hx-date [(value)]>` · `<hx-time [(value)]>` · `<hx-datetime [(value)]>` | Italian date `gg/mm/aaaa` (+ picker) and **24h** time; values `YYYY-MM-DD`, `HH:mm`, `YYYY-MM-DDTHH:mm`. Never use native `datetime-local` / `time` (AM/PM on en-US OS) |
| `<hx-segmented [options] [(value)] (changed)>` | segmented control (`{value,label,icon,title}`) |
| `<hx-badge tone dot color>` | tones `neutral · accent · success · danger · warning · info` |
| `<hx-spinner size>` / `<hx-empty icon title>` | loading / empty state |
| `<hx-page-header title subtitle>` + projected actions | page top bar; below 860 px it leaves room for the menu button by itself |
| `<hx-modal [open] title size (closed)>` + `[footer]` slot | dialog (`sm·md·lg·xl`), ESC/backdrop close; native `<dialog>`: always over the windows of the pages, as toasts are |
| `<hx-popover [open] [anchor]=rect width (closed)>` | floating panel under its button, or above it when there is no room: always whole inside the window, in the browser's top layer (`ui/beside.ts`) |
| `<hx-menu [items] (select)>` + `[trigger]` slot | dropdown (`{id,label,icon,danger,divider}`), same place rules as the popover |
| `<hx-diff [diff] [only] [truncated]>` | unified `git diff` viewer: per-file collapsible (big files start closed), *Unificato / Affiancato* (remembered), `parseDiff()` exported |
| `<hx-markdown [text]>` | GitHub-flavoured markdown (tables, task lists) with theme styles, sanitized |
| `<hx-board key [editing] [arrange] [removable] [configurable]>` with children `data-block data-cells="w h pw ph"` | the only grid for blocks the owner can move and resize (home, widgets, module pages): aligned cells, saved for each width |
| `<hx-resize [(width)] edge [min] [max] [def] key [inline]>` + `savedWidth(key, def)` | drag handle for a side panel: drag, ←/→, double-click = default, clamped to 90vw, width per browser; `inline` for panels that scroll (sits in the flex row) |
| `ToastService.show/success/error(text, tone, action?)` | snackbar (action = undo) |
| `DialogService.confirm(title,msg,label,danger)` / `.choose(title,msg,options)` | awaitable dialogs |

System notices: `<div class="hx-notices [rich]"><div class="hx-notice" data-level="info|success|warning|error"><hx-icon/>
<span class="nt">title</span><span class="nd">detail</span></div></div>` — never style a system message like chat text.
Visibility/style prefs: `NoticePrefsService` (`services/notice-prefs.service.ts`).

Layout helpers: `.hx-row`, `.hx-col`, `.hx-grow`, `.hx-card`, `.hx-muted`, `.hx-small`, `.hx-truncate`,
`.hx-prose` (rendered assistant HTML), `.hx-fade-in`.

## 4. Add a module (example: "Notes")

```ts
// 1) src/app/features/notes/notes-page.component.ts
@Component({
  selector: 'app-notes-page',
  imports: [...UI],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <hx-page-header title="Note" subtitle="…"><button hx-btn variant="primary" icon="plus">Nuova</button></hx-page-header>
    <div class="body">…</div>`,
  styles: [`:host { display:flex; flex-direction:column; flex:1; min-height:0; } .body { flex:1; overflow:auto; padding:18px 24px; }`],
})
export class NotesPageComponent {}

// 2) src/app/app.modules.ts → APP_MODULES
{ path: 'notes', label: 'Note', icon: 'file', load: () => import('./features/notes/notes-page.component').then(m => m.NotesPageComponent) },
```

3. Backend: add `Hestia-WebUI/app/Controllers/NotesController.cs` that proxies to the owning service via
   `HubClient` (see `AgendaController.cs`, the ICS feed). The token middleware already protects `/api/webui/*`.
4. State: a `@Injectable({providedIn:'root'})` store with signals (see `services/notifications.service.ts`),
   API calls in a small `*.api.ts` service; errors → `ToastService`.
5. Document the module in `Hestia-WebUI/hestia-webui.md` and follow the work protocol (`CLAUDE.md`).

## 5. Patterns

- **Pages**: `:host { display:flex; flex-direction:column; flex:1; min-height:0 }`; scroll inside a `.body`.
- **Phone**: the shell shows a burger at top-left (56 px). Give page headers `padding-left: 56px` below 861 px.
- **Lists**: hover `var(--surface-2)`, selected `var(--accent-soft)` + `color: var(--accent)`.
- **Destructive actions**: `DialogService.confirm(..., danger=true)` and, when possible, a toast with "Annulla".
- **Loading**: `<hx-spinner>` inline; never block the whole page.
- **Keyboard**: page-level shortcuts via `@HostListener('document:keydown')`, ignore when focus is in inputs.
  Global: **Ctrl/⌘+J** = the small chat, with this page attached (shell).
- **"Crea con Hestia" entry point**: any page that creates or changes things offers a ghost button with the
  `sparkle` icon (accent color) labelled *Chiedi a Hestia* / *Crea con Hestia…* that calls
  `AssistantService.open({page, intent, label, hints, suggestions, prompt})`. `label` is the chip the user sees
  (short, human); `hints` are compact key/values for Oracle (ids, keys, dates — no prose, every token is paid).
  Reload page data on `AssistantService.changed$` (agenda / Forge / action notices).
- **Side panels are resizable** (the owner likes it): every side column/drawer gets `<hx-resize>` with a `key`
  (shell context panel, Crea con Hestia, Sviluppo list + context panel, Calendario filters, Impostazioni → Sistema modules).
- **Tooltips** (dossier `docs/work/2026-11-18-real-test-problems` D): write a plain `title` (or the `aria-label` of an
  icon-only button) and nothing else: `ui/tooltip.ts` (started by `AppComponent`) gives every one of them, plugins
  included, the same tooltip (hover after 450 ms, keyboard focus, long press on touch). Never build a tooltip of your own.
- **Numbers that count things open them**: an `hxk-stat` tile that counts items gets `list` (the items, shown in a
  panel under the tiles) or `open` (go to the page that lists them). A dead number is bad UX.
- **Model lists** (brain chains, memory, voice engines): always the SDK `ModelChoice` (one element extended by Oracle and Echo: ordered list, a tap on a name
  changes it, a picker that lists only what fits, the services with their key). A good try closes the window, says so and marks the row; a fault keeps it open. Rarely needed choices sit behind «Show the advanced settings».
- **A seat for the assistant's figure**: an element with `data-assistant-seat` (92×124) calls it there while it is in view;
  one per page, only next to words that are the assistant's («Today»).
- **One menu, the side bar** (2026-12-22): a page with `parent` is listed in the side bar, inset under the open page of its
  family (`NavService.family()`), and inside an open space the side bar shows that space's pages with «All spaces» to go
  back; no tab strips. `inside` = the label of the top page in that list. A `detail` page is reached from its parent only.
- **Her balloon** goes under the figure when she stands at the top of the page (`.high`), or it would cover the sentence.
- **Limits of a service** (models, listening, voice): always the SDK `<hxk-limits>`; a service that has finished its day is grey, never a warning.
- **One window**: `<hxk-dialog ?open heading @close>` (buttons in the slot «footer»), on the phone it comes up from below, covers the whole screen and closes with a pull down or Back (an area with its own drag says `data-drag`); `size="screen"` = a page of its own over everything, without heading (an email on the phone). No module draws its own.
- **She speaks first**: a page of a space opens with `<hxk-hero kicker heading sub>` (the assistant's figure and a sentence that
  says what you are looking at, buttons in the slot) and ends with `<hxk-say placeholder>` (write to her about this page).
- **Two good views are two modes** of one page (a switch, last one remembered), not two pages.
- **Writing to her**: always `<hx-write-bar>` (`features/chat/write-bar.component.ts`), on every page; never another box. No
  instruction line under it; the hints live in the placeholder and the tooltips. Mic (tap dictates, hold = voice message) and
  «Talk» sit together in the box. What she found or made is a button with preview under the answer (`hx-answer-things`).
- **The page attached** (2027-01-01): the assistant's button opens the chat with the page on screen attached (`<hx-page-chip>`), and its
  X takes it off. A page never gets a «Let's talk about it» button of its own for this: it says what is open on it, with
  `<hxk-say .hints about=${name}>` or, without a box, `this.host.here?.(name, hints)` in `updated()`. `about` = the name the owner reads.
- **Voice**: soft light in gradients, never bars or thin lines; the figure only when her character is on the site.
- **Random ids**: `uid()` from `core/uid.ts` (`crypto.randomUUID` is missing on plain-http LAN addresses).

## 6. Calendar module (reference implementation)

Since 2026-10-19 the Agenda is Chronos's plugin page (`/p/chronos/agenda`, `/calendar` redirects), written with
the plugin SDK (§7): `Hestia-Chronos/ui/src/agenda.ts` (page: layout, actions, dialogs) and
`ui/src/cal/`: `store.ts` (state, ranges, filters), `api.ts` (Chronos `/api/agenda*` through `host.api`), `views/timegrid.ts` (week/day: windows as bands,
overlap columns, pointer drag/resize with 15-min snap), `views/month.ts`, `views/list.ts`, `mini.ts`, `details.ts`
(popover), `editor.ts` (modal, RRULE builder), `wizard.ts` (module templates). Only the ICS feed stays in the
WebUI (`AgendaController`). Sources/layers: `CalendarSource` (`kind: 'ai' | 'external'`) — external calendars plug in there.

## 6b. Assistant drawer

`features/assistant/assistant-drawer.component.ts` (`<hx-assistant>`, lazy via `@defer` in the shell) +
`services/assistant.service.ts`. Own `ChatService` instance (`providers`, channel `assistant`): the chat code and
packets are shared with the Chat page, the conversation and the Oracle session are not.
Resizable from its left edge (`<hx-resize key="assistant">`, 340px–90vw, default 440px); full screen on phones.

## 7. Sviluppo module

Since 2026-10-19 Sviluppo is Hephaestus' plugin page (`Hestia-Hephaestus/ui/src/development.ts` + `ui/src/forge/`:
store, api, transcript, task panel, repo browser + graph), built with the plugin kit (`hxk-*`) and the same tokens.
The WebUI route `/forge` only redirects to `/p/hephaestus/development`.

## 8. Central settings (`features/settings/`)

Any page can show a Hestia setting (Themis) with `<hx-setting [item]>` (full row: label, help, state badges,
history/undo) or just `<hx-setting-control [item] [compact] (commit)>` (the input), wired to
`CentralSettingsStore.set(item, value)`. Never build a custom form for a module setting: declare it in the module
(`hestia_common.settings_client.setting`, optional `row`/`column` for a table) and it appears in its chapter (`chapters.ts`).
The control follows the meaning, not only the type (2026-12-14): a time (declared unit ms/s/min/h/days) is a number
plus a unit menu in the most readable unit; a float between close limits is a slider with the words of `ends` at its
two sides; `editor: date` is a date picker. Never show «3600 s» or a bare «0.55» to the owner.
A setting that lives only in this client uses `<hx-setting-shell label help [wide]>` (`brief` = one line of help) around its control, so every
row of Impostazioni looks the same and the page search finds it (add it to `personal-rows.ts`, which also feeds
the Ctrl+K palette).

**Shortcut to a setting.** Wherever a page shows a value that the user changes in Impostazioni, put
`<hx-setting-link key="oracle.chat.mode" />` next to it (a small gear + «cambia»): it opens Impostazioni already on
that setting, highlighted. `key` = central setting · `module` = that module's settings · `section` + `row` = a
personal one · `label=""` = gear alone · `(go)` to close a popover. Never write a sentence that tells the user where
to go («predefinita in Impostazioni → Personali»): put the link. Module pages (plugins): `host.openSetting(key?)`;
the gear that opens the module's settings is already drawn on every module page by the shell.

## 9. Client plugins (`features/plugins/`, contract in `docs/work/2026-10-17-client-plugins/SPEC.md` §4)

Module UI is **not** written in this Angular app. A module ships Web Components (Lit) built with
`Hestia-Shared/webui-sdk` (`node build.mjs plugin src/index.ts ui/dist/webui/index.js`) and declares them with
`hestia_common.plugin_client`; the WebUI loads them from the Hub catalog at runtime.

- Element names `<module>-…`; extend `HestiaElement`; no emoji: `<hxk-icon name tone>` (same names as `hx-icon`); use the `hxk-*` kit (icon, button, badge, card, stat, state,
  page-head, empty, list, chart, field, image-picker, quicklog). It reads the same CSS tokens, so plugins follow the theme. `hx-*` stays
  the Angular kit.
- A chat about the thing on the page: `host.chat?.(element, { session, hints, placeholder, answered })` mounts the site's chat in
  the slot `chat` and returns how to close it; never write a second chat or write box. While it is open, `PluginsService.here` (see «The page attached») says what the page
  is about (label, hints, its conversation): the assistant's button starts from there. `hints.title` is the name shown.
- Call only your module: `this.host.api('GET', '/api/ui/...')`. Navigate with `host.navigate(page, params)`;
  feedback with `host.toast`, `host.confirm`; keep offline data in `host.store(name)`; react to `host.on('refresh'|'online'|…)`.
- Widgets get a padded body (12 px) and `ctx.size` (`s|m|l|xl` = 1×1, 2×1, 2×2, 4×2 cells of 170 px); content must
  fit or scroll inside. On phone every widget is one column and one row tall (min 150 px, grows with content).
  The frame already draws the widget title and a chevron to its page: the widget body never repeats them. In a
  flex column filling the cell, keep the key line (`.big`, title) from shrinking (`flex-shrink: 0`), or `truncate` hides it whole.
- Errors from `host.api` are already sentences for people (`r.error`); decide on `r.status` (0 offline, 502/503/504
  not available), never compare `r.error` with a code. Never a text that only says «try again»: the cause, and the button that
  solves it (`core/why.ts`; gate `check_vague_errors.py`).
- A token, key or password is `<hx-secret>` (Angular) or `<hxk-secret>` (plugins): dots, eye, result beside it, last four characters once saved,
  emptied only by «Remove». A failed save never empties it (gate `check_secret_fields.py`).
- What the assistant said with a model in the background: always `<hxk-doing base job .live>` (three levels of detail, remembered), with
  the controller `DoingNow` for what runs in this moment; no page draws that conversation its own way.
- What takes long shows its step, numbers, last and next time: `<hxk-job>`; a download shows `downloadLine` and «Try again».
- What could not be read is «missing», never «nothing here» (`hxk-empty`, `host.missing`).
- The pet walks on the bottom of the window: what scrolls ends with `var(--foot-inset, …)`, and no control is pinned to the very
  bottom-right corner, where the assistant stands.
- **One page pattern** (dossier `docs/work/2026-11-27-webui-rethink` piece 2): a list page opens with
  `<hxk-page-head heading sub ask>` — title, one line of context, at most ONE primary action in the slot (refresh is an
  icon-only ghost button; a second action goes in the page) and «Ask», which opens the assistant on this page
  (`.suggestions` for the chips). Page settings stay on the shell's gear, never in the header. Sub-pages are in the
  side bar: no «‹ Back» link or in-page nav rows. Nothing yet = `<hxk-empty icon heading example>` with the sentence, the
  start button (`slot="action"`) and an example the owner can tap to say it in chat. Detail pages keep their own title.
  No developer text for people: no scores, thresholds, formulas, setting paths or module names
  (`tools/governance/check_module_names.py` blocks a module name in a `tr()` text).
- Quick actions are declared, not drawn: the Home strip, the Ctrl/⌘+K palette and `<hxk-quicklog>` render them.
- **Search providers** (dossier `docs/work/2026-11-27-webui-rethink` piece 3): a module with data the owner looks for
  declares `plugin_client.search(id, label, path, icon=…)` (or `kit.search(label, rows=…, title=…, link=…)` in a
  ModuleKit module) and answers `GET path?q=&limit=` with `hestia_common.search.results(...)` → `{items: [{title, hint,
  icon, link}]}`; `link` is a page of the module («person/12») or `chat:<session_id>`. Never draw a search box of your
  own for «find anything»: the WebUI box asks every provider, in parallel, with a short timeout.
- **Page events → mascot** (dossier `docs/work/2026-11-27-webui-rethink` piece 4): after an action succeeds a page calls
  `this.host.event?.(kind, data)` (`mood_logged`, `workout_done`, `deadline_done`, `budget_over`, `item_added`). The page
  still gives its own toast; it never writes a reaction itself. `services/mascot.service.ts` maps each kind with fixed
  rules (no model) to `react(kind, text?, action?)` — kinds `cheer · proud · comfort · nudge` — at most one every 15 s.
  The characters read the `reaction` signal and play their pose, with the text in a bubble
  and the optional button, which opens the mini chat with a sentence ready (`run(action)`). No mascot on screen: only a
  reaction with a button becomes a toast. A new kind = one rule in `RULES` + its texts in `tr`; never show sprites or
  names of modules in it.
- **Characters** (dossier `docs/work/2026-12-22-mascot-game`): `<hx-characters>` uses the visible blocks of every page as
  the platforms of a game, also inside the plugin pages; there is nothing to do for a new page. They never press or move
  anything. An element where nobody must stand (a map, a drawing area) says `data-perch="off"`; a text being read says `data-perch="read"`, and nobody waits in front of it either. Animated things with a
  meaning stay out of their way: dialogs, menus and the message box are excluded already. New characters are sprite
  sheets of the module «Look», pixel art or drawn, never flat shapes put together.
- In Angular, show a plugin element with `<hx-plugin-outlet [module] [element] [ctx]>` (loading/offline/error states built in).
- Navigation (`layout/shell.component.ts` + `layout/nav.service.ts`, dossier `docs/work/2026-11-27-webui-rethink`):
  an **icon rail** (logo, Oggi, Chat, Agenda, Spazi, the assistant by its chosen name, the pages the owner pins, then
  Cerca, Avvisi with count, Impostazioni, the assistant's state dot) and a **context panel** next to it (`<hx-resize
  key="panel">`, closable, kept per browser) that lists what fits the rail button lit: the spaces (one entry each),
  the conversations (new, pinned, recent, all), the Agenda / assistant / notification pages, Settings + System.
  Every list is built from the page **place** (`page(place=…)`: `space` default for domain modules, `agenda`,
  `assistant`, `notifications`, `system` default for core modules), so a new module finds its place by itself; never
  hard-code a module in the shell. Pins: the pin on a space tile (`webui.sidebar.pinned`, ids `<module>.<page>`).
  Phone (≤ 860 px): bottom bar Oggi · Chat · Agenda · Spazi · Altro, the panel opens as a drawer. One door to the
  assistant from any page: the mascot when one is on screen (click = mini chat `layout/mascot-chat.component.ts`, hold =
  Talk), otherwise the bubble (`layout/quick-bubble.component.ts`); never add a top-level button for a
  feature. A menu that opens from inside the panel or a scrolling list is drawn in the viewport with the global
  `.hx-ctx` (+ `.hx-ctx-scrim`). A divider inside a conversation is the global `.hx-divider`.
  Module names never reach the owner: `moduleLabel()` (mirror of `hestia_common.areas.MODULE_LABELS`).
  A page with `badge: {source, field}` shows that number (read through the plugin call proxy with the catalog poll).

## Pages of one tap (2026-12-24)
`tapStyles` of the SDK: big buttons (`.tap`, `.tap.main`, at least 52 px), choices as pills in a row that scrolls (`.picks`, `.pickb`), a pair of
actions (`.big`), a sheet (`.sheet`). One question at a time, the likely answer first and in the main colour, never a field that must be typed;
the box at the bottom takes words. After the tap: what was saved and «Undo». Used by «Get dressed», «How did it go?», «What did you eat?».
A living card is drawn by the site: the module sends value, words and one figure (`ring`, `fill`, `dots`) or a photo, never colours or markup.
