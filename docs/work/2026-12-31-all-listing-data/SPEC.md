# SPEC — Everything a listing says

| | |
|---|---|
| **Version** | 3.10 |
| **Source** | user via external chat |
| **Status** | Built; the owner looks at the real pictures of the house page before the release |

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

## 8. Pins, real ways, opinion, the new house page (3.0)

- **Pins**: the owner's saved places are the pins. Name, emoji, address or a point touched on the map; add, change, remove
  with Undo. The assistant does the same with two tools.
- **Ways**: car and foot along the streets, to the pins and to the nearest few services that matter, in the details of a
  house. Free OpenStreetMap services. Off until the owner agrees: positions leave the home. No straight lines, and no
  distance for a house that gives only its town.
- **Page**: price, surface, rooms, town and link on top; photos that open large; short text; named facts in groups; ways;
  the opinion; what to ask. Nothing twice, no «Other». The site's privacy notice is not an address. Old houses are read again.
- **Price**: compared only with homes of the same kind, state and size.
- **Opinion**: after the facts, reasons for and against with their number, contradictions between data and text, questions that
  fit the kind of home. Use case `scout.opinion` on the list «Strong»: the light model put class G among the reasons for.
  The strong one is slow, so it works beside the page and is asked once for each house.
- **Unread pages** wait and are tried every half hour, when Atlas answers.
- **Atlas** starts with Windows as a start-up app, no window (the owner: no Task Scheduler; a service has no desktop for the
  check in Edge). The installer does it, the removal undoes it.
- **Email**: the card also says why the email is written.

Accepted when: tests pass, the owner has seen a farmhouse and a flat of his list on the new page and says yes.

## 9. One set of facts, the text read, folding sections, his tastes (3.1)

- **Same facts for every site** (`domain/house_facts.py`): contract, ownership, free or rented, availability, floor and floors,
  lift, bathrooms, kitchen, furnished, balcony, terrace, garden, garage, cellar, heating, air conditioning, surface part by
  part. The data of the listing win, then its own lines, then its text.
- **From the text** (`worker/text_facts.py`, use case `scout.listing_text`): a model reads the text once and gives each value with
  the words it comes from. Words that are not in the text = the value is thrown away. On the page it carries the mark «from
  the text». What nobody says is listed as «Not stated».
- **Sections fold** and stay as he left them, for every house, with a line of essentials when closed.
- **Tastes** (`scout.tastes.plus`, `.minus`, `.neutral`): under each reason he says that it does not count for him, or that it is the
  opposite. The kept opinion follows at once, every later one is written with his tastes. They are seen and taken back in «My
  tastes», in Settings, or by talking to the assistant (`scout_taste`). What is kept stays as the model wrote it: a taste
  taken back brings its reason back.
- **Immobiliare.it**: the site answers Atlas with 403 and its check, also with the old profile and a visible window as in March,
  when it still opened. Hestia does not get round it: no disguise, no automatic opening from his own browser. Offered to him:
  Hestia reads the listings he opens himself. The names of the new facts in that site's page data are not known yet, so
  contract and surface parts come from the drawn page until a real one can be read.

Accepted when: tests pass and he says yes to the real pictures.

## 10. The listings he opens himself (3.2)

He accepted the offer of §9. His yes does not cover getting round the site's refusal.

- An extension for Edge and Chrome (`Hestia-Atlas/extension`) hands over the listing he opens, on the two sites only, to Atlas on
  the same computer, and Atlas to his Hestia. No button, nothing opened by itself, nothing sent elsewhere.
- «To complete» in House hunting: the houses known only from their email. One touch opens the listing, and it is read.
- A listing he opens that Hestia does not know joins the list, without a notice. Rentals are left out, and the mark on
  the browser's icon says so with the reason.
- Only the parts of the listing leave his browser, never the whole page: it may hold his name, email or session.
- Atlas no longer brings its window forward when a site asks if he is a person: the house stays in «To complete» (3.3; the project's
  coordinator chose it, he can change it).
- A site that refuses Atlas is tried again after six hours, not every half hour.
- Installation: Edge lets no program add an extension from outside its store, so once by hand (`extension.bat`); the installer says
  it at the end. On the phone it does not work: there are no such extensions.

Accepted when: a real Immobiliare.it listing he opens is complete on its page.

## 11. Hide, a livelier page, the chat in the listing, Google Maps (3.5)

