# SPEC — Problems found in the owner's real test of 1.1.1

| | |
|---|---|
| **Version** | 2.1 |
| **Source** | user via external chat |
| **Status** | Done, his real run with the next release |

## 1. Today (verified in code)
He found the notice «Gmail not connected» on «Today»: its title looked broken under the mouse, the button «Sign in to
Google again» made the notice disappear and did nothing else, and in Connections Google was linked.
- **The button did nothing**: a `command` action is claimed by Hermes and handed back (`{execute: "command"}`) for the
  client to run. «Today» showed «done» instead of running it. The Notifications page opened the technical form of the command.
- **The notice contradicted Connections**: the card looked at the calendar only; the mail can be out by itself (reading
  mail not allowed on Google's page, Gmail API off in the project). A mail search made before Google was ever linked also
  created «sign in again», and nothing took the notice away once Google was linked.
- **The hover**: only the title's words got the grey background, a broken strip on every line of the title.

## 2. Goal
A notice about a link does what it says, disappears only when the link works, and says the same thing as Connections.

## 3. Scope and design
| Point | Decision |
|---|---|
| Action | `connection: "<module>.<id>"` beside `command`. The site («Today», Notifications, the assistant's diary) opens that card and begins the sign-in at once; Telegram goes on with the command |
| Life of the notice | On the site it is not answered by the button: Hecate closes it (`closes`) when Google works again or is unlinked, at the hourly check too |
| Never linked | No «sign in again» notice |
| One notice | Calendar and mail both out = one notice for Google, not two |
| Reason | Mail not allowed, Gmail API off, access refused: each has its own words, the same in the notice and in the card. «Test» fails while the mail is out |
| Access taken back | The card says not linked at once, even if the calendar still held it |
| Other command buttons | On «Today» they open and run the command, no false «done» |
| Hover | The whole block of the notice, like the lines of the day |

The backup notice («Backup waiting») uses the same button and gets the same behaviour.

## 4. Second round (v2.0)
| Point | Cause | Decision |
|---|---|---|
| Google ends on «This sign-in has expired» | With a client of type Desktop, Google goes back to `localhost` = the computer of the browser. He linked the Raspberry's Hestia from his PC, where another Hestia answered without knowing that sign-in | He chose the automatic return: a client of type Web and one fixed page of ours that brings the browser back where the site is open (`hestia-hecate.md`, OAuth Flow). Desktop clients go on, with the page that offers to copy its address. The guide of the card also says to publish the app (in testing the access lasts 7 days) |
| «Google» and «Gmail instant notices» | Two entries for one account | One: the instant notices are an optional part of the Google card |
| Same buttons twice under «Evening recap» | The offers of the day repeated the actions of the notice | Each once |
| No way back to the guided setup | Only the first visit opened it | A card on «Today» and Home until it is finished, and «Initial setup» in Settings → How it is |
| The pet stands in the air | Links, titles and buttons without a box were blocks as wide as their invisible area | Only what is seen |
| The pet stuck | A step planned beyond the side of the window: it pushed against it until tired. On pages made only of cards no place was «free» | Steps stay in the window, a body that does not advance gives up, a card may be stood over |
| The assistant always flying | She flew across the window at every page and scroll, between home and the seat of the page | She fades from one to the other, rides her seat, keeps the place she moved aside to |

## 5. Acceptance criteria
- linking from another computer or from the phone comes back to the card by itself, and the code is never sent to an
  address that is not at home without the owner pressing;
- pressing the button on the site opens the Google card with the sign-in started, and the notice stays;
- once linked, the notice leaves every client by itself;
- Hestia never linked to Google: no notice;
- the title under the mouse is one even block, on computer and phone.
