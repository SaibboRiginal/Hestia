# Hestia-Telegram

**Role:** User Interface — Telegram client (chat, every assistant function, notifications)
**Node:** Raspberry Pi (Always-On)
**Stack:** Python · pyTelegramBotAPI · requests · Docker
**Design dossier:** `docs/work/2026-10-23-telegram-from-scratch` (SPEC v3.2, section 10 = as built)

---

## Responsibility

The human-facing client on Telegram. It must:
- relay chat messages to Oracle (streamed, one answer message);
- make **every assistant function** usable without typing commands: all module tools (MCP catalog) through menus
  and guided actions, plus a few local actions;
- show results without the model (module `display` blocks or a generic renderer);
- deliver Hermes notifications and answer their buttons;
- keep one calm visual grammar everywhere (below).

Telegram never decides domain things: modules own their tools and data, Oracle is the brain, Hermes sends.

---

## Visual grammar (`telegram_bot/ui.py`)

- **Markers (hybrid)**: tone dots 🔴🟠🟢🔵 only on a title line (errors, warnings, outcomes, notifications);
  one emoji per area only on area buttons and result titles; 👍 / 👎 for the vote; chat reactions are real emoji. No
  other emoji in texts or buttons
  (tests scan the strings; module titles are checked by `tools/governance/check_telegram.py`).
- **Card** = bold title (optional crumbs `Aree › Spese`), italic subtitle, `•` lines, footer. HTML parse mode only.
- **Buttons**: labels ≤ 24 characters cut on a word, two per row (longer than 18 alone); Telegram styles
  `primary` / `success` / `danger` (Conferma, Elimina), disabled buttons for states («Fatto · da WebUI»), copy buttons.
- **Errors** say what failed in plain Italian (`ui.error`), never an exception, id or module name.

## Navigation (configuration, not code)

- **Bottom keyboard** (always there): Oggi · Aree · Notifiche · Impostazioni. Tapping a key during a guided action
  leaves it.
- **«Today»** shows the same day as the site's first page (tool `day_view`: the assistant's sentence, what waits for an
  answer, what it took care of, the day in order), then «Now».
- **`/` menu** (10): `today`, `areas`, `now`, `discover`, `notifications`, `settings`, `new`, `voice`, `status`,
  `help` (`/now` and `/discover` are aliases of the tools `metis_now`, `metis_discover`). Old names keep
  working (`ALIASES`: `/start`, `/clear`, `/settings`, `/commands`, `/scout_list` → `scout_search` (named `scout.search` until 2026-11-27) since its double `scout_listings` was removed on 2026-11-14…); any tool name typed as `/name k=v free text`
  starts that action with the values given.
- **Cards**: Home (greeting, notifications to see), Oggi (agenda + weather + «Now»: up to 4 suggestions read from
  `GET /api/metis/now?client=telegram`, each with its reason and a button; the fixed «Today» actions when Metis has
  nothing or is away), Aree (17 areas + «Usate
  spesso»), area card (summary tool + primary actions + «All actions» by section, «Advanced» last). One live
  navigation message edited in place; an old message's buttons answer «This menu is old» and open a fresh one.
- **Usage taps** (W6): every action start (`actions.start`) also pushes a tap to Metis in the background
  (`telegram_bot/usage.py`, `POST /api/metis/usage`); a failed push is only logged (`[🔄]`), the local «Usate
  spesso» count stays.
- **W5 areas**: «Deadlines», «Nutrition», «People», «Home» (Home Assistant; the real-estate area is now labelled
  «Houses» so the two never look alike), «Documents», «Images and look».
- **Where the menu comes from** (`telegram_bot/menu/`), later wins:
  1. `defaults.py` — data only: keyboard, doors, commands, aliases, areas (key, label, emoji, order, aliases),
     `SERVICE_AREAS`, «Today» content;
  2. module hints on each tool: `telegram_group` (area), `telegram: {section, primary, summary, label}`;
  3. Themis setting **`telegram.menu.layout`** (system scope, same shape as the defaults, every part optional):
     edited from Telegram (Impostazioni › Menu: rename, emoji, order, move an action, pin primaries, new area, reset),
     from the WebUI settings panel, or proposed by the assistant (the user confirms).
  A tool that nothing mentions still appears (area from module group, else module, else «Other»); only section
  `interno` is hidden. Reachability: primary actions ≤ 2 taps, every action ≤ 5 taps plus paging.
