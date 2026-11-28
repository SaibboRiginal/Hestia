# Page-by-page review of the WebUI

| Version | Source | Status |
|---|---|---|
| 1.2 | user via external chat (Marko, 2026-11-28: «rivedere ogni singola pagina un po alla volta, con tutte le risoluzioni e mobile» · «vedo ancora elementi di Claude nell'UI, semplificare tutte le pagine dei moduli e impostazioni») | in progress |

## Goal

Every page of the WebUI and of the module plugins follows the layout of the rethought shell
(docs/work/2026-11-27-webui-rethink): one typeface, no leftovers of the old Claude-like look, nothing cut or out of the
borders on computer, tablet and phone, no module ids or raw technical answers in front of the owner.

## Method

A Playwright pass photographs every page (home, chat, settings, connections, notices and every non-detail plugin
page) at 1366×820, 820×1100 and 390×844 and lists any element past the right edge and any JS error. Pages are fixed
in groups, one PR per group, with before/after screenshots.

## Group 1 — common to every page

- One typeface: `--font-serif` and `--font-chat` point to `--font-sans`; Source Serif no longer loaded. The Terracotta
  pair (the Claude-like colours) is retired; a saved `terracotta-*` choice becomes Aurora (`theme.service.ts` RETIRED).
- Module tabs strip (plugin-page): margins instead of padding, so a tab never slides under the phone menu button or
  the gear; fade at the right edge on the phone to show it scrolls. A new page starts at the top.
- `moduleLabel(id)` in the SDK: Health, Performance, Agenda (calendar list, runs, widget, details), Email, Commands and
  the settings log show people's names, never «hecate», «archive»…
- Voice page gets its title line (page pattern) instead of tabs under the menu button.
- Agenda list: a run that worked shows only «ok», not the raw answer of the job. Development: engines say «ready» /
  «not available» (the technical reason stays in the tooltip); «Repository», «reset» translated.
- Performance table on the phone: the four main columns. Settings search placeholder short enough for a phone.
- Chat: a leading emoji of a server text (⚠️ 🔄 🤖, Telegram's) is not drawn on the site.

3b: Agenda shows three lists side by side on a laptop (shell panel, its own side list, the grid): the side list folds
by the room the page has; windows drawn as a band by default; development entries in the agenda in plain words.

## Group 2 — Settings (waits for Marko's choice)

Two menus side by side today (shell panel + the page's own list). Proposal: one menu.

## Group 3 — module pages one by one

3a (phone pass): Agenda filters button with the filter icon and a one-line hint for far entries; repeat rules always in
words; Repairs without jargon; Self care diary tags in words; Deadlines rows wrap on the phone (no «undefined»);
Wardrobe vocabularies wrap; Settings log values without raw JSON. Note: the «cut titles» of the first audit came from
the scroll of the page before, fixed in group 1 (new page starts at the top).

## Acceptance criteria

- No element past the right edge in the audit, apart from strips that scroll on purpose.
- No serif text, no Terracotta theme, no module id on any page.
- Typecheck of the WebUI and of every touched plugin; precheck 0 failed.
