# SPEC — Mail and expenses: the real mail, one purchase counted once, mails that belong together

| | |
|---|---|
| **Version** | 1.1 |
| **Source** | user via external chat (2026-12-25, 2026-12-31, go on 2027-01-01) |
| **Status** | In progress |

Versioning: minor = refinement, major = scope/design change. Every bump goes in `CHANGELOG.md` (this folder).

## 1. Today (verified in code)

- `Hecate/providers/google.py _gmail_body` joins `text/plain` and `text/html`: the page shows raw code and the models read it.
- Any PayPal mail with «ordine» in it is a payment (`plutus.paypal.payment`): the «delivered» mail of a purchase, dated on the day
  of the delivery and with another transaction code, was written as a second expense.
- An expense of a shop no rule knows lands in «Other» with «What was it?», although the mail names what was bought.
- The page of an expense says «from an email» and not which one. Names keep words of the sentence («favore di …»).
- Nothing is ever changed in the mailbox: Hestia asks Google only for reading and sending. Her «seen» stays on her side, so the
  badge, Gmail and the page disagree.
- The list looks at the last 14 days and 80 mails; an absence longer than Gmail's history takes at most 200 mails.
- Routines started by a mail got the text without sender, subject and date (wrong field names in `routines.on_mail`).

## 2. Goal

The owner sees the mail as its sender made it, decides what stays read, and every purchase is one thing: ordered, paid, shipped,
delivered, with what was inside, counted once on the day it was bought.

## 3. Scope and design

### 3.1 The text and the drawing of a mail (Hecate, Iris)
- `hestia_common/mail_text.py`: `to_text(html)` (what a person reads, no code, no hidden parts) and `to_page(html, pictures)` (the
  drawing: no scripts, forms, frames, remote styles; remote pictures off until asked).
- A message of Hecate: `body` = clean text, always. `html` only when asked (`html=true`): Iris for the page and for the modules that
  read links and photos (Scout: rule option `html`).
- The page draws it in a frame with no scripts and a policy that lets nothing in; «Show the pictures» for this mail or always for
  this sender.

### 3.2 Expenses from mails (Plutus)
- A mail is a payment, a refund, money received, or **news about a purchase** (shipped, delivered, statement, offers): the last
  kind never writes an expense. Delivery news is attached to the purchase it speaks of.
- Day = the day written in the receipt; total = the charged amount, not the first number; name = the shop, without the words
  around it and without legal suffixes cut in half.
- Rows written from news before this change are taken away once, when the mail is read again; a purchase whose receipt was never
  seen is written on the day of the order when the mails tell it.
- Category: rules → what the owner said for the same shop → the model with shop and items («sure» or not). «What was it?» only
  when it is not sure.
- The page of an expense opens with where it comes from, the mail itself, what was bought and its path.

### 3.3 Mails about the same thing (Iris)
- `things.py`: for the mails of shops, couriers and payments the whole text is read once by the model, many per call: stage, shop,
  order and tracking numbers, amount, day, items. Same number = same thing; then same amount and shop; what is left is asked to
  the model. Kind `thing` in `iris-store`.
- `GET /api/email/things`, `/api/email/letters/{id}/thing`, tool `email_parcels`.

### 3.4 Read, put away, thrown away (Hecate, Iris)
- New Google permission `gmail.modify` (read, label, trash; it cannot delete for ever). Without it everything else works and the page says
  what to do; the owner links Google once more.
- A mail read well by the module that wanted it becomes read in Gmail; one that could not be read stays unread with the reason. A person's mail that waits for an
  answer stays unread until the owner opens it.
- Read/unread, archive, trash, several at once: only on the owner's press, with «Undo».

### 3.5 The first month, and after an absence
- First time: the last 30 days. Afterwards from the last mail read, however many they are, in one go.

### 3.6 The page (owner's pick of the drawings, 2027-01-01)
- **B is the normal state**: one long list; the mail opens over it. **A is the pin**: pinned, it stays beside the list until it is let go.
- **Phone**: the mail covers the whole screen at once, from below (`hxk-dialog size="screen"`, the window of the whole site, no second one).
- **C is a place of its own**, «Purchases and parcels»: the mails gathered by purchase, with the space they concern.
- List and mail scroll on their own; the ✕ closes; several are chosen at once; nothing covers the mail; the characters keep off
  (`data-perch="read"`).

### 3.7 Trying it without a real mailbox
`tools/cloud_test.py flows mail`: an invented Gmail (`fake_gmail.py`) read by the real Hecate through `GOOGLE_API_URL`; the fake model
answers what a good one would (`mail_samples.brain`). The judgement of a real model is not measured by it.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: understand his mail and his money without deciphering.
2. Owner module (R1): Hecate = mailbox, Iris = mail, Plutus = money.
3. Configuration: `iris.pictures.senders` (who may show pictures). No switches.
4. Push: modules tell Iris what became of a mail (`MailClient.read`).
5. Who confirms: everything in the mailbox but «read» is the owner's press. Nothing is sent.
6. WebUI and Telegram: parcels and read/archive as tools.
7. Undo: every change of the mailbox.
8. Docs: hecate, iris, plutus, scout, kairos, chronos, swagger, `.env.example`.
9. Texts: `tr` + Italian catalogue.

## 5. Acceptance criteria
- A delivery mail after its receipt leaves one expense, on the day of purchase; also in the other order of arrival.
- No tag, style or script in `body`; the frame of the page runs no script and asks nothing outside before the owner's press.
- Without the new permission nothing breaks and the page says it.
- 250 mails missed while off all arrive.
