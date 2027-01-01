# Hestia-Plutus 💶

**Role:** Expenses (Spese) — every movement in one place: PayPal by email (push), bank statements (Hype PDF) from
the plugin or the chat, quick entry, categories that learn, budgets, recurring payments, statistics
**Node:** main host (with the other domain modules)
**Stack:** Python · FastAPI · Docker · WebUI plugin bundle (Lit, `ui/`) · `pypdf` (text only, no OCR)
**Port:** 19020 · Domain `finance` · Tools `finance_*` · Dossier: `docs/work/2026-10-19-email-push-expenses/`

---

## Responsibility

- Owns the money domain: transactions, categories (seeded, editable), merchant rules (seeded + learned), accounts
  (PayPal, Hype, Contanti seeded; others created when used), budgets, recurring payments, statement imports.
- **Money is signed**: expense < 0, income/refund > 0. A typed positive amount from manual, quick or chat entry is a
  spending. Totals never count a row with `linked_to` nor a `transfer` category.
- **One purchase, one expense** (dossier `docs/work/2027-01-01-mail-and-expenses` §3.2): the day is the one of the purchase, never the one of a
  news. A receipt, an authorization and the notices of the same purchase are recognised by transaction or order number, then by shop,
  amount and near days; notices (shipped, delivered, statements, offers) only add what they know (`mails`, `items`, `order_id`, `tracking`).
  A notice whose receipt never came becomes an expense on the day the shop's own mail tells. Older wrong rows are mended once at startup.
- **Understood by itself** (`understand`): same shop as before, else shop and goods asked to the model many at a time; «What was it?» stays
  only when it is not sure. `GET /transactions/{id}/mail` = the mail it comes from, as it was made, with the path of the purchase.
- **No double counting**: a PayPal payment paid with the card shows up twice (PayPal mail + bank row «PAYPAL *X»).
  `link_pass` links the bank row to the PayPal row (same amount, bank text mentions PayPal, within
  `plutus.link.window_days`): both kept, counted once. Manual links/unlinks win (`link_manual`).
- **Categories**: an explicit category wins, then the rules (longest pattern first), then Oracle for statement rows
  no rule knows, else `other`/`income` with status `to_review` (email/statement only). Correcting with «Always use»
  (`learn`) saves a user rule.
- **Recurring**: same merchant, ±15 % amount, weekly/monthly/yearly interval, 3+ times (2 for yearly) → suggestion;
  the user confirms or dismisses (dismissed ones are not proposed again).
- Does not read mail itself (Iris pushes it), does not call models directly (Oracle `/api/llm/chat` with use case
  `plutus.reading`, chain chosen in the page Models, only as a fallback; the monthly summary text is asked
  with `/api/llm/generate` and `voice: true`: Oracle writes as the assistant; the prompt holds only what to say, the data and the format, never a language: Oracle writes in the personal «Language»), has no database (Archive `finance-store` + blobs).

## Inputs (every input works automatic and manual)

