# Marko's product rules (decisions, dated)

Hestia's owner decided these rules in conversations outside the repo. They are written here so that every
developer — human, Claude Code in Forge, any model — sees them (Cindy idea 11, dossier
`docs/work/2026-10-24-whole-cindy-brainstorm`). Technical contracts stay in `docs/ARCHITECTURE.md`; this file is
the **why** and the product invariants. When a rule changes, add the new decision with its date, do not rewrite
history. No personal data here: the repository is public.

Each rule: the decision · what it means in code · allowed exceptions · how to check.

## R1 — Every module does only its own job (2026-10-10, restated 2026-10-24)
- Oracle is only the brain: it reasons and calls tools inside what is asked. It never stores domain data, never
  writes files for the user, never talks to speech or image engines.
- Hermes is the only one who writes to the owner (notifications, confirmations, questions, reminders).
- Echo is the only voice (speech ↔ text). Apollo is the only image generator door. Archive is the only database.
  Hecate owns external providers (Google, Microsoft, weather, Garmin, phone webhooks). Chronos owns time (agenda,
  calendars, presence).
- Never give a module a job another module was designed for. A new capability = a new module, or the module whose
  job it already is.
- Check: `docs/ARCHITECTURE.md` «Hub is the only door»; reviews reject a service calling another's URL or a
  provider SDK outside its owner.

## R2 — Push, not poll; automatic and manual (2026-10-19)
- Modules are told when something changes (Iris mail doorbell, Chronos signals, Home Assistant websocket, phone
  webhooks). A poll must be justified in the module doc (example: news for the topic radar, nothing pushes them).
- Every input works both ways: Hestia finds it by itself **and** the owner can add or correct it by hand.
- Periodic work = an agenda job or window in Chronos, never a timer or loop in the module.

## R3 — No switch that only hides a feature (2026-10-18)
- A setting is a value to tune (threshold, time, list), declared with `hestia_common.settings_client.setting` in
  Themis. No `enabled: false` that just hides a feature; if a feature exists it works.
- Allowed: per-client display choices (show the pet on this client), pause of an agenda item (owner's decision).
- No new environment variable for a tunable: env = secrets and infrastructure only. No legacy compatibility when a
  value moves to Themis.

## R4 — The assistant proposes, the owner confirms (2026-10-10)
- Changes the assistant decides by itself (settings, agenda, memory clean-up, calendar moves, Forge tasks, new
  quick actions) are proposals delivered by Hermes; the owner confirms.
- The owner's edits always win; a paused or cancelled item stays so (no fallback that re-creates it).
- What the owner asks in chat (2026-12-23): two modes. Automatic: little things at once, a deletion asks, «for this whole
  chat» or «do it without asking» stop the questions there. Manual: every change asks. In code: Oracle's `confirmations.py`.
- Turn authority (2026-10-24): a turn written by the owner can act (with the confirmation gate above); a routine the
  owner wrote acts only inside its instruction; an autonomous turn only reads, proposes and notifies.

## R5 — Clients (2026-10-20, 2026-10-24)
- WebUI and plugins: stroke icons with a tone colour, never emoji. Telegram may keep emoji where there is no
  alternative.
- User-facing texts never name modules or internal parts («Non disponibile», not «Oracle è giù»); no cute names.
- Every function is reachable from Telegram too: a module tool with `telegram_group` + `telegram` hints and a
  `display` block. Menus are configuration (`telegram.menu.layout`), not code.

## R6 — Cost and privacy (2026-10-04, 2026-10-24)
- Prompts for local models are «caveman»: short and dense, every token is paid each turn.
- Exception (2026-12-14): the system prompt that speaks to the owner (persona, style, tool rules) is written in
  full and never compacted: compaction risks losing meaning.
- Everything the model reads and the owner does not (prompts, labels, context lines) is English; the answer is always in the
  language of the owner's last message (2026-11-12). What she writes on her own (notifications, recaps, the first
  message) follows ONE personal setting «Lingua» and never changes language now and then; a module prompt never
  names a language (2026-11-14).
- Oracle does not know the client: each client sends its own answer format. Rapida, Pensata and CoT differ only in
  how much the model reasons, never in what it knows (2026-11-12).
- No personal data in tracked files (chat ids, emails, passwords, names of real people). Configuration values go in
  `.env`; notify targets use `owner`.
- Text sent to a model from logs or reports passes `hestia_common.redact` first.
- Docs follow code: every behaviour change updates the module doc, swagger, ARCHITECTURE and the dossier in the
  same change.

## R8 — The assistant is a person, and it is yours (2026-11-12)
- It knows who you are and that it is **your** assistant: name, she or he, your name are personal settings asked
  once at the first setup. No prompt that talks to you has a fixed name.
- It may write first, like a person (a question, a thought), only with a real reason; how often is a tunable
  (0 = never) and the hours are an agenda window. Life observations stay in the evening recap.