- **Catalog** (`catalog.py`): Hestia-MCP `tools/list` as client `telegram` through Hub (input schema + hints),
  refreshed on Hub `registry-changed`; local actions from `local_actions.py`.

## Guided actions (`telegram_bot/actions.py`, `inputs.py`)

- Fields come from the tool's JSON schema: label in words, help, «Es.» example, «Step i of n»; enum/boolean/
  `arg_picker` → buttons; numbers, dates («tomorrow», «25/10»), times («18.30»), amounts («12,50 €») parsed in Italian;
  a date alone for a date-time asks the time. Indietro · Salta · Annulla on every step.
- Writes get a **confirmation card** (Conferma); destructive tools get «Delete» in red and «It can't be undone».
- Result: «One moment…» then the result card with the module's next-step buttons, «Change», «‹ Area», «Again».
  Images come as photo / album, exports as a document.
- A file sent while an action waits for one is the answer (Archive blob when the schema asks `blob_id`). A voice
  note or audio counts too: a field with `contentMediaType: audio/*` asks «Mandami un vocale» (spoken diary,
  voiceprint), otherwise voice notes go to the chat as before.
- Writing a sentence during an action asks «Vuoi uscire da X?»; a spoken answer works like a typed one.
- Flows, pending confirmations and short callback ids are persisted in `data/telegram_ui.json`
  (`TELEGRAM_UI_STATE_FILE`), so buttons keep working after a restart.

## Results without the model (`render.py`)

A tool result is drawn by Telegram, never sent to Oracle for formatting:
- **`display` block** (`hestia_common.display`) when the module returns one: title, subtitle, lines, items (with link
  and tone), up to 6 next-step actions (tool + preset args + style), images, and `files` (Archive blobs
  `{blob_id, name, mime}`: fetched through Hub `archive api/blobs/{id}/base64` and sent under the card as a photo
  for `image/*`, otherwise as a document; a missing blob is logged `[🔄]` and the card stays). Today: Hercules (summary, next
  workout), Chronos (agenda, agenda today), Hygieia (today, overview), Plutus (summary, search, add), Wardrobe
  (summary, suggest), Scout (listings, stats). Hestia-MCP strips `display` for every other client.
- otherwise a **generic renderer**: lists → `•` lines (title + 2–3 meta, no ids, no «n/d»), money/date fields in
  Italian, errors red, plain text as is.

## Local actions (`local_actions.py`)

Actions that belong to the client itself, declared like tools (`T(name, title, description, …)`, checked by
`check_command_contracts`): `new` (new conversation; the one before stays in the history), `voice` / `voice_on` /
`voice_off`, `help`, `webui_token` / `webui_status` / `webui_revoke`, `documents` / `document_pin` /
`document_created_delete`, `new_reminder` / `new_activity` (Archive calendar items), `new_alert` (Oracle
subscription compile), `rating_paused`.

## Chat (`services/chat_service.py`, `reply_renderer.py`)

- One Oracle stream → **one answer message** (status → steps «• Uso: <azione>» → streamed tokens → final); split
  only above 4000 characters. A card with a plain list (digest, recap) stays one message: bullets become separate
  messages only when they carry links (link previews), docs/work/2026-11-19-telegram-real-test-errors. Reasoning in an expandable quote «Ragionamento · N passi»;
  with tool calls and no reasoning the quote is «Strumenti usati · N» (never «Reasoning» for a model that
  did not reason).
- Notices from Oracle are italic lines inside the answer (🔴 only for errors), per the notice setting.
- **Reply or quote = context**: replying to (or quoting part of) any message sends
  `quoted: {text, from: assistant|user|notification, at, ref}` with `/api/chat`; Oracle uses it for that turn only.
- Under an answer: Ascolta · 👍 · 👎 on one row (vote shown at `telegram.feedback.prompt_rate`). The vote buttons carry
  Oracle's `trace_id` of the turn (`fb:good:<id>`), saved as the feedback `interaction_id`, so the vote lands on that
  answer in the training dataset (docs/work/2026-10-30-training-dataset).