| Input | Automatic | Manual |
|---|---|---|
| PayPal mails | Iris subscription `plutus:paypal` (senders = `plutus.mail.senders`) stores the mail in Archive under `finance` and rings `POST /api/finance/mail`; Plutus reads `archive/finance/unevaluated`, parses (deterministic, Oracle fallback; no model answers → the mails that need one wait together, without asking for each), marks evaluated | «Recheck PayPal emails» (`POST /api/finance/mail/check`, Iris backfill N days) |
| Bank statement PDF | Sent in chat: Oracle hands the blob to `POST /api/finance/attachments` (declared in `attachment_handlers`), reply = preview + «Li registro?» (no id in the text); «yes» → `finance_import_statement(commit=true)` commits the latest preview (`import_id` optional) | Page *Importa*: upload → preview → confirm; undo |
| Photographed receipt | Photo or PDF sent in chat, also without words: Oracle sees that it is a receipt and reads the fields → `POST /api/finance/receipts` (`app/core/receipts.py`): expense `source: receipt` with the picture (`receipt` = blob). Same amount and same day (or a few days and the same shop) already there → only the picture goes on that row. A phone notice (1 day) or a statement row that comes later is linked to it, counted once. No total read → nothing saved | *Undo* and *Change place* under the answer; the receipt is on the page of the transaction |
| Bank app notifications | Phone → Hecate → feed `phone.notification` (`hestia_common.feeds`, `capabilities.feeds`) → `POST /api/finance/phone`; `app/core/phone.py` (deterministic: amount + «pagamento/addebito…» or «ricevuto/accredito…», merchant after «presso/da/a») → transaction `source: phone`, always `to_review`, `external_ref` `phone:` hash (no duplicates); anything else ignored (dossier `2026-10-24-whole-cindy-brainstorm` W4, Cindy 32) | — (choose the apps in Hecate's setting «Apps to listen to») |
| Single expense | — | Quick action «Quick expense» (amount + category chip, undo), form in the plugin, chat «ho speso 12 € al bar» (`finance_add`) |

Statement parser: a line with a date at the start and an amount at the end is a row, lines in between continue the
description, saldo/totale lines are skipped, sign from `-`/`+` or income words. Every row has a stable
`external_ref` (`stmt:` sha256 of account, date, amount, text, occurrence) so re-uploading adds nothing (rows imported
before 2026-12-23 had another hash: they are recognised by what they say). No row
recognised → Oracle extraction. PDFs are kept as Archive blobs (owner `plutus`, or `chat` when sent in chat).

## Storage

Archive `/api/finance-store/records`: table `finance_records (kind, id)` with `data` JSONB, `parent_id`, `ref_id`,
`at`, `updated_at`, `deleted` tombstone, `seq` cursor — same protocol as the other module stores.
Archive data epoch: store answers carry `epoch`; when it changes (a backup rollback swapped the database) the mirror is dropped and reloaded from zero (`[🔄] event=plutus_mirror_reset reason=data_epoch`), so no stale row is written back.
Kinds: tx, category, rule, budget, account, import, recurring, mail (processed mail refs, idempotency), alert (sent
budget alerts, one per category per level per month), reminder.

## Assistant (MCP, domain `finance`)

finance_summary, finance_search (with total), finance_add, finance_update (`always` = learn rule), finance_delete,
finance_budget, finance_set_budget, finance_categories, finance_import_statement (preview by blob id, then commit by
import id), finance_recurring, finance_stats. Each has a REST twin `/api/finance/tools/<name>`. Context line for the
assistant: `GET /api/module/context` (month spent/budget, pace, high budgets, top categories, to review, coming).
`&topic=<signal key>` → the detail behind a reflection signal (`budget_pace:<cat>|month`: spent vs budget, pace,
biggest movements; `unusual_week`: week vs 8-week median, top categories and merchants; `new_subscription:<id>`;
`to_review`); unknown topic → the normal line.
Daily recap piece «Expenses»: `GET /api/module/recap?day=&next=` (spent by category, income, to review, confirmed
recurring payments due next; budget as note; `handled`: payments of the day read from mail or phone notifications). Capability `recap_endpoint`.

## Reflection signals (`hestia_common.signals_client`, dossier `docs/work/2026-10-20-layered-reflection`)

Deterministic, no LLM; texts say «Expenses», never the module name. Stored in Archive `signals-store` through
`Signals("plutus", "finance").sync()` (only changes written, signals gone are retracted).

| Key | Severity | When | Page |
|---|---|---|---|
| `budget_pace:<category>` / `budget_pace:month` | alta / attenzione | budget reached / month pace (spent ÷ days gone × days, from day 5) above budget | budget |
| `unusual_week` | attenzione | this ISO week's spending > 1.5 × median of the previous 8 weeks | statistiche |
| `new_subscription:<rec id>` | info | recurring payment first detected in the last 7 days (`found_at` on the recurring row) | abbonamenti |
| `to_review` | info | ≥ 5 movements to review | movimenti |

Weekly metrics (12 ISO weeks, current included, expenses only): `finance.spent` «Weekly spending» and
`finance.spent.<category>` for the top 4 categories of the period (label = category label). Re-evaluated after every
write (transactions, quick expense, budget, import commit/undo, PayPal mails, MCP writes; `signals.changed()`,
debounced), once after warm-up and by the agenda job `plutus.signals` (daily 17:30, editable) →
`POST /api/finance/signals/run`.

## Notifications (agenda → Hermes)

| Job | When | What |
|---|---|---|
| `plutus.daily` | every day 21:00 | budget alerts at `plutus.alerts.threshold` and at 100 % (switch `plutus.alerts.enabled`), recurring detection |
| `plutus.review` | 1st of the month 09:00 | last month vs budget and the month before, text by Oracle (fallback: plain numbers), only if `plutus.review.enabled` |
| `plutus.signals` | every day 17:30 | reflection signals + weekly metrics → Archive `signals-store` (no notification) |
| `plutus.statement_reminder` | days 3, 6, 9 at 10:00 | last month's statement missing → one reminder (max per week), «Not this month» skips it, only if `plutus.reminder.enabled` |

## Client UI (plugin contract)

Icons, never emoji (DESIGN-SYSTEM rule, `docs/work/2026-10-20-icons-in-clients`): `<hxk-icon name tone>`. Empty states without emoji.

Bundle `ui/src/index.ts` → `/ui/webui/plutus.js` (built in the Dockerfile). Pages: panoramica (month: spent, income,
left, pace, budget bar, categories, donut, latest, coming payments, top merchants, ricontrolla PayPal, chiedi),
movimenti (by month or «to review», category, account, search; new), transactions/:id (category chips, «Always use»,
links, edit, delete), budget, abbonamenti, importa (PDF upload + preview + undo, PayPal state), statistiche (months,
categories, merchants, JSON export), categorie (rename, archive, add; rules). Widgets: mese, ultimi. Quick action:
spesa (category chips from `/quick/categories`, params amount + note, undo). A UI change needs
`up-all.bat --build plutus`.

## Settings (Themis, `plutus.*`)

month_start_day (1; e.g. 27 to count salary to salary), alerts.enabled (true), alerts.threshold (80 %),
review.enabled (false), reminder.enabled / reminder.max_per_week and notifiche.voce (false: amounts read badly
aloud) (from `hestia_common.reminders`), mail.senders
(paypal.it, paypal.com), link.window_days (3, advanced). Currency is the personal setting
`themis.personal.currency` (`follow_personal()`).

## API (via Hub `/route/plutus/...`)

See `Hestia-Swagger/swagger.yml` tag *Plutus*. Groups under `/api/finance`: meta, categories, rules, accounts,
budgets, transactions, summary, stats, recurring, export, imports (+commit, undo), attachments, receipts, transactions/{id}/receipt (file, remove), mail (+check), phone,
quick, alerts/run, review/run, reminders/run|skip, signals/run, tools.

## Export and import (`/api/transfer/*`, dossier `docs/work/2026-10-20-import-export`)

Sections over `finance-store`: `transactions` (tx) · `categories` · `rules` · `budget` · `accounts` (account) · `recurring`.
A transaction pulls its category and account. Statement imports, processed mails, alerts and reminder state are
runtime: never exported. Settings travel through Themis.

## Configuration (infrastructure only)

`SERVICE_NAME`, `SERVICE_BASE_URL`, `HUB_API_URL`, `TZ` (local day for months and jobs), `PLUTUS_UI_DIST`.

## Tests

`python -m pytest -q -m "unit or api or format" Hestia-Plutus/tests` (fake Archive in memory, synthetic receipts and a
generated PDF, no network).


## Coach of the weekly plan (dossier `docs/work/2026-10-20-coach-of-every-kind` §7.3)

Hub tag `coach`; `app/core/coach.py` mounted with `hestia_common.coach.CoachRouter` (needs + review).
- **Targets**: one per budget (category or total) — what is left this budget month spread over the weeks still to go
  (`value`, `unit` = currency, `progress` = spent/budget).
- **Block** «Review expenses» (15', evening, `finance.review`) while movements to review ≥
  `plutus.coach.review_threshold` (10, group «Weekly plan»). After a correction, an import commit or new
  mail payments Plutus tells the plan: changed when the review becomes due, done when it no longer is.
- **Review**: budgets kept vs over in the budget month.

## Telegram card (`display`)
Tools `finance_summary`, `finance_search`, `finance_add` return a `display` card: spent vs budget and pace, categories with orange/red over 80/100 %, «Da rivedere (n)»; movements as merchant · amount · category · date; a saved movement with Cambia categoria / Elimina (red) / Riepilogo. Built with `hestia_common.display`; Hestia-MCP keeps it only for Telegram (docs/work/2026-10-23-telegram-from-scratch §6).

## Undo of a chat write
`finance_add` returns `undo = {tool: finance_delete, args: {id}}` (`hestia_common.mcp_helpers.undo`): the chat shows
«Ho fatto: Registra spesa» with «Cancel».

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Counts through the SDK `plural()` («1 movimento»).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions, the module manual and the PayPal, category and statement prompts are English. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge. Default categories are seeded in the owner's language (`tr(label)` at seeding).

### Page pattern (2026-11-28)

The pages use the shared page header (the month in the context line; «Bank statement» lives on the Import tab) and empty state. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Search everything (2026-11-28)

Provider «Expenses» for the WebUI «Search everything» box: `GET /api/finance/search/transactions?q=` (merchant, description, notes, category; hint = amount and date; opens the transaction). Dossier `docs/work/2026-11-27-webui-rethink` piece 3.

### Mascot reactions (2026-11-28)

The overview of the month in course tells the WebUI `host.event("budget_over", {category?})` when a category (or the whole month) is over budget, once a month per browser (`localStorage` `hx.plutus.over_budget_told`): the mascot nudges with «Where can I save?». Dossier `docs/work/2026-11-27-webui-rethink` piece 4.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: help on «Alert threshold»; payment senders help without module names.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign`)**: the page's sheets have an opaque background (`--surface-float`).

The recap piece says when, why and where for the payments written down by itself (`handled`: `at`, `why`, `page`): the assistant's diary shows them.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: the budget notices, the monthly summary and the statement reminder: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.8)**: pages redrawn. `summary` also gives `coming` (confirmed recurring payments still to leave this month; up to a week late still counts), `coming_total`, `free` (what is left after them), `per_day`, `days_left`. `learn` on a transaction also files the others of the same merchant still to review. The side bar of the space is drawn by `moneySide` (`ui/src/util.ts`); «What was it?» and the amount of an envelope are `ui/src/what.ts`.

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): amounts in the notices and the recap are written with the language's separators (`hestia_common.display.localized`).

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). amounts are read as typed (`1.250` = 1250) and must be finite; a phone payment and its line in the statement are one expense; the PayPal mail kind comes from the subject; a mail not read stays in line; days are the owner's; the owner's rules win ties. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. Rules and accounts keep the letters of every alphabet in their keys.

**2026-12-24** (dossier `docs/work/2026-12-24-nothing-lost`): totals, budgets and statistics count the owner's currency only (`counted`); a row in another one is `foreign: true` and is summed apart in `other_currencies: [{currency, spent, income, count}]` (summary, stats, `finance_summary`, `finance_search`); recurring payments carry their `currency` and only the owner's are taken off the month; `finance_add` takes `currency`. No exchange rates. A statement with the balance after every movement (`statements._drop_balance`): the last number is the balance when previous balance + movement gives it, or when the column says so; the same sum gives the sign where the bank writes none.

### On the home (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
`GET /tile`: what was spent this month. `keep` is false: never kept on a device.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute». «Go over the last 30 days» is a `LongJob`: `GET /api/finance/mail/check` tells the step, how many emails out of how many, how the last one ended; the page draws it with `<hxk-job>`.

**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`): the recap line of today says «Spent today», because «My day» shows it during the day too; the one of a past day has no day in it, the recap says which.

- **What is open, for the assistant** (2027-01-01): the pages tell the site the expense open (`hxk-say about`, `host.here`), so the chat opened by the assistant's button has it attached.

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): the blocks of the page overview and statistics sit on the WebUI's shared grid (`<hx-board>`): the owner moves and resizes them with «Arrange the blocks».
