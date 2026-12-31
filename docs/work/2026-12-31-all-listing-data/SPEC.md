# SPEC — Everything a listing says

| | |
|---|---|
| **Version** | 2.1 |
| **Source** | user via external chat |
| **Status** | Step 1 built; step 2 waits for the owner's choice |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code and on real pages)

- The owner saw two or three facts for each house, no energy class, no photo, no visible link.
- On his Raspberry the page reader (Atlas) does not run, so no listing page was ever read: everything came from the
  words of the alert email.
- Where pages are read, much was lost. Idealista gives the energy class only as an icon and keeps the photos in a
  script: one photo and no class were read, the town could be the name of a building and the address the site's privacy
  notice. Immobiliare.it keeps all its data in `__NEXT_DATA__`, which was never read.
- The alert emails of both sites carry one photo for each house, which was thrown away. Immobiliare.it hides the
  address of the listing behind `clicks.immobiliare.it`, so its emails gave no house.
- Archive kept the first position of a house for ever: the site's exact one never replaced the one searched by address.
- Immobiliare.it shows a check for people («captcha») to the browser of Hestia. It is not bypassed.

## 2. Goal

All the data of both sites in one house, shown on its page, with photos and a link nobody can miss.

## 3. Scope and design

Step 1 (this change):
- `HouseEntity`: energy class, consumption, certificate, type, floors, kitchen, furnished, exposure, availability,
  usable surface, land, highest price, heating costs, phone, floor plans, videos.
- Readers: Idealista (icon, gallery, fees, address, town), Immobiliare.it (`__NEXT_DATA__` wins over the drawn page).
- `worker/mail_links.py`: the photo of each house, and the listing behind an Immobiliare.it link. Only the link around
  a house photo is asked (others switch the alert off), the redirect is read and not followed, the request says a plain
  name of its own. When the site does not answer the email waits for the next cycle.
- Photos stay on the sites and are linked (the owner: «as long as it works»).
- The page: every fact, all photos and plans, «Open on Idealista / Immobiliare.it» first among the actions and on every
  card, «Open in Google Maps», a line that says when only the email was read. Choosing a pin brings the house to the
  middle of the list, clear of the assistant's bar; heart and cross no longer touch the edge.
- Discarded houses leave after `scout.discarded.keep_days` (30; 0 = never). They stay in Archive as `inactive`, so the
  next emails do not bring them back.

Step 2 (2.0, the owner's answers of 2026-12-31; new pictures first, then built):
- No area drawn on the map: he does that on the sites. His places stay as pins.
- The few services that matter are looked up starting from the house, not shown all together on the map.
- No score and no verdict in place of the facts: objective data first, then the opinion of the assistant with the
  reasons for and against.
- The houses with the heart stand out on the map.

Step 3 (2.0): old emails and houses.
- Emails read by an older version are read again once (`MAIL_READER` in `worker/runner.py`, Archive
  `POST /api/archive/{domain}/read-again`): they give the photos and the houses that were missed. Their prices and
  states are old, so a house already here keeps its own, and nobody is notified.
- A site that blocks the page reader no longer stops the pages of the other one.
- The pages are read by Atlas on the owner's computer, linked as a machine of the Raspberry: it exists since 1.2.0.
  Tried with Atlas and its own profile: Immobiliare.it still answers 403 with its check. Only the owner can pass it, by
  hand, in the window of Atlas.

## 4. New feature checklist (`docs/REGOLE-DI-MARKO.md`)
1. Real job for the owner: judge a house without opening the site for each fact.
2. Owner module (R1): Scout.
3. Configuration: `scout.discarded.keep_days` (Themis).
4. Push or poll; automatic and manual: the emails arrive by push; the clean-up runs in the existing reconcile.
5. Who confirms; what the assistant may do alone: only houses the owner discarded leave, nothing is deleted.
6. WebUI (icons, no emoji) and Telegram (tool + display): the pages of Scout; no new tool.
7. Stop, correct, undo: 0 days = never; until then «Put it back».
8. Docs that change: `hestia-scout.md`, `hestia-archive.md`, swagger, root changelog.
9. Texts: English in the code, Italian in the catalog.

## 5. Acceptance criteria
- A real page of each site gives class, photos, fees, address and position.
- A real Immobiliare.it email gives its house with link, price and photo.
- A house discarded longer ago than the setting is off the page and the next email does not bring it back.

## Step 4 (2.1): Atlas alone, linked to the central home

The owner wants the Raspberry to use the Atlas of his PC. A whole satellite stops the other Hestia services of the PC, so
`Hestia-Atlas/link.py` links Atlas alone: same pairing code, key and Hub relay, without Docker, on ports of its own
(`19041` inside the computer, `19042` on the home network, only for who has the key). `host.py` starts both.
On Windows the firewall gets one rule, confirmed by the owner: that program, that port, the central home's address.
Limit: the central home knows the PC by its address; when the router gives it another one, link it again.

On the Raspberry itself (Pi 4, 4 GB, arm64, no desktop): not done. Chromium and Xvfb are in its packages, Edge is not;
about 1.3 GB of memory was free with Hestia running. Nothing was installed or tried there.