- Requests carry `"client": "telegram"`; Oracle adds tone and personal instructions itself.
- **A broken answer goes on** (dossier `docs/work/2026-11-27-chat-turn-survives`): Oracle runs the turn on its own and
  sends `heartbeat` frames while silent (ignored). If the stream breaks anyway, `follow_live_turn` reads the same turn
  again (`/api/chat/live/stream`, offset = frames already read, header `X-Hestia-Turn`) into the same message,
  retrying with a growing pause for up to 10 minutes (Hub/Oracle unreachable for a while). When the turn is no longer
  live, its saved answer is taken from the conversation (`/api/ui/chats/{id}/messages`) and shown in the same
  message; «I couldn't answer» only when no answer exists. Not covered: the bot itself restarting mid-turn (Marko
  2026-11-27: acceptable).

### Voice (`services/voice_service.py`, dossier `docs/work/2026-10-20-voice-module`)
- A voice note is transcribed by Echo (use `telegram.voice_note`) and shown as «*testo*», then handled like the same
  sentence typed (or as the answer of an open guided action). Echo down → «Non riesco ad ascoltare il vocale adesso,
  puoi scrivermelo?» (`[🔄]`).
- «Ascolta» (`voice:play`): Echo reads the reply (use `telegram.answer`), kept so a second tap does not regenerate.
- `/voice` toggles spoken answers to voice notes (session setting `voice_live`); the written reply always stays.
  With spoken answers on, the voice note's turn goes to Oracle with `spoken: true` (short, speakable answer).
- **She wrote first** (dossier `docs/work/2026-11-12-identity-and-proactivity`): a notification whose payload has
  `_chat` is sent as plain chat text (escaped, no card, no tone dot, no cut at 80 characters) and remembered like an
  answer of hers («Ascolta» and the owner's reactions work on it). Hermes never retracts it.
- **Reactions** (`services/reactions.py`, dossier `docs/work/2026-11-06-living-hestia`): Oracle's `reaction` frame →
  `setMessageReaction` on the owner's message (Telegram's own emoji list; a near one is mapped, 😂 → 🤣, otherwise
  skipped); `final.reaction_only` → no text, the «Sto pensando…» message is deleted. The owner's reactions on her
  messages (`message_reaction` updates, asked for in `ALLOWED_UPDATES`) → Oracle `POST /api/chat/reaction` with the
  reacted text when the bot still has it.
- **Stickers** (`services/stickers.py`, dossier `docs/work/2026-12-22-mascot-game`): here the characters of the site are pictures.
  With a message the bot tells Oracle who lives on the site (`stage` with `stickers: true`, read from Aphrodite every 10 min);
  the `mascot.stage` signal of the answer → `GET /api/appearance/sticker` → `sendSticker`, silent, after the text. For
  `telegram.stickers.gap_minutes` after one Oracle is not told, so none comes. No look module or no character = no sticker.
- Another model answering (dossier `docs/work/2026-11-13-sidebar-and-chat`): Oracle's `final.model` is remembered per
  chat (in memory); when it differs from the last answer's, one line `〜 <model> 〜` opens the answer. No line for
  the first answer after a restart or when Oracle does not name the model.
- Hermes `update` with `voice.audio_b64` → voice message replying to the notification.

### Settings (`services/chat_settings.py`)
Impostazioni opens one panel edited in place: tone (`oracle.chat.tone`), mode (`oracle.chat.mode`), reasoning
display, notices, voice, personal instructions (`oracle.chat.instructions`), plus «Menu» (the editor above). Tone,
mode and instructions are central settings (Themis, layer client `telegram`) through `personal_settings.py`.

### One answer at a time per chat (`services/chat_wait.py`)
A text written while the assistant is still answering in the same chat waits (note «In attesa» with the button
«Aggiungi ora», callback `cw:<id>`) and goes as the next turn when the answer ends; several waiting texts go
together, in order. «Aggiungi ora» → Oracle `POST /api/chat/steer`: the running answer reads it at its next step
(signal `chat.steer_taken`); a text it did not take still goes next. Dossier `docs/work/2026-11-18-real-test-problems` B.

### Confirm cards and assistant questions
- An Oracle `question` with `question_id` (a Themis proposal made in this chat, something to delete) becomes a card with
  one button per answer; the answer goes to `POST /api/chat/question-answer` (`client: telegram`) and what Oracle says of it
  (`action.message`: done, not done, too late) is written under the card.
