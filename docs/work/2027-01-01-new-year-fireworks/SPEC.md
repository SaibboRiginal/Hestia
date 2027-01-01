# SPEC — Fireworks for the new year

| | |
|---|---|
| **Version** | 1.0 |
| **Source** | user via external chat (2027-01-01: for the new year, fireworks rather than confetti) |
| **Status** | Done |

## 1. Today (verified in code)
The look «New Year» (31 December, 1 January) has the effect `confetti`, the same as a birthday.

## 2. Goal
Fireworks on those two days. Soft, with light and shades, not flat shapes: the same day the owner called a too simple effect cheap.

## 3. Scope and design
1. New effect `fireworks` in Aphrodite, used by «New Year», and free for the owner's own looks. The birthday keeps its confetti.
2. `layout/fireworks.ts` (pure): a programme of twelve shells in about eleven seconds (flowers, hoops, palms, willows), closing with three
   golden willows; the way of a spark = burst, air that holds it, fall.
3. `layout/fireworks-painter.ts`: a climb with a tail, a flash that lights the air, sparks with a glow and a tail that melts away. On a
   dark page light is added to light; on a light page the colours are deeper. One canvas; sparks of a colour are one stroke.
4. As the other effects: only on Today and Home, once per visit, never in the way of a click, off with reduced motion, gone from
   the page afterwards. The layer does not dim them while the last ones open: they go out by themselves.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
Owner module: Aphrodite says which effect, the WebUI draws it. No setting, no switch, no poll. Text: «Fireworks» via `tr`.
Telegram: nothing to show. Docs: `hestia-aphrodite.md`, `hestia-webui.md`.

## 5. Acceptance criteria
- On 1 January the page Today shows fireworks and no confetti; on a birthday the confetti.
- Good on computer and phone, light and dark; no page errors; nothing left in the page after the show.
