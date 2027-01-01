# Hestia-Iris

Email domain service for Hestia.

## Purpose

Iris provides domain-level email operations and publishes command metadata for Oracle/Telegram discovery through Hub.

Iris owns email-domain business logic (search/send/thread abstractions). Provider gateway/runtime ownership is centralized in Hecate when provider mediation is required.

## Endpoints

- GET /health
- GET /api/logs
- GET /api/email/inbox
- GET /api/email/messages
- POST /api/email/send — **prepares** an email and asks the owner; it never sends (see «Outbox»); `reply_to` = id of the mail
  answered (address, subject, conversation come from it)
- POST /api/email/answer `{id, text}` — the same for an answer from the chat or Telegram; without `text` one is prepared
- POST /api/email/outbox/{id}/answer — the owner's tap on the card `{code, action: send|cancel}`
- POST /api/email/outbox/{id}/release — Hecate collects the approved text, once `{code}`
- GET /api/email/today · /count · /waiting — the «Email» page, its badge, the same for assistant and Telegram
- GET /api/email/letters/{id}?look=&pictures= — one mail with its text; `look` = the page as its sender made it, cleaned (`page`, `blocked`, `files`) and its purchase (`thing`) · POST …/{id}/help `{wish}` — what they want + prepared answers · POST /api/email/letters/done `{id, done}`
- GET /api/email/letters/{id}/thing — the purchase it speaks of · GET …/{id}/files/{file} — a file of the mail `{data_b64}`
- POST /api/email/letters/change `{ids, what: read|unread|archive|inbox|trash|untrash}` — here and in Gmail; 409 when Google does not allow it yet
- POST /api/email/read `{results: [{id|reference_id, ok, why}]}` — a module tells which mails it read well
- POST /api/email/pictures `{address, always}` — whose pictures appear by themselves (`iris.pictures.senders`)
- GET /api/email/things?space=&open=&days= · GET /api/email/parcels — purchases with their mails; the parcels on their way
- GET /api/email/box?box=all|sent|archive|trash&q=&limit= — the mailbox, headers only
- GET /api/email/threads/{thread_id}
- POST /api/email/subscriptions — a module declares its full rule set `{owner, rules}` (idempotent; new/changed rules → backfill)
- GET /api/email/subscriptions?owner= — list subscriptions
- DELETE /api/email/subscriptions/{owner}/{key}
- POST /api/email/subscriptions/{owner}/{key}/backfill — `{days}`; re-deliver matching mail of the last days (module «Check now»)
- POST /api/email/incoming — new mail headers from Hecate's watcher `{messages, source}`; 503 when a matched mail could not be stored
- GET /api/email/dispatch — subscriptions, last deliveries, counters, Hecate watcher state (used by the «Email» page)
- POST /api/email/check — ask Hecate's watcher for one check now
- POST /api/module/maintenance/reconcile
- POST /api/maintenance/reconcile

## Hub Registration

- name: iris
- service_type: module
- topology_tags: layer:domain, domain:email, status:experimental
- commands: email_change, email_parcels, email_waiting, email_answer, email_done, email_send (both only prepare), email_search, email_thread, email_subscriptions (read only), iris_reconcile
- capabilities: `mail_dispatch: /api/email/incoming` + WebUI plugin (kind `core`)

## Mail backend (via Hecate)

Iris holds no mail and no credentials. Every endpoint calls Hecate through Hub:
`/api/email/inbox` and `/api/email/messages` → `GET /api/gateway/email/messages` (`q` free text, Gmail
syntax or IMAP criteria, `since` ISO date; Hecate uses the Gmail API with the OAuth token, no IMAP); an approved email →
`POST /api/gateway/email/send` `{id, code}` (`Re:` is added when `thread_id` is given); `/api/email/threads/{thread_id}` →
`GET /api/gateway/email/threads/{thread_id}`, or the mails with that subject when it is not an id (404 = no longer in the
mailbox, said in the language of the owner). Search errors are soft
(`status=error`, `error`, `action_required=reauth_google` when Google must be re-authorized: Hecate
also pushes the Telegram re-auth button); send errors propagate Hecate's 503.

## Outbox — no email leaves without the owner's tap (`app/outbox.py`)