- `ask_user` questions (`services/assistant_questions.py`): Sì/No, single choice, multiple choice (toggles +
  «Send»), «Other…» / free text; a question no longer open answers «this question is no longer open».

## Notifications (`services/notifications.py`)

- Hermes `/api/notify`: `notification` → message with tone dot and buttons `na:<short id>` (old `ntf:` still
  accepted), «Open» opens the WebUI page as Mini App when there is a public https address; `update` → buttons
  replaced by a disabled state button («Vista su WebUI», «Approva · da WebUI»); `retract` → deleted; repeat chains
  in italics, superseded ones deleted (over 48 h: «Replaced»).
- Button → Hermes `/api/notifications/{id}/answer` (first answer wins; 409 → «Already handled»).
- Any message of the owner marks the notifications shown here as seen (`/api/notifications/seen-all`).
- Secret form (`secret` in the body, Cindy 4): an «Insert» button opens the WebUI Notifiche page as Mini App
  (`/p/hermes/notifications?secret=<id>`); without a public address a line says to open the WebUI. The value is never
  asked or typed in the chat.
- `silent` (held, quiet, or another client in use: Hermes rings only where the owner is) → not sent here, inbox only.

## Mini App (`telegram_bot/webapp.py`)

With `WEBUI_PUBLIC_URL` (or `CLOUDFLARE_TUNNEL_HOSTNAME`) on https: chat menu button «Open Hestia» and «Open»
buttons open WebUI pages inside Telegram (`?tg=1`). The page logs in by itself: WebUI
`POST /api/webui/auth/telegram` asks this module `POST /api/webapp/verify` (via Hub) to check Telegram's signed
`initData` with the bot token (fresh ≤ 24 h, user in `ALLOWED_USER_ID`); the WebUI then issues a 12-hour session
token. With http the button is a plain link; with no public address no button is drawn.

## Access control (fail closed)
- `ALLOWED_USER_ID` (one id or comma-separated) is **required**: unset → the bot answers nobody and tells the sender
  their id. Checked on every message and every callback (`telegram_runtime`).

## Owner notification alias
- Services notify `target: "owner"`; Telegram resolves it to the first `ALLOWED_USER_ID`
  (`core.resolve_notify_target`). The chat id lives only in `Hestia-Telegram/app/.env`.

## OAuth paste shortcut
- A pasted `/api/gateway/auth/callback/<provider>?code=…` URL goes straight to Hecate
  (`POST /api/gateway/auth/complete/<provider>` via Hub); reply 🟢 / 🔴 without raw errors (`services/oauth_paste.py`).

## Module settings (Themis, `app/telegram_settings.py`)
Env keeps only secrets/infrastructure: `TELEGRAM_BOT_TOKEN`, `ALLOWED_USER_ID`, `HUB_API_URL`, `TELEGRAM_BASE_URL`,
`TELEGRAM_CONTROL_PORT`, `FEEDBACK_ARCHIVE_URL`, `WEBUI_API_URL`, `WEBUI_PUBLIC_URL`, `WEBUI_ADMIN_SECRET`,
`TELEGRAM_UI_STATE_FILE`.

| Key | Default |
|---|---|
| `telegram.feedback.prompt_rate` | 0.15 |
| `telegram.feedback.snooze_days` | 7 |
| `telegram.chat.client_instructions` | Telegram format contract (no emoji, HTML), in English like every text the model reads. Telegram owns it: Oracle carries no format rule |
| `telegram.oracle.stream_timeout` | 600 s |
| `telegram.stickers.gap_minutes` | 30 (least time between two stickers in a chat) |
| `telegram.menu.layout` | `{}` (system scope; see Navigation) |
| `telegram.log.level` | `LOG_LEVEL` at boot |

Removed with the redesign: `telegram.alerts.buffer_window`, `telegram.commands.hidden*`, `telegram.signals.*`.
Removed 2026-11-14: `telegram.chat.locale` (read by nobody): the language of notifications and formatted results is
the personal setting `themis.personal.language` (`docs/work/2026-11-14-personal-language`).

