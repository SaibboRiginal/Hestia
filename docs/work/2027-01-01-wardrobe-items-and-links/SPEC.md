# SPEC — The wardrobe made right: shop links, clean and to wash, brand first, upright screens

| | |
|---|---|
| **Version** | 2.1 |
| **Source** | user via external chat (test of 1.2.0, points 26c, 62b-62f, wardrobe fields of 79; go of 2027-01-01) |
| **Status** | In progress |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code)
- An item has no place for its shop page, its measurements, the price over time, that it was sent back, or what it replaces; the
  form drops the percentages of the materials only when it is retyped, and cannot write them.
- «In the laundry» is set and removed by hand: nothing says when an item needs a wash nor how it gets clean again.
- The outfit's items open «Start from an item», never the item; tiles are `div` with a click: no link for another tab.
- The brand is a small word after the category, and is missing in the rows of an outfit.
- The items that «also go well» with an outfit live only in its notes: an item used only so has «no outfit».
- Upright, «Start from an item» is a strip of photos without names, categories or search, and scrolls away.
- «Vocabularies» and «Suitcases and lists» do not say what they are for.

## 2. Goal
The owner adds a bought item by pasting its link, always knows what is clean, finds and opens everything by brand, and does it as
well on an upright tablet or phone.

## 3. Scope and design
### 3.1 Fields of an item
`purchase.link` (http/https only) · `measures` `[{name, cm}]` · `materials` with `percent` editable («cotton 95%, elastane 5%») ·
status `returned` (gone, like sold) with `purchase.returned_at` · `replaces` (item id; the other one shows «replaced by») ·
`prices` `[{date, price, currency}]` = the prices seen on the shop page (one a day, only when it changes) · `link_read` (when the
page was read).
### 3.2 From a shop link
- The page is opened by Atlas in the owner's browser (`POST /api/fetch/html` with `pictures`: the product pictures the page itself
  declares, downloaded with the same browser, public addresses only).
- `core/shop.py` reads it without a model: product data of the page (JSON-LD, og:), «NN% word» for the materials, washing degrees.
  Then Oracle (`wardrobe.link`) gives name, category, colours, style in the owner's lists; without it the words of the page are
  matched with the labels of the lists. Works for any shop; no list of shops.
- New item: the form is filled, the owner checks and saves. Existing item: only empty fields are filled, the shop picture only if
  the item has none.
- Computer that opens pages off, or page refused: said in plain words, the link is kept and read later (agenda job
  `wardrobe.links`); «Read the shop pages» does all the items with an unread link, with its progress.
- An item wished for is read again once a week, so its price history grows.
### 3.3 Clean and to wash
`washed_at` of the item + «Worn» marks after it = uses. How many uses before a wash: of the item (`wash_after`, 0 = never), else of
its category (editable in the lists), else the default by category. States: clean, worn n of max, to wash, in the laundry. One tap
«Washed» for one item or for all; taking an item out of the laundry is a wash. Suggestions leave items to wash last.
### 3.4 Brand, opening, links
Brand first and bold in every card, row, label and tool answer; sort by name = brand, then name. Every item and outfit card is a
real link (`host.link`): long press or middle click opens another tab. An item of an outfit opens the item; from there «all its
outfits».
### 3.5 Alternatives
Outfit field `alternatives` `[{for, piece_id}]`: counted among the outfits of that item, shown under the item they replace, chosen
with a touch before «I'll wear this». An item without outfits shows the outfits of the same model in another colour and can be
added there with one touch.
### 3.6 Upright
A tap on an item is for its outfits only, never for the item enlarged. Phone: grid of items, one sliding row of categories with a real
picture each, and the outfits in a window that rises from below and covers the whole screen at once (pulled down to close); it is one
shared piece of the kit, for the other pages too. Computer and tablet: no window; below the items two rows always in sight, the
outfits of the chosen item and the other outfits by season. The page of an item stays behind a small link. Built after the owner's yes on the draft.
### 3.7 Words
«Vocabularies» → «Categories, colours and more», reached from «All items», no longer in the side bar; «Suitcases and lists» says in
one sentence what it does.

### 3.8 Categories with a picture
The owner creates, renames and orders the categories (page «Categories, colours and more») and chooses the picture of each among the
photos of his items; without a choice it is the photo of the item whose name says the category best. Many items move to a category at once.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: add what he bought without typing; know what is clean.
2. Owner module (R1): Wardrobe; Atlas opens the pages; Oracle only reads the words.
3. Configuration: none new; times before a wash are data of the lists.
4. Push or poll; automatic and manual: link read on demand, late ones by the agenda job.
5. Who confirms: a new item is saved by the owner (in chat: his request to add it); nothing is ever overwritten.
6. WebUI (icons, no emoji) and Telegram: form, item page, start; tools `wardrobe_add` with `link`, `wardrobe_washed`.
7. Stop, correct, undo: «Washed» has «Undo»; every field can be edited.
8. Docs that change: `hestia-wardrobe.md`, `hestia-atlas.md`, `swagger.yml`, root changelog.
9. Texts: `tr` + Italian catalogue; words of the parser in `words.json`.

## 5. Acceptance criteria
- A product page (JSON-LD, og: only, or none) gives brand, name, materials with %, degrees, picture; wrong or private addresses are refused.
- Nothing filled by the owner is changed by a reading; the computer off never loses the link.
- An item worn to its limit is «to wash», «Washed» makes it clean, a mark of an older day does not dirty it again.
- An item only among the alternatives has its outfits; the same model in another colour is offered.
- Seen on PC, upright tablet and phone with real photos.
