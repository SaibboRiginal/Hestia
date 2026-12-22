# SPEC — Real snowflakes, leaves, petals, pumpkins, confetti, hearts and stars

| | |
|---|---|
| **Version** | 2.0 |
| **Source** | user via external chat (2026-12-22: the interface is nice, but the snow is plain and too minimal; he would like real snowflakes); v2.0 Hestia's coordinator, on the project rule that a defect is fixed wherever it appears |
| **Status** | Done |

## 1. Today (verified in code)
The snow is 16 white dots with a grey shadow (`appearance-layer.component.ts`). After it fades out (11 s) its elements stay
in the page and keep being animated, unseen.

## 2. Goal
Snow that looks like snow: crystals with six arms, some far and some near, swinging and turning as they fall. Little CPU.

## 3. Design
1. `layout/snow.ts` computes five crystals (one arm with its branches, turned six times), a fixed snowfall of 29 flakes in
   three depths (16 far, 9 middle, 4 near; every other one on a phone) and the way of each flake.
2. `<hx-snow>` paints each flake once and moves it with one `transform` animation: fall, swing and turn together.
3. White on dark themes, ice blue on light ones, where white cannot be seen.
4. As before: only on Today and Home, about ten seconds, off with reduced motion, never in the way of a click.
5. When the effect (any of them) has faded out its elements leave the page.

## 4. The other effects (v2.0)
They had the same defect: leaves and petals were rounded rectangles, pumpkins ovals, hearts and stars menu icons.
1. One engine for all: `layout/falling.ts` (shapes, colours, depths, way of a piece) and `<hx-falling kind>`; `snow.ts` is gone.
2. Leaves: birch, oak, maple with veins, five autumn colours. Petals: cherry petals open and curled, a whole blossom now
   and then. Pumpkins: ribbed, plain or carved with two faces. Confetti: strips, discs, triangles and streamers in six
   colours. Hearts with light and shade; five-pointed stars and small twinkles.
3. Each effect moves in its own way: leaves and petals swing wide and tumble, confetti spins fast, pumpkins hardly turn.
4. The colours belong to the thing (a leaf is not green because the accent is), not to the page's accent.
5. The sun stays as it is: it is a light, nothing falls.

## 5. Acceptance
- Crystals recognisable at 390 and 1366 px, light and dark; no horizontal overflow, no console errors.
- While it snows the page's main thread works about as much as with the old dots; afterwards nothing of the effect is left.