## API Endpoints (control server, `services/control_service.py`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/notify` | Hermes notification client (notification / update / retract, see Notifications) |
| `POST` | `/api/webapp/verify` | WebUI via Hub: `{init_data}` → `{ok: true, user_id}` or 403 `{ok: false, reason}` (Mini App login) |
| `POST` | `/api/access` | WebUI via Hub: `{stopped: true\|false}`. Lost phone or stolen account: the bot answers nobody, sends nothing and the Mini App no longer enters, until it is let in again from a recognised device (file `data/stopped`, survives restarts) |
| `POST` | `/api/events/registry-changed` | Hub: tools changed → catalog refresh |
| `POST` | `/api/chat-queue/drain` | Chronos: Oracle is back, answer queued messages |
| `GET` | `/health` | Service health |
| `GET` | `/api/settings/effective` | Themis: values in use |
| `POST` | `/api/settings/reload` | Themis: push changed values |
| `GET` | `/api/logs` | Log buffer |

`/api/dispatch/send` (legacy) was removed: every notification goes through Hermes `/api/notify`.

## WebUI token actions
`webui_token` (once a device is recognised a code opens nothing: it answers like «Connect me»), `webui_status`, `webui_revoke` call the WebUI admin API directly (`WEBUI_API_URL`, security exception:
not via Hub) with `X-WebUI-Admin-Secret` when `WEBUI_ADMIN_SECRET` is set. The token comes with «Open» and «Copy».

## Assistant presence
Every allowed message, file and button pings Chronos presence (`telegram`, debounced 60 s, `services/presence.py`).
`/status` shows the assistant state.

## Oracle offline (chat queue)
SPEC `docs/work/2026-10-19-oracle-offline`, `services/chat_queue.py`. A message Oracle does not accept is stored in
Archive (`/api/chat-queue`, client `telegram`) and the reply is «🟠 Non disponibile: messaggio in coda, ti rispondo
appena possibile.» `POST /api/chat-queue/drain` and startup answer the queue chat by chat in one turn (`queued`).
After 5 drains without an answer Archive marks the message `failed`: the owner then gets one notice through Hermes
(«Messaggio senza risposta», with the text, key `chat_queue.failed.telegram.<id>`) instead of losing it silently
(core review 2026-11-27 §4.2).

## Constraints
- Domain decisions stay in modules; Telegram only presents and asks.
- No database access, no LLM formatting of tool results, no module names in user texts.
- Service calls go through Hub (exceptions: Oracle chat streaming, WebUI admin API).

## Tests
`python -m pytest -q -m "unit or api or format" Hestia-Telegram/tests` — grammar, store, inputs, renderer, menu
reachability over every module tool, action flow, notifications, settings, Mini App signature.
`python tools/governance/check_telegram.py` — no emoji in tool titles, every tool in an area, labels fit.

## Questions from the assistant (v3 A, `services/assistant_questions.py`)

When the assistant asks (Oracle tool `ask_user`, question id `ask_…`) the question arrives as a message with inline
buttons: confirm (Sì/No), single choice, multiple choice (toggles + «Send»), «Other…» or free text (the next text
message is the answer). The callback is answered at once, then the answer goes to Oracle
`/api/chat/question-answer`; its `resume` message is sent as the next chat turn, so the reply comes as usual. A
question no longer open answers «⌛ this question is no longer open».

**Questions in notifications** (dossier `docs/work/2026-10-30-questions-in-notifications`): a Hermes notification with `question` gets the same
keyboard (`assistant_questions.notification_rows`), the answer goes to Hermes `/api/notifications/{id}/reply`
(first answer wins; «This question was already handled» otherwise). A notification arrives unasked, so its free answer
is never the next message written: «Rispondi…» / «Other…» starts it (callback `askw:`), or a reply to the notification
message is the answer (`notifications.answer_by_reply`). «Open» stays under the keyboard.