Rule R10, dossier `docs/work/2026-12-23-nothing-leaves-without-ok`. It holds for every caller: chat, the Telegram form,
external AIs, routines, modules. There is no setting to turn it off.

- `email_send` keeps the email (Archive `iris-store`, kind `outbox`) and publishes a Hermes card with recipient, subject
  and the **whole** text, buttons «Send» / «Don't send». The caller reads `status: waiting_confirmation, sent: false`.
- `why` (`email_send`, `email_answer`): the reason in one line, on the card for the owner; it is never in the email.
- The buttons carry a one-time code that only the Hermes notification holds. No code → 403.
- States: `waiting → approved → sending → sent`, or `cancelled`. What leaves is the stored text shown on the card.
- Hecate accepts only `{id, code}` and collects the text here, once: calling Hecate directly sends nothing.
- No card (Hermes down) → the email is dropped, 503. Mailbox not linked → the card can be tapped again. Error after the
  text was collected → state `unknown`, never sent twice; the owner is told to look at the sent mail.
- Logs: `event=outbox_waiting|outbox_sent|outbox_cancelled|outbox_refused`, `[🔄] event=outbox_send_failed`.

## Mail dispatch — push to modules (`app/dispatch.py`)

Modules never poll mail: they **subscribe** to Iris with rules (`hestia_common.mail_client`, re-asserted at boot and
hourly) and Iris pushes matching mail to them. Hecate's watcher (`hecate.mail_watch`) is the only one looking at the
mailbox and posts new mail **headers** to `/api/email/incoming`.

- **Rules** (one per `(owner, key)`, needs `path` + `domain`): `senders` (exact address, or domain / `@domain`,
  subdomains included), `subject_contains` (any word), `labels` (Gmail label), `queries` (Gmail queries, checked by
  asking Hecate). The filled header groups must all match. One mail can match several modules.
- **Storage**: subscriptions in Archive `/api/iris-store` (kind `subscription`, id `<owner>:<key>`), cached in
  memory; loaded at startup (retried every 30 s). Rules removed from an owner's set are deleted.
- **Durable delivery**: for each match Iris fetches the full mail from Hecate and stores it in Archive (`POST
  /api/archive`) under the subscriber's domain with `reference_id = mail:<domain>:<gmail id>` (Archive dedupes), then
  rings the module once via Hub: `POST <path> {owner, key, domain, count, reference_ids, source}`. Module down →
  the mails wait unevaluated in Archive and the module picks them up when it is back. A storage failure answers 503,
  so Hecate keeps its cursor and offers the batch again.
- **Backfill**: a new or changed rule (fingerprint of the match fields), or one that wants more days, triggers a search of the last
  `backfill_days` (default 7), all the mails however many, oldest first. They stay owed (`owed`) until the mailbox was really read:
  Google linked later, or away, means later and not never (`catch_up`, after each look at the mailbox). Also `…/backfill`.
- Logs: `event=mail_dispatched owner= key= count=`, `event=mail_incoming count= delivered= unmatched=`,
  `[🔄] event=mail_ring_failed`, `[🔄] event=mail_store_failed`.

## The owner's mail (`app/letters.py`, dossier `docs/work/2026-12-22-pages-redesign` §3.9)

- One `letter` per mail of the last 30 days in `iris-store`: headers, first words, group, notes (`ask`, `line`, `seen`, `answered`, `done`,
  prepared `replies`). Never the body: it is read from Hecate when the mail is opened.
- Fed by `/api/email/incoming` at once and by a look at inbox and sent mail (at most every 5 minutes, only while the page is used).
- Group = the module's rule (`group`/`done`), then Gmail's labels, then the model (`iris.sort`, 12 mails per call, headers only).
  `[🔄] event=letters_sort_failed`: they stay unsorted and are asked again.
- **First month**: when Google has just been linked Hecate rings `incoming` with no mails and the last 31 days are read; afterwards every mail
  missing is taken by its id, however long Hestia was off.
- **Read marks** (`settle_read`): a mail is marked read in Gmail only after it was read well, by Hestia or by the module that wanted it
  (`POST /api/email/read`); one that could not be read stays unread with its reason (`told`, shown in the mail). A person's mail stays
  unread until the owner opens it. Marks wait in kind `change` while Google does not allow them, and are told later.