The owner tried the real site and the page (2026-12-31 and 2027-01-01).

- **Immobiliare.it for real**: a real listing opened in the owner's own Edge arrived through the extension and was read whole:
  price, rooms, floor, energy, costs, agency, photos, plans, text. Nothing about the browser is disguised.
- **A «No» is an answer**: «Lift: No», «Terrace: No» are shown as no, not as «not stated» and not asked to the agency. A row that
  a field of the page says already is not repeated; a row that says more stays. Balcony and parking are read in one place
  (`house_facts.things_of`) for the page, the comparison with what the owner looks for and the assistant's search: there, not there, or not said.
- **Hide** is a button with its word on every card, map row and listing; «Hidden» in the side bar and in the list shows them, with
  «Put it back». The page never deletes them.
- **Closed sections speak**: two columns of tiles with a coloured icon and what matters (facts, energy class, minutes, for and
  against, price next to similar homes, what to ask).
- **The chat inside the listing** is the site's own chat and write box (`host.chat`), one conversation for each house. What the
  owner says of a house is kept as `owner_note`, shown as «You say», goes in the opinion, and the assistant reads the house with
  `scout_house` and writes the note with `scout_mark`.
- **Google Maps**: a touch on a shop or on a pin of the map opens it there (a shop by its name at that point, a pin of the owner by its point only); the
  house has a button in the listing and one on the map. Pins are changed from «My pins».

## 12. Same page for both sites, houses that are deleted (3.7)

His comments on the pictures (2027-01-01).

- **One page**: same sections, order and names for Immobiliare.it and Idealista. What a site does not give is not shown (no «not
  stated» lines); what matters and is missing stays in «To ask». The kind of home comes from the title when the site has no field for it.
- **Fewer buttons on top**: six became two. «I like it» and «Hide» are on the photo, Google Maps is beside the address, «Let's talk»
  is beside «Open everything»; «Prepare the visit request» and the link to the site stay. None is lost.
- **Map and list** have the same height; the list scrolls in its own box (on a phone one is under the other, as before).
- **Hidden houses** are deleted after the days of the setting «Keep hidden houses» (30, 0 = never); the page says so.
- **A listing that is gone** is deleted, hidden or not. Only the answers 404 and 410 delete, given twice, a day apart, while houses of
  that site are really read (price and facts found on a page). Words («listing removed», tied to the listing, on a page answered with
  200) only take the house off the page: it is looked at again every day for a month. A block, an error, no answer, a maintenance
  page or a page that cannot be read changes nothing. A house read again is back. Three failures on a site stop the round.
- **What is the owner's stays** on the page, marked as gone: favourites, houses with a visit (ahead or done) or with a note.
- Hidden houses are looked at once a week, the others once a day, as before.
- **Limit**: Immobiliare.it refuses Atlas. There it is known only when the owner opens the listing: the extension (1.1.0) tells the
  site's answer, unless the page is a check or the answer was of another address. The house goes among the hidden ones, with «Put it
  back»; it is deleted when the same answer comes again a day or more later, or with the other hidden ones. The block is not got round.
- **Deleted** = Archive replaces the whole record (`replace` of `POST /api/entities`) with the address and the date, status `forgotten`: without the
  address the next email would bring the house back. The database backups keep the old data until they expire.

## 13. What is around a house, on the map (3.9)

He accepted the pages on 2027-01-01 and asked for two last changes.

- **No row for two small buttons**: «Let's talk» and «Open everything» are at the top of the listing, in the row of «All houses» (then removed, §14).
- **A touch on a house**, on the map or in the list beside it, shows what is around: the map closes in on the house and its nearest
  places, and the row lists the owner's pins and those places with the real time (the same ways as in the listing, never a straight
  line). «Open the house», or a second touch, opens it; «See all the houses» goes back. Passing the mouse only lights the house.
  Among the houses to complete a touch still opens the listing.
- On a phone the house touched comes right under the map.
- **Names on the map** do not cover each other: a place writes above or below its point, or shows only its picture.

## 14. No «Open everything», no «Let's talk» (3.10)

The two buttons were not clear, and talking about the page belongs to the assistant's button (2027-01-01).

- Both buttons are gone. Each section opens and closes by itself and stays as he left it. The conversation stays at the end of the page.
- The page of a house tells the site what it is about (`host.here`, set by `host.chat`: title, link, price, town, size and the
  conversation of that house). The button itself is changed for the whole site in its own work.