## Answer extras (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 1)
`services/answer_extras.py` + `ReplyRenderer`:
- ```` ```hestia-ui ```` components in an answer are shown as plain text (`ui_blocks.to_text`); their buttons
  become an inline keyboard «Choose» whose tap sends the button's text as the next chat message (callback `uisend:`).
- `final.origin` not from the owner (`routine`, `autonomous`) adds its label in italics above the answer.
- A photo or a document without words goes with no words: the assistant puts it in its area (dossier `docs/work/2026-12-24-photos-to-the-right-place`).
  The caption of an album is for all its photos. Under the answer: next steps («Remind me on …»), «Cancel» and the other areas («→ Expenses»);
  these buttons already say all, so they run at once (preset `_now`), never for a destructive tool.
- The `changes` frame becomes «📝 I did it» with one «↩️ Cancel…» button per change that has an undo; the tap
  (callback `undo:`, same chat only, 24 h) runs the undo tool through Hestia-MCP; on failure the button stays.
- `goal.progress` notices («🎯 Goal») follow the normal notice settings.

## Data and backup (`app/telegram_bot/transfer_actions.py`, dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 3, parity F)
- «Export the data»: Telegram (a client, like the WebUI page) asks every module with the `transfer` capability for its
  export through Hub and sends `hestia-AAAA-MM-GG.hestia` (gzip JSON, same format, no photos) as a document.
- «Import data»: asks for the file, shows the preview (dry run), «Import» merges (adds/updates, never deletes) and
  first sends back the current data of the same modules as `hestia-prima-….hestia` (import it to go back). The file
  waits in memory 30 min at most, one use, same chat only.
- «Restore a backup» (list of Drive backups → «Ripristina <data>», destructive confirm) and «Undo restore»
  call Archive `/api/backup/restore` · `/undo`; status, list and «Back up now» are Archive tools.

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Menu areas (`AREAS`, `SERVICE_AREAS`) now come from `hestia_common.areas`, the same list the WebUI uses (web clients draw `icon`, Telegram keeps `emoji`).

## Setup mode: link the owner with a code (`services/setup_link.py`, dossier `docs/work/2026-10-30-one-click-setup`)

While `ALLOWED_USER_ID` is empty the bot answers nobody, except a message of exactly 6 digits: it is sent to
Hephaestus (`POST /route/hephaestus/api/setup/telegram/claim {code, user_id}`); the right code (shown by the guided
setup in the browser) makes the sender the owner («Fatto, ti riconosco!»), a wrong one says so, no active code says
to open the setup. Hephaestus then writes `ALLOWED_USER_ID` and re-creates the bot. The guided setup itself stays in
the browser on purpose: tokens and keys must not travel in a chat.

**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool and field descriptions are
English (for the model); the help under each form field comes from the field `title`, then the people catalog
`hestia_common/locales/<lang>/tools.json` (`i18n.param_help`, language `themis.personal.language` via
`settings.follow_personal()`), then the description.

**2026-11-14 (Telegram in the owner's language, same dossier, phase 2a)**: every fixed text goes through
`hestia_common.i18n.t` (`tr`): the `ui` helpers translate button labels, card titles, subtitles, footers, notes,
outcomes and errors; the bottom keyboard is shown translated and `Menu.door_for_text` matches both the Italian and
the translated label; bot commands and description, form field labels, result field labels and dates too.
A file sent without a caption asks the model in English and to answer in the owner's language.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.
**2026-11-16** (dossier `docs/work/2026-11-16-name-everywhere`): fixed texts that speak of the assistant as a person
use the chosen name (`{assistant}` through `hestia_common.i18n.t`, e.g. the setup link «talk to …»); «Apri
Hestia» and other texts about the app keep «Hestia».

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): the bot takes the assistant's chosen name (`set_bot_identity`: `setMyName` only when it differs) and describes itself in «Lingua» («I'm {assistant}, your personal assistant…»); a change of name, she/he or language runs `setup_bot_profile` again (`on_personal_change`). `/start` greets the owner by name.

## Module agents (Oracle operating mode «agents», 2026-11-17)
The `agent` frame (a module agent at work) becomes one status line «<job>: al lavoro…» and one step per start/end in the reasoning block (`ReplyRenderer.on_agent`); the label is translated with `tr`. Dossier `docs/work/2026-11-06-modules-as-agents`.

## Choices, cards and tests of daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
- A new wardrobe item asks first for the link of the shop: with it name and category are not needed.
- «Washed» asks which items, or everything that is to wash.
- **Pickers** (`menu/pickers.py`): a field that names a thing (routine, garment, reminder, memory clean-up, forge task, setting…) is a list
  of buttons read from its module, never an id to type. A choice can fill other fields (`filled_by_choice`), leave out what
  was already chosen (`other_than`) or keep only the rows the action can work on (`having`, `proposable`). Nothing to
  choose from: an optional field is skipped, a required one says so.
- **Models** (2026-12-24): `models_search` asks only for the words to look for; the downloads card names each model being fetched.
- **Cards** (`views.py`): one view per tool that returns data without a `display` block, so no answer shows keys, codes or
  raw dates; `render.py` is what is left for the others.
- **API address**: `TELEGRAM_API_URL` (infrastructure, empty = the official one), for a self-hosted Bot API server and
  for the bench.
- **Whole-bot test**: `tools/cloud_test/fake_telegram.py` is a Bot API with Telegram's own limits (HTML, 4096 characters,
  64 bytes per button, «not modified»); `python tools/cloud_test.py flows telegram` opens every door, area and action
  (TESTING.md).

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign`)**: a notification whose payload has `files` (Archive blobs) sends them as photos or documents under the message (`actions.send_files`, the same used for tool results).

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.3)**: «New reminder» and «New task» write in the owner's calendar through Chronos (`/api/agenda/calendar/reminder`), so they show on the site too and are told at their time.