- Archive and bin only on the owner's press (page, `email_change`); nothing is ever deleted for ever.
- **The mail as it was made**: cleaned by `hestia_common.mail_text.to_page` and shown by `hxk-mail` in a frame without scripts.
- `iris.reply` prepares the answers on opening. Both use cases have no tools: a mail is a stranger's text.
- Answers and new mails, from the page too, go to the «Outbox»: they leave only from the card. A sent answer takes the mail off who waits.

## Mails about the same purchase (`app/things.py`, dossier `docs/work/2027-01-01-mail-and-expenses` §3.3)

- Mails of shops, couriers and payments are read whole once, five per call (use case `iris.purchases`, kind `fact`); a number that is not
  written in the mail is dropped. They become one `thing`: orders, parcels, amount, goods, space, steps with their day, mails.
- Joined by order or parcel number, then by shop and amount, and what is left by meaning (one call). Two amounts that differ never join.
- A rule with `things: true` is rung when more is known (`{things: [ids], source: "things"}`, no mails): Expenses uses it.
- One that could not be read is tried again at the next look. Logs: `event=things_read`, `[🔄] event=thing_mail_unreadable`.

## WebUI plugin «Email»

Pages: `email` (today), `all`, `sent`, `archive`, `trash` (one list, `ui/src/box.ts`: the mail opens over it, or beside it while pinned, or on the
whole screen of the phone), `purchases` (the mails by purchase), `rules` («What I check for you»: each rule, its last
delivery, «Look again», «Check now» = `POST /api/email/check`). The plugin draws the side bar of the space (`ui/src/util.ts`).

## Telegram menus
Tool titles are plain Italian without emoji; each tool says where it goes on Telegram with `telegram_group` (area) and `telegram={section, primary, summary, label}` (docs/work/2026-10-23-telegram-from-scratch §5.7, checked by `tools/governance/check_telegram.py`). Here: posta › Messaggi: 6; posta › Iscrizioni: 1; posta › Avanzate: 1 (area › section: tools).

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Email»; offline text «Accounts not reachable».


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions and the module manual are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge. It now follows «Lingua» at startup (`SettingsClient("iris").follow_personal()`).

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): texts and page descriptions that spoke of «Hestia» as the assistant use the chosen name (`{assistant}`).

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

Page review (2026-11-28): owners of the email rules and destinations named with `moduleLabel`, never the module id.

### Search everything (2026-11-28)

Provider «Email» for the WebUI «Search everything» box: `GET /api/email/search?q=` (the provider's mailbox search, 4 s timeout: the box never waits for a slow source). Dossier `docs/work/2026-11-27-webui-rethink` piece 3.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

Going over the last days again without a mailbox that answers says what to check (`error` of the backfill), not only that it failed.

**2026-12-23** (`hestia_common.errors.why`, dossier `docs/work/2026-12-23-github-notices`): when Hub or the mail gateway cannot be reached, the answer says only the kind of error; the whole text is in the log.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). mail is kept until the rules are known, a mail that no longer exists or is refused never blocks the others, answers follow «Reply-To», a conversation opens by its id, rules with a search read headers only. A mail without a readable date counts from when it was first seen. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. the standalone compose of the module builds again (from the repository: the shared code lives outside its folder). An email closed (sent or refused) keeps no copy of its text here. The reason of a failed mail search no longer names a module.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

The area also names the letters still waiting for an answer.

**Port** (2026-12-24): published on `127.0.0.1` only. It answers to Hestia's containers and to the computer where it runs, never to the home network (`docs/ARCHITECTURE.md`, «Ports»).

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): why the mailbox cannot be read travels to the page as it is: `problem` = `not_linked` · `scope` (linked without the permission) · `api_off` (Gmail switched off in the owner's Google Cloud project, with `fix_url` = the page that switches it on) · `offline`. The button opens Google's card in «Connections» (`host.openConnection('hecate.google')`). Errors say their cause in words (`hestia_common.failures`), never «try again in a minute».

- **What is open, for the assistant** (2027-01-01): the pages tell the site the email open (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.