- (2026-11-13) Nothing is random for its own sake: she writes when she has something to say or it has been a
  while, less if you do not answer, little in the first days. And she **observes before proposing**: no
  improvement or setting proposal on a new install, only after days of data and the same thing seen on several
  days (faults are reported at once; on demand always works).
- (2026-11-16) The name you chose is everywhere it speaks of her as a person (buttons, pages, Telegram, voice);
  «Hestia» stays only for the app. What she wrote first stays in the conversation where you answer. Something
  clearly wrong is fixed, not asked about.
- (2026-11-17) The clients take the name too: the site (tab, installed app, login), the Telegram bot and the
  notifications are called as you want, and greet you with the name you chose. «Hestia» stays only for releases,
  installer, file format and technical module names.

## R9 — Backend English, the owner reads his language (2026-11-14, 2026-11-16, 2026-11-17)
- Everything the model reads is English; every fixed text a person reads comes from the catalog in the owner's
  language; chat answers follow the language he writes in, what she writes on her own follows «Language».
- (2026-11-16) Only **Italian and English** are needed today; another language only if he asks.
- (2026-11-16) «Togli tutto l'italiano»: the code has no Italian texts. English is the source, Italian lives only in
  `locales/it/`; every module (Iris and Atlas too) follows «Language».
- (2026-11-17, fourth time) «Cambia TUTTO»: nothing is in production, so stored values, enums, ids, keys, tool and
  command names, file names, comments and dossier folders are English too; never Italian kept «for compatibility».
  It must work for Italian, English and any future language: the model thinks in English and every form of
  communication or interaction toward him (chat, notifications, buttons, voice, errors, installer, host tools)
  follows his language. A language is a folder in `locales/`; his words are read from `words.json` of every
  language. Nothing in the code may name a language.
- How, for every module: `docs/LANGUAGES.md`. Check: `python tools/governance/check_i18n.py` (precheck and CI).

## R10 — Nothing leaves without the owner's explicit yes (2026-12-23)
- «Non può succedere in automatico per nulla al mondo»: an email, or anything else written to other people or services in
  his name, always waits for his tap on a card that shows all of it. Every time, for every caller: chat, routine,
  external AI, module. No setting, no «from now on», no exception.
- In code: the way out itself refuses (one-time code of the card), not the prompt and not the caller. Example: Iris'
  outbox (`Hestia-Iris/app/outbox.py`) and Hecate's send. A new way out (messages, forms, purchases, invitations)
  must be built the same way.
- Not «leaving»: notifications to the owner and the backup on his own Drive, which he set up himself.

## R11 — A photo goes to its place by itself (2026-12-24)
- «Salva subito, con Annulla»: what he sends is recognised, saved in its area at once and shown, with «Undo» and «Change place»; when it
  is not clear, he is asked. The original is always kept. A question about a photo saves nothing.

## R12 — A plan is a suggestion, the past is only what was done (2026-12-24)
- What is planned looks ahead. The past shows only what he really did: never «skipped», «missed», «not done», on no page, recap or signal.
- He may do another workout, routine or dish, or on another day: he says it, and it is right.
- The things of every morning take one tap: the likely answer first, nothing to type, no grams, no lists of sets. `docs/work/2026-12-24-day-in-one-tap`.

## R7 — Working style (2026-10-22, 2026-10-24)
- Threads merge their own PR once CI is green, unless they need an answer from the owner; main must always be ready
  for a `git pull` and a test.
- Large requests can be done «one shot»: one dossier with the plan for the record, no per-item approvals, test and
  finalize at the end.

## R13 — Facts first, true distances, free services (2026-12-31)
- What the owner can do by hand, the assistant can do too (a tool for each action of a page).
- Facts come before opinions; each fact has its own name and is said once. An opinion gives reasons for and against and
  tells what does not add up. Prices are compared only between similar things.
- A distance is the real way, never a straight line. What may be missing goes in the details.
- Free services only: no key that needs a card. Links open in Google Maps.
- A message outside shows on its card who gets it, the whole text and why (R10).
- New pages are shown to the owner with real data before they are released.
- Host programs are installed the regular Windows way, in one fixed folder, listed where Windows lists them, with their removal.

## New feature checklist (put it in every SPEC)
1. What real job does it do for the owner?
2. Which module owns it (R1)? Does it need a new module?
3. Does it add configuration? Only tunables in Themis, no switches (R3), no env for tunables.
4. Push or poll (R2)? Automatic **and** manual?
5. Who confirms (R4)? What happens when the assistant does it alone?
6. Does it work on every client: WebUI (icons, no emoji) and Telegram (tool + display) (R5)?
7. Can the owner stop it, correct it and undo it?
8. Which docs change (module doc, swagger, ARCHITECTURE, AI-GUIDE, flow map, readme)?
9. Texts: all code English, people texts wrapped in `tr` with their Italian entry, registration labels plain English (R9, `docs/LANGUAGES.md`)?