**2026-12-23** (dossier `docs/work/2026-12-23-typed-numbers`): a number typed in a field is read as a person writes it («82,5», «1.250», «1.250,50 €») with `hestia_common.typed_numbers`.

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): the first tap on «Confirm» takes the action (`store.take_flow`, mode `running`), a second one
finds nothing to run, and a result closes only its own action. A final answer Telegram refuses to put in its message waits
the time Telegram asks, else arrives as a new one. `<br>` becomes a new line, code is left as written. A question asked
while reading a file arrives like in any other turn. `session_store` writes whole files, one thread at a time.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): the button beside the message box opens Hestia (its call was wrong and it was never set). At startup the bot takes again the queued messages that a stopped run left half way. Buttons of an older card never act on the action open now; «Cancel» of a rename gives the next text back to the chat; a result written in the navigation card is not deleted by the next one; the detail of a waiting notification shows its formatted text, its question and its form; long messages are split without cutting a tag; a month in words without the year is the next one; an import writes nothing when the copy of before could not be made; a multi-message notification is withdrawn whole; the bot works with eight threads. Which files are readable is decided by `hestia_common.file_kinds`, the same list as Oracle: also `audio/x-m4a`, `.md` without a type, CSV declared as Excel, code files. the standalone compose of the module builds again (from the repository: the shared code lives outside its folder). The answer about a file is followed again when its stream breaks, like a typed one. The alert to turn off or on again and the commitment to close are chosen from their list; an alert that is off is offered to turn it on. Turning off an alert no longer says that it cannot be undone.

**2026-12-24** (dossier `docs/work/2026-12-24-nothing-lost`): whatever the owner sends gets an answer (`services/shared_things.py`): position, place, contact, sticker, poll and dice become a sentence of the owner and go to the chat, a GIF goes like a video, what a bot cannot read (stories, games…) gets a line that says so. An update the library cannot read no longer stops the bot (`core.Bot.get_updates`).

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

The list of the assistant's planned things counts the repetitions of an entry (`times`) now that Chronos answers one row per entry.

**«Connect me»** (2026-12-24, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`): written in the chat (words `telegram.connect`), `/connect`, from the menu, or the link `t.me/<bot>?start=connect` of the app → WebUI `admin/connect` opens the way from outside home; the answer has «Open the app» with the signed address, and the app gets it by push too. `GET /api/access` → {stopped, bot}.

### The day in one tap (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
«Today» is the path of the day: under it a button per thing still to do (`day_step`). The look at the past week says what was done, never what was not.

**2026-12-25** (dossier `docs/work/2026-12-25-from-zero-and-power-cut`): Conversations and buttons state are written with `safe_file` (whole after a power cut).

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute»: `ui.reason(answer)` gives the sentence of a failed call (from `problem` or from the module), `ui.error` no longer adds «try again» by itself.

**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`): supplements are taken by group with one button («Taken» on the notice and in «Nutrition»); the guided questions of `food_supplement` ask the moments and the group, those of `food_diet` the target weight and the intolerances.

## Computers (2027-01-01)

The code that links a computer says where to write it: the page `/link` of the site, on that computer (dossier `docs/work/2027-01-01-everything-from-the-page`).
