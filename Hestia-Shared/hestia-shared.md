# Hestia-Shared 📦

**Role:** Shared Runtime Library
**Type:** Python library package (not a deployable service)

---

## Responsibility

Provides cross-cutting utilities consumed by all Hestia services:
- `logging_utils.py` — Uniform service logging setup, log event helpers, and in-memory ring buffer for runtime inspection.
- `startup_utils.py` — Generic Hub readiness wait and dependency-check helpers; `widen_threadpool(app)` gives a FastAPI
  service 200 server threads (Oracle, Hub) so calls that wait long never leave pages and chat without a thread.
- `task_lifecycle.py` — Background thread lifecycle management utilities.
- `i18n.py` — `t`/`tr` and `localize(payload)` (people texts of a payload in the owner's language; strings under
  `KEEP_KEYS` and codes such as enum values stay: only text keys and labels are translated; lists and objects under them are walked unless the key is in `DATA_KEYS`; tags always stripped).
- `env_keys.py` — `reload(path, prefix)`: a module re-reads the `prefix*` lines of its own `.env` into `os.environ`
  (values never logged nor returned) and gets the names back. Oracle (`ORACLE_KEY_`) and Echo (`ECHO_KEY_`) use it
  at startup and in `…/setup/reload-keys`, so a key saved by the guided setup works without re-creating the container.

---

## Usage

Installed as an editable package in each service container or virtual environment:

```bash
pip install -e /path/to/Hestia-Shared
```

Or referenced directly via `PYTHONPATH` in Docker Compose volumes.

---

## Assistant agenda client (`hestia_common.agenda_client`)

Modules plan their work in Hestia's own agenda (Chronos `/api/agenda*`, via Hub) instead of hardcoding times:

```python
from hestia_common.agenda_client import AgendaClient, job_rule, daily_window

agenda = AgendaClient("hecate")                      # owner = module name
agenda.register_async(lambda: [                       # retry until Chronos answers, re-assert hourly
    job_rule("hecate.mail_watch", "Controlla le email nuove", service="hecate",
             path="/api/gateway/mail/watch/run", recurrence="FREQ=MINUTELY;INTERVAL=15"),
    daily_window("athena.consolidation", "Athena: consolidamento", 3, 5),
])
agenda.is_open("athena.consolidation", fallback=lambda: 3 <= now.hour < 5)   # window gate
agenda.should_self_run("hecate.mail_watch", 900)     # job fallback guard (Chronos down / missing / stale)
agenda.retire(["scout.email_cycle"])                 # cancel own default rules no longer declared (POST /api/agenda/retire)
agenda.plan("metis.train.42", "Training", start_at, action={...})            # one-off task
agenda.show(key, title, start_at); agenda.done(key); agenda.cancel(key)     # informational events
agenda.plan(key, title, start_at, parent="user:abc")  # linked: parent cancelled → this cancelled
agenda.fail(key, "tests red")                         # work failed → item failed, parent marked
agenda.link(key, parent)                              # (re)link later; parent=None unlinks
agenda.agenda(days=7, owner=None)                    # see every module's plans
```

Wizard templates (what the user can create for your module from the WebUI calendar):

```python
from hestia_common.agenda_client import template
agenda.register_async(rules, templates=lambda: [template(
    "recheck", "Ricontrolla un servizio", service="argus", path="/api/argus/recheck/{service}",
    type="task", types=["task", "job"], icon="refresh",
    fields={"service": {"type": "string", "label": "Servizio", "in": "path"}}, required=["service"],
    title="Ricontrolla {service}")])
```
Registered today: Athena (rifletti su un tema), Argus (ricontrolla un servizio),
Hephaestus (sviluppo programmato).

Rules are idempotent by `key`; edits made by the user (`user_modified`) are never overwritten. A paused or
cancelled rule is a user decision: `is_open` → closed, `should_self_run` → False. Every call fails soft.
`retire(keys)` cancels only rules the module itself created (user items stay; marked `params.retired_by_module`).

## Daily recap piece (`hestia_common.recap`)
  `handled` = what the assistant did by itself (recap and «Today»); `private` = never in the title sentence of «Today».

A module with something to say about the user's day serves one piece (contract: `docs/work/2026-10-20-daily-recap/SPEC.md` §3.2):

```python
from hestia_common import recap
app.include_router(recap.recap_router("hercules", lambda day, nxt: recap.piece(
    "hercules", "Allenamento", icon="dumbbell", emoji="🏋️", order=30,
    done=[recap.item("Push day: 5 esercizi, 18 serie")], next=[...], note="")))
capabilities = {**recap.capabilities(), ...}       # recap_endpoint → /api/module/recap
```

**The path of the day and the living cards** (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`): `hestia_common.day_steps` (`day_router`, `step`, `call`, `capabilities`) for what a module has to do
on a day, `hestia_common.tiles` (`tile`, `ring`, `fill`, `dots`) for its card on the home (`page(..., tile={"source": ..., "rank": 20})`). The docstrings hold the contract.

`GET /api/module/recap?day=&next=` → the piece, or `{module, empty: true}` when there are no lines (also when the
builder raises: logged, never a 500; bad date → 400). Pass `today=lambda: svc.today()` so the default day is the module's
local day, not the container's. Plain facts only, never an LLM call; Athena writes the text.
`job_rule(..., flex={"earliest": "20:00", "latest": "23:30"})` makes a recurring job fire around the user's events.
`job_rule(..., tells=tells("When a budget reaches {plutus.alerts.threshold}%, I tell you at {time}.", on="plutus.alerts.enabled", page="plutus:budget"))`:
the rule speaks to the owner and becomes a sentence of «Notices and planned things» (Chronos). Parts between braces: `{days}` `{time}` `{until}`
or a setting's key; `on` = the setting that switches it. `notice_rule(key, title, tells(…))` for what has no hour. The sentence goes in the
catalog by hand. `SettingsClient.catalog()` = every setting with its value, for a page that shows other modules' settings.
`piece(..., actions=[{label, command}|{label, service, path, method?, body?}])` (max 2) adds buttons under the recap
message, even on an empty piece; Athena puts them in the Hermes event (e.g. Hygieia «Tell me about your day»).

## Module skeleton (`hestia_common.module_kit`)

The common skeleton of the W5 modules (Hera, Kairos, Demeter, Lares, Calliope, Apollo, Aphrodite), so each one holds
only its own domain code. `ModuleKit(name, port=, api=, domain=, title=, store=, when_to_use=, manual=, tags=)` builds
the FastAPI app (pages of home only: `web_origin`, `/health` with mirror state, `/api/logs` and the log level, errors: `Invalid` → 422, `NotFound` → 404,
`StoreUnavailable` → 503), the Hub client `kit.hub` (`ok`/`call` through `/route`, `notify(event)` = Hermes ingest,
`llm(prompt, use_case=)` = Oracle `/api/llm/chat`, None on failure), the Archive mirror `kit.store`
(`Store`: LWW rows by cursor, `items/data/upsert/delete`, epoch reset), `kit.settings` (Themis) and `kit.caps`.
The registration sends `when_to_use`, `manual` and `title` in `capabilities`: in Oracle's operating mode `agents`
they are the module's agent (job area, rules, label in the clients).
`kit.tools(list, prefix=)` mounts the MCP router and one REST path per tool (`{api}/tools/<name without prefix>`,
arguments coerced by the schema, errors as `{"error": …}`); `kit.finish()` mounts them **before** the module's own
`{api}/{id}/…` routes (so `tools/done` is never read as an id) plus the settings router. `agenda_rules(fn)`,
`on_warm(fn)` (after the first mirror load), `capabilities(fn)`; startup = Hub registration + keepalive, settings,
agenda rules, warm-up. `kit.webui(icon=, color=, description=, pages=, widgets=, quick_actions=)` declares the
module's WebUI plugin (`PluginClient`: entry `<name>.js`, `api_prefix` = `{api}/`, bundle folder `<NAME>_UI_DIST`,
default `/code/ui/dist`, built from `ui/` in the image), mounts `/api/ui/manifest` + `/ui/…` and adds `ui_manifest`/
`ui_version` to the Hub capabilities; `kit.ui` keeps the client. A module that takes photos or files from the chat adds
`attachment_handlers` with `capabilities(fn)`: `{mime, match, min_hits, path, label}` + `about` (what belongs there, English), `fields`
(what Oracle reads for it), `keep`; its answer may carry `read`, `title`, `undo`, `more` (contract: docs/ARCHITECTURE.md). Tests use `FakeArchive` (store protocol, blobs, recorded Hermes/other calls).

## Device feeds (`hestia_common.feeds`)

Data from the owner's devices, pushed by Hecate to the modules that asked for it (dossier
`2026-10-24-whole-cindy-brainstorm` W4). A module declares `caps.update(feeds.capabilities({"wearable.daily":
"/api/hercules/wearable"}))`; Hecate's `FeedPublisher(HUB).publish(kind, item)` discovers subscribers on the Hub
(cache 60 s; the first publish always reads the registry, also right after boot) and POSTs the item through the Hub → `{delivered, failed}`. Kinds: `wearable.daily`,
`phone.notification`, `phone.state`. A failure is logged `[🔄]`; the next sync or push carries the data again.

## Mail subscriptions client (`hestia_common.mail_client`)

Modules get mail by **push** from Iris, never by polling (one watcher in Hecate → Iris dispatch):

```python
from hestia_common.mail_client import MailClient, mail_rule

mail = MailClient("scout")                           # owner = module name, calls go /route/iris/...
mail.subscribe_async(lambda: [mail_rule(              # retry until Iris answers, re-assert hourly
    "listings", "Annunci immobiliari", path="/api/scout/mail", domain="real_estate",
    senders=["portal.example"], subject_contains=None, labels=None, queries=None)])
mail.refresh()                                       # re-send now (settings behind the rules changed)
mail.subscribe(rules)                                # one synchronous call (full rule set; missing keys removed)
mail.backfill("listings", days=1)                    # "check now": Iris re-delivers matching mail of last days
```

Matching: `senders` = addresses or domains (`b.it` / `@b.it`), `subject_contains` = words, `labels` = Gmail labels;
filled groups AND-ed, values OR-ed; `queries` = Gmail searches evaluated by Hecate. Iris stores each match in
Archive under `domain` (`reference_id = mail:<domain>:<gmail id>`) and calls `POST <path> {owner, key, domain,
count, reference_ids, source}`. The module processes its unevaluated records there **and once at startup** (mail
that arrived while it was down). Fails soft (`[🔄] event=mail_subscribe_failed`).

For the «Email» page a rule may say how its mails are shown: `group` («Money»), `icon`, `color`, `done` = what the module did with them
(«written in the expenses») and `page` = `<module>:<page>` with the result. `group` and `done` are plain English, translated at the edge.

## Module signals (`hestia_common.signals_client`)

First layer of the reflection (`docs/work/2026-10-20-layered-reflection`): each domain module judges its own data
with deterministic rules and publishes short **signals** + **weekly metrics** to Archive `signals-store`; Athena
reads only those (links between areas, then details through `/api/module/context?topic=`).

```python
from hestia_common.signals_client import Signals, signal, metric, signals_rule, iso_week, last_weeks

signals = Signals("hercules", "fitness", evaluate=svc.signals)   # svc.signals() -> (signals, metrics)
signal("stall:bench", "Allenamento: panca ferma da 3 sedute", kind="trend", severity="warning", page="progress")
metric("fitness.sessions", iso_week(day), 3, label="Allenamenti")
signals.changed()     # after a write: debounced re-evaluation in background (push, never poll)
signals.run()         # agenda job POST <api>/signals/run → evaluate + sync
rules.append(signals_rule("hercules", "Allenamento", path="/api/hercules/signals/run", tz=TZ))   # daily 17:30
```

`kind` = trend · streak · anomaly · goal · milestone; `severity` = info · attenzione · alta (ranks the topics).
`key` is stable inside the module (republishing updates the row); `sync` writes only what changed and retracts
signals no longer present; signals expire after `ttl_days` (7). Texts are Italian, short, and name the area
(«Training», «Expenses»), never the module. `SignalReader` (Athena) reads active signals and weekly series.
Fails soft (`[🔄] event=signals_sync_*_failed`).

## Response packets (standard for every client)

Oracle streams NDJSON; every client (Telegram, WebUI, future apps/voice) renders the same packets.
Emitters: `Hestia-Oracle/app/core/services/stream_emitter.py`.

| `type` | Fields | Client rendering |
|---|---|---|
| `status` | `content` | transient progress line (replaced, never kept) |
| `thinking` | `action` (reasoning/tool_call/tool_result), `content`, `tool`, `turn`, `metadata` | collapsible reasoning box |
| `agent` | `event` (start/tool/end), `agent_id`, `module`, `label`, `task`, `model`, `provider`, `tool`, `ok`, `summary`, `ms` | module agent at work (Oracle operating mode `agents`): steps of the reasoning box, a status line on Telegram |
| `token` | `text` | streamed answer |
| `final` | `reply`, `session_id`, `domain` | the answer (exactly once) |
| `notice` | `kind`, `level`, `icon`, `emoji`, `title`, `detail`, `data` | **system message**: visually distinct from chat (icon/pill), filtered by user settings |
| `question` | `question_id`, `header`, `prompt`, `kind`, `options`, `required`, `timeout_sec` | interactive card |
| `needs_input` | `missing_fields` | ask for missing data |
| `signal` | `event`, `content`, `data` | legacy machine event (audit); clients show its `notice` twin instead |

`notice.kind` → `memory.saved · memory.removed · memory.updated · mood.saved · mood.removed · subscription.added|changed|removed ·
action.done · action.failed · action.needs_approval · agenda.planned · forge.task · document.saved · info ·
warning · error`. `level` = `info|success|warning|error`; `icon` = WebUI `hx-icon` name; `emoji` for text
clients. Notices may arrive **after** `final` (background memory) — attach them to the last answer.
Add a kind: one line in `NOTICE_KINDS` (+ `_SIGNAL_TO_NOTICE` if it mirrors a signal); clients need no change.

## Oracle use cases (`hestia_common.oracle_usecases`)

A module that asks Oracle for text declares each kind of task as a **use case** `<module>.<task>` with a suggested
chain (`fast`, `strong`, `code`, `vision`); Marko picks chain, mode (interna/esterna) and thinking for all of them
in the page Models. The module never names a provider or a model (dossier
`docs/work/2026-10-19-oracle-blocks`). People read the label: it names the area («House hunt»), never the module.

```python
from hestia_common.oracle_usecases import usecase, capabilities as llm_capabilities

LLM_USECASES = [usecase("scout.listings", "House hunt · reading the listings", chain="fast",
                        help="Estrae i dati degli annunci dalle mail.")]
payload["capabilities"].update(llm_capabilities(LLM_USECASES))   # Hub registration (re-sent by the keepalive)
# call: POST {HUB}/route/oracle/api/llm/generate  body {"prompt": ..., "use_case": "scout.listings"}
```

## Voice (`hestia_common.voice_client`, `hestia_common.voice_usecases`)

Only Echo calls speech engines (dossier `docs/work/2026-10-20-voice-module`). A module declares its voice uses
(direction `listen` or `voice`, suggested chain) and calls Echo through the Hub; failures return `None` so the caller
keeps its own fallback.

```python
from hestia_common.voice_client import VoiceClient
from hestia_common.voice_usecases import usecase, capabilities as voice_capabilities

VOICE_USECASES = [usecase("telegram.voice_note", "Telegram · vocali", direction="listen")]
payload["capabilities"].update(voice_capabilities(VOICE_USECASES))   # Hub registration
voice = VoiceClient(HUB_API_URL)
heard = voice.transcribe(audio, "audio/ogg", use_case="telegram.voice_note",
                         keep={"kind": "recording", "message_id": "tg:1:2"})      # {text, ...} | None
spoken = voice.speak("Ciao", use_case="telegram.answer", fmt="ogg_opus")      # {audio: bytes, ...} | None
voice.forget(notification_id="…")                                              # drop regenerable audio
```

## Settings client (`hestia_common.settings_client`)

Every tunable knob is a setting declared to **Themis** (never a new env var; env = secrets + infrastructure):

```python
from hestia_common.settings_client import SettingsClient, setting, preset

settings = SettingsClient("argus")
settings.declare([
    setting("argus.poll.interval", "Intervallo controlli", "int", 30, group="Controlli",
            help="Ogni quanti secondi controllo i moduli.", min=5, max=600, unit="s"),   # apply="live" (default)
    setting("argus.workers", "Worker", "int", 2, apply="restart", advanced=True),
    setting("argus.remediate.dry_run", "Solo simulazione", "bool", True,
            depends_on={"key": "argus.remediate.enabled", "equals": True}),
], presets=[preset("calm", "Tranquillo", group="Controlli", values={"argus.poll.interval": 120})])
settings.declare_log_level()                 # standard <module>.log.level (live, replaces LOG_LEVEL)
app.include_router(settings.router())        # GET /api/settings/effective · POST /api/settings/reload
settings.start()                             # in the startup hook: first load + hourly re-assert
settings.get("argus.poll.interval")          # where you used os.getenv
settings.on_change(lambda changed: ...)      # live values changed (also fired on first load)
```

Themis down → defaults + `[🔄]` log, retried in background. `apply="restart"` values loaded at startup stay
effective until restart (Themis shows "riavvio necessario"). `oracle="none"` for safety switches the
assistant must not even propose.
`options_source` (a GET path on the owning module, `{other.key}` placeholders) gives dynamic choices, resolved by
Themis (`/api/settings/key/{key}/options`) so every client gets the same list. `row` + `column` are a table hint:
clients show the settings of a group as a grid (Oracle: use case × fornitore / modello).
`settings.put(key, value)` persists a change the **user** made through the module's own command/UI.

**Personal settings shared by every module** (owner Themis, group «Personal», `settings_client.PERSONAL`):
`themis.personal.week_start` (monday/sunday), `themis.personal.currency`, `themis.personal.places` (Casa, Lavoro,
Palestra…; editor `places`, options from `hecate:/api/gateway/weather/places`) and `themis.personal.birth_date`
(`AAAA-MM-GG`, Chronos turns it into the owner's birthday among the special events). A module never declares its own copy:
`settings.follow_personal()` (or `follow({...})`) sends `follows` on register, Themis answers `shared` and pushes
it again on every change; `settings.get("themis.personal.week_start")` then works like an own key
(`week_start_index()` gives 0 = Monday … 6 = Sunday).

## Identity (`hestia_common.identity`, dossier `docs/work/2026-11-12-identity-and-proactivity`)

Who the assistant is and whose it is: `themis.personal.assistant_name` (default Hestia), `assistant_gender`
(lei/lui), `owner_name`, `owner_call`. A prompt that speaks to the owner is written once with tokens and rendered:

```python
from hestia_common import identity
ident = identity.read(settings.get)            # after settings.follow_personal()
text = identity.render("You are {assistant}, {g:a woman|a man}, a friend of {owner}. {owner_rule}", ident)
```
`{assistant}` name · `{owner}` how to call him (`the person writing to you` while unknown) · `{owner_rule}` one
English sentence (his name, or «ask») · `{g:lei|lui}` gendered words · `{owner_language}` the English name of the
personal language `themis.personal.language` (it/en, default it; `identity.language_code()`,
`language_name()`, dossier `docs/work/2026-11-14-personal-language`): what she writes on her own follows it, the chat
follows the language of the owner's last message. Other braces are untouched, so the template
can be formatted after. The rendered text is English like every text the model reads
(`docs/work/2026-11-12-prompt-for-every-situation`). A module rarely needs this: a text for the owner is asked to Oracle
with `/api/llm/generate {voice: true}` and Oracle adds who speaks. The product and modules stay Hestia.

**Texts people read** (dossier `docs/work/2026-11-16-name-everywhere`): where a fixed text speaks of the assistant as a
person it writes `{assistant}` and `{g:lei|lui}` («Chiedi a {assistant}», «Planned by {assistant}»).
`identity.named(text, ident)` fills only those two (every other brace stays for `str.format`);
`hestia_common.i18n.t` applies it to every text with the identity of `i18n.identity_now()` (the reader registered by
`follow_personal()`; no reader → Hestia, she), and `settings_client.translated` renders labels and help that carry
a token in Italian too. The clients call themselves with the name as well (`docs/work/2026-11-17-client-names`); «Hestia» stays only for releases, installer, file format and technical module names.

## Reminders (`hestia_common.reminders`)

One reminder model for every module; the schedule is a Chronos agenda job, delivery is Hermes.

```python
from hestia_common.reminders import reminder_settings, reminder_event
settings.declare([..., *reminder_settings("hercules", help="…")])   # <m>.reminder.enabled (off) + .max_per_week
hub.call("hermes", "POST", "api/events/ingest", body=reminder_event(
    module="hercules", domain="fitness", key="hercules.reminder", title="Allenamento", text="…",
    actions=[{"id": "skip", "label": "Salta oggi"}], page="training"))
```

The body is a `service.action_required` event on domain `system` (where Hermes' owner subscription listens; the
module domain travels in the payload) with `target: owner`, `replaces: <key>` (one live notification per key) and
`_link` to the module page. Modules send at most one reminder a day and respect `max_per_week`.

Voice: `voice_setting("<m>", default)` declares `<m>.notifications.voice` («Notifications by voice too»; each module picks its
default) and `reminder_event(..., voice=settings.get("<m>.notifiche.voce"))` sets `_voice`: Hermes then adds the
audio made by Echo to the same notification (Telegram voice message, WebUI «Ascolta»). The text never changes.

Question: `reminder_event(..., question={kind, options, allow_other, service, path, method?, body?})` sets
`_question`: the notification asks like the chat card (confirm, single/multiple choice, free text, «Other…») on every
client and the answer reaches `path` as `{...body, answer, answers, client, notification_id}` (dossier `docs/work/2026-10-30-questions-in-notifications`).

Anything written to other people waits for the owner's tap (`docs/MARKO-RULES.md` R10): its `actions` carry a one-time
code in `body`, which clients never see. Example: `Hestia-Iris/app/outbox.py`.

## Plugin client (`hestia_common.plugin_client`) + WebUI SDK (`webui-sdk/`)

`<hxk-icon name size tone>`: same icon names and paths as the WebUI `hx-icon` (checked by `tools/governance/check_icons.py`); `tone` = success · warning · danger · info · accent · muted. Plugins draw no emoji. Added 2026-10-20: `bookmark` (Oracle Memoria page).
Italian catalog 2026-11-18: setup «Memoria» text for several memory models.
Italian catalog 2026-12-25: the words of the page Models (jobs in everyday words, «Servizi collegati», «Aggiungi un modello»).
Italian catalog 2026-11-19: plain notice titles (Development proposal/applied/…, Gmail not connected, Something is not working…) and the button verbs `alt::Start`, `alt::Undo`.
`ModelChoice` (`webui-sdk/src/kit/choice.ts`, 2027-01-01) is the one page of ordered lists and services, for models, memory and voice: a module extends it with its address (`base`) and its `words`; it holds the picker with readable filters, the change in place, the window of a service with key steps, try with the seconds, limits, and the programs found at home.
`hxk-stat` items take `list` (entries shown in a panel under the tiles) or `open` (the plugin's action): a tile that
counts things opens them (2026-11-18). A plain `title` gets the site's one tooltip (WebUI `ui/tooltip.ts`).

A module with a UI ships it inside the module and advertises it to the clients (contract:
`docs/work/2026-10-17-client-plugins/SPEC.md` §4):

```python
from hestia_common.plugin_client import PluginClient, page, widget, quick_action, settings_panel

ui = PluginClient("scout", title="Scout", icon="home", color="amber", dist="/code/ui/dist")
ui.webui(entry="scout.js", api_prefix="/api/ui/",
         pages=[page("houses", "Case", element="scout-listings", icon="home")],
         widgets=[widget("new", "New houses", element="scout-new-widget", sizes=["m", "l"], auto=True)],
         quick_actions=[quick_action("fetch", "Controlla email", "POST", "/api/ui/cycle", icon="refresh")])
app.include_router(ui.router())                       # GET /api/ui/manifest · GET /ui/<client>/<file>
registration["capabilities"].update(ui.capabilities(base_url))   # ui_manifest + ui_version
```

`PluginClient(..., kind="core")` marks a system module (default `domain`).
`page(..., place=…)` says where the page lives in the client's navigation (docs/work/2026-11-27-webui-rethink):
`space` (the owner's spaces, default for domain modules), `agenda`, `assistant` (what the assistant knows and thinks),
`notifications`, `system` (Settings → System, default for core modules). A sub-page (`parent=`) is a tab of its
parent and follows its place.
`page(..., badge={"source": "/api/…", "field": "unread"})` adds a counter next to the navigation entry (GET under
`api_prefix`, a number in `field`).

Validation at declare time: element names `<module>-…`, every path under `api_prefix`, known parents/sizes/param
types. Hub aggregates manifests into `/api/discovery/catalog` (client × type). The browser side is
`Hestia-Shared/webui-sdk/` (`@hestia/webui-sdk`: host API types, `HestiaElement`, shared Lit kit `hxk-*`, build
script) — see its `README.md`. `hxk-field` also takes `type="password"` and `type="email"` (2026-11-06: the Garmin
login form in Dispositivi).
`hxk-icon` names match the WebUI icon set (2026-10-18: `pulse`, `host` added for the core module plugins;
2026-10-19: `wallet`, `upload`, `target`, `mail` for Iris «Email» and Plutus «Expenses»).
Host API (2026-11-12): `host.openSetting(key?)` opens Impostazioni on one central setting (highlighted), or on the
module's own settings; the WebUI draws a gear to the module's settings on every module page, and the kit keeps the
title line clear of it (`.page > :first-child` reads `--head-inset-end`).
SDK helpers (2026-10-29): `plural(n, 'esercizio', 'esercizi')` → «1 esercizio» / «3 esercizi»; a widget calls
`this.markEmpty(true|false)` when it has nothing to show, and the dashboard gives that cell less room. Kit controls
read `--tap` (44px on touch screens) and the page's first line leaves `--head-inset` for the phone menu button.
`hxk-quicklog` chips (2026-10-29; label above hint, its own `.col` style since the kit utilities are not in its shadow root): a 409/422 from the module shows its own reason (e.g. «already marked today»)
instead of a generic «I couldn't mark it».
Since 2026-12-22 a 409 is an info notice with «Cancel» (takes the mark back); keys typed in the menu of a chip (a note with spaces) no longer
press the chip, and the day proposed is the local one, not the one in UTC.

`settings_panels=[settings_panel("backup", "Backup", element="archive-backup-panel", icon="history")]` (2026-10-21)
adds a panel that clients show **inside the module's own settings** (WebUI *Impostazioni → Sistema → <module>*),
below its Themis settings; the element calls only the module's `api_prefix` like any plugin element.

## Connections (`hestia_common.connections`, dossier `docs/work/2026-11-19-unified-connections`)

One contract for every external thing a module needs (an account, a device, a program at home): **who talks to the
service declares its connection**, the WebUI page **Connections** draws all of them with one card
(`<hxk-connections>` of the SDK, also in the guided setup and in Ctrl+K). Same pattern for the local models: `<hxk-models>`
(dossier `docs/work/2026-12-24-any-local-model`), the search and download of any model, in the guided setup, in page Models
(Oracle) and in Voice → Engines (Echo: `use` = `listen` | `voice`); whether a model suits the computer =
`hestia_common.model_fit` (`fit`, `hardware(hub)`); events `pick`, `done`, `dropped`. The page around it says when the lists cannot be read and reads them again by itself. Echo reads `hardware` too, to know at start whether the computer is small (light default voices).

- `Connections(module, prefix, env_file=…)` holds the module's `Connector`s; `PluginClient.webui(...).connections(c)`
  publishes them in the manifest (UI kind `connection`, each with `source = api_prefix + "connections"`), and
  `app.include_router(c.router())` serves `GET {prefix}connections[?place=setup]`, `POST {prefix}connections/{id}`
  (the current step's values), `POST {prefix}connections/{id}/{action}` (`test` → `{result: {ok, detail, facts, at}}`),
  `DELETE {prefix}connections/{id}` and `POST /api/connections/reload-keys`.
- A `Connector` has `id, label, icon, what, group` (`account` · `device` · `home_service`), `keywords` (search),
  `in_setup`, `order`; `state()` → `{state: connected|waiting|not_connected, detail, step, actions}` with `step` =
  `{kind: form|wait, text, fields[{name, label, type, placeholder, value?}], submit, guide?, link?, code?, url?}`;
  `submit`, `action`, `forget`, `test` (default: the state in words), `on_keys`. A refusal is `ConnectError(words)` → 422.
- Where things live: an **address** is a Themis setting (declared with `editor="connection:<module>.<id>"`, so
  Settings shows it with «Edit in Connections»); a typed **secret** is `<MODULE>_KEY_<NAME>`, written by Hephaestus
  (`save_secret(s)` → `POST route/hephaestus/api/setup/connection-secret`) and re-read live (`reload_keys`); a
  **sign-in token** stays in the module's `data/`. `.env` is never edited by hand. `clear_legacy([ENV…])` empties
  old hand-written lines once their value moved into a card (only names Hephaestus lists for that module).
- `AddressConnector` is the ready card for "address + optional key + Test" (ComfyUI, Home Assistant): subclass with
  `address_placeholder`, `key_label`, `key_required`, `key_help`, `guide`, and pass `settings`, `setting_key`,
  `probe(address, key)` and `apply(address, key)`; call `apply_now` on warm.
- Labels, `what`, `guide` are plain English declared at import (translated at the edge); texts built at runtime use `tr`.

## Areas and texts for people (`hestia_common.areas`, 2026-10-29)

People never read module names or text written for the model. `AREAS` (Giornata, Allenamento, Spese, Casa…, with
`icon` for web clients and `emoji` for Telegram) and `SERVICE_AREAS` (2026-10-30: «Mood», module `psyche`) are the single list Telegram's menus, the
WebUI «Commands» page and «Discover» share. `area_of(tool, module)` = the tool's `telegram_group` when it names an area
(or an alias), else the module's area, else «Other». `for_people(tool)` = the tool's own `summary`
(`MCPTool(..., summary="Che tempo fa.")`, sent in `tools/list` and in the Hub catalog) or, when missing, the first
sentence of its description without parentheses and ALL-CAPS model notes. `module_label(name)` = what people call a
module («scout» → «Houses»), for texts such as agenda titles («Ricontrolla Immobili»).

## Translations for people (`hestia_common.i18n`, dossier `docs/work/2026-11-14-english-backend`)

What the model reads is English in the code (tool and field descriptions, `response_prompt`, prompts, module
`manual`). What a person reads about a tool comes from `hestia_common/locales/<lang>/tools.json`
(`{tool: {summary, params: {field: help}}}`, Italian and English; other languages fall back to English, then Italian).
`i18n.language(settings.get)` = the owner's language code from `themis.personal.language` (after
`settings.follow_personal()`), `i18n.tool_summary(name, lang)`, `i18n.param_help(name, field, lang)`,
`i18n.catalog(name, lang)` for other catalogs. `areas.for_people(tool, lang=…)` reads the tool's own `summary`,
then the catalog, then the first sentence of the description. A new tool adds its people texts to the catalog;
a model text that a person will read (a proposal, a name) asks the model to write in
`identity.LANGUAGES[i18n.language(settings.get)]`.

Fixed texts: `from hestia_common.i18n import t as tr` and `tr("English text")` / `tr("Today — {0}", day)`. The
English source is the key of `locales/<lang>/messages.json` (today only `it`); a missing language or text shows the
English source. Context tags (`pl::`, `f::`, `abbr::`…) split one English word into two Italian ones and are
stripped by `i18n.bare`. `i18n.localize(payload)` translates every catalog key in a JSON payload (not under
`KEEP_KEYS`): only under text keys and labels: a
code that happens to be an English word (`today`, `system`) must reach the client as it is, and the client translates its
label. `i18n.t_once(text)` translates a text that may already be in the owner's language. Labels declared at import (manifests, capabilities, agenda rules, areas) are plain English and are
translated there, at the edge. `i18n.month_name` / `weekday_name` give date words; `display.money` follows the
language. `SettingsClient.follow_personal()` registers the language reader of the process
(`i18n.use`); `i18n.current()` is the code. A module-level constant is translated where it is used
(`tr(CONST)`), never at import.

Settings: `settings_client.translated(definition, lang)` returns a setting definition with `label`, `help`,
`group`, `unit` and option labels in `lang` (keys and values never change); Themis applies it to everything it
serves (`/api/settings`, presets, options), so WebUI and Telegram show settings in the owner's language. Tool titles
shown by MCP/«Commands» go through `tr` too, and `areas.for_people` translates a tool's own `summary` with the
process language when no `lang` is given. Every module that shows fixed texts calls `settings.follow_personal()` (`ModuleKit` does it for its modules).
Technical strings (SQL, HTTP headers, document style names) and text for the model never go through `tr`.

## Encryption (`hestia_common.crypto`)

One format for every encrypted file Hestia writes (backup, later export files): passphrase → scrypt (N=2^16) →
AES-256-GCM in 1 MB chunks, header `HESTIA-ENC1` + salt + KDF params + nonce prefix; chunk counter in the nonce and
last-chunk flag in the authenticated data, so truncation, reordering and tampering fail with `DecryptError`.
`encrypt_stream(src, dst, passphrase)` / `decrypt_stream(...)` (file objects, constant memory),
`encrypt_bytes` / `decrypt_bytes`, `is_encrypted(head)`. Needs `cryptography`. A lost passphrase means the file
cannot be opened: nobody stores it except the user (`.env` + password manager).

## Tools: MCP client (`hestia_common.mcp_client`) + call rules (`hestia_common.tool_call`)

Every client reaches tools only through Hestia-MCP `/mcp` (through Hub):

```python
from hestia_common.mcp_client import MCPClient, as_command
mcp = MCPClient(HUB_API_URL, client="telegram")         # oracle | telegram | webui …
tools = mcp.list_tools()                                 # MCP tools; Hestia details in tool["_meta"]["hestia"]
cmd = as_command(tools[0])                               # old command shape (service, method, path, telegram_*…)
ok, payload = mcp.call("forge_tasks", {"limit": 5}, session_id=sid, notify_target=chat_id,
                       origin_client="webui")             # origin_client → X-Hestia-Client towards the module
```

`tool_call.build_request(tool, args, ctx)` is the one implementation of how a tool becomes a Hub request (path
`$x`/`{x}`, templates `$session_id` · `$chat_id`/`$owner` · `$arg.x`, the rest to query or JSON body; `ctx.access`
→ `X-Hestia-Access`, the access name of an external AI; a POST/PUT/PATCH with no arguments sends the body `{}`,
never none, so an endpoint with a body model does not answer 422);
`tool_call.resolve` / `template_vars` / `is_write` are the pieces. Hestia-MCP uses it; Telegram reuses `resolve`
for `arg_picker` sources (data reads declared by a tool). `is_write`: a POST/PUT/PATCH/DELETE tool writes unless
its name reads like a lookup (`search`, `list`, `query`, `status`, `stats`, `show`, `suggest`): a read gets
`readOnlyHint` and no «Done» in the chat.

## Display blocks (`hestia_common.display`)
Optional card next to a tool's data, so Telegram shows the result without the model (docs/work/2026-10-23-telegram-from-scratch §6).
```python
from hestia_common.display import action, display, item, money
return {**data, "display": display("Spese · ottobre", lines=[f"Speso {money(812.4)}"],
                                   items=[item("Spesa", [money(320)], tone="warning")],
                                   actions=[action("Aggiungi spesa", "finance_add", style="primary")])}
```
`item(title, meta, url=, tone=)`, `action(label, tool, args, style=)` (≤ 6 drawn, missing args are asked),
`display(title, subtitle=, lines=, items=, actions=, footer=, tone=, image=, images=, files=)`, `strip(payload)` (used by
Hestia-MCP for non-Telegram clients), `money(value)` → «1.234,50 €». Plain Italian, no emoji, no ids, existing tool
names only. Contract: swagger `DisplayBlock`. `file(blob_id, name, mime)` (≤ 10 in `files`): a file kept in Archive
blobs (a generated document, an image); Telegram fetches it through Hub (`archive api/blobs/{id}/base64`) and sends
it under the card, as a photo when the mime is `image/*`, otherwise as a document (W5).

## Shaped outputs (`hestia_common.compact_output`, dossier `docs/work/2026-11-17-compact-outputs`)
Every output that goes back into a model (tool results in Oracle, Forge tests and searches, module agents) is shaped
by one function, deterministic, no model:
```python
from hestia_common.compact_output import shape, shape_text
s = shape(payload_or_text, max_chars)   # Shaped(text, cut, full, total_items)
```
JSON: empty values out (False/0 stay), a list of ≥ 3 same-shaped objects → `{"columns", "rows"}`, compact separators;
over `max_chars` the longest lists keep the most items that fit, error items first, with `"more": "showing N of M"`.
Text/logs: repeated lines → `line  [×N]`; over the budget head + error lines + tail. `full` = the whole output without
loss (Oracle keeps it for `result_more`). `max_chars ≤ 0` = only the lossless shaping. Callers pass a budget derived from the
window of the model that answers, read from its provider (Oracle: 4 % of it); there is no setting for it.

## Presence client (`hestia_common.presence_client`)

Assistant activity state kept by Chronos (see `Hestia-Chronos/hestia-chronos.md`). Report facts, ask effects —
never test a state name.

```python
presence = PresenceClient("hephaestus")
presence.ping("telegram", "command")                 # user interaction (debounced 60 s, background)
presence.effect("work.heavy")                         # allow | local | defer
presence.allows("work.heavy", "allow", "local")
with presence.activity("forge.task", label="Forge", load="heavy", resource="claude_quota"): ...
presence.signal("resource.claude_quota_left", 12, ttl_seconds=3600)
presence.context_line()                               # one line for a model's context
```

Effects include `chat.reply` (`live` | `queued`: Oracle offline, chat clients queue messages; fallback `live`).
State cached 15 s; Chronos down → `[🔄]` log and `FALLBACK_EFFECTS` (everything allowed, every notification
delivered), so each module still follows only its own agenda windows.

## Export and import (`hestia_common.transfer`)

One contract for «Export and import» (dossier `docs/work/2026-10-20-import-export`): a module lists *sections* of its
own data; the client (WebUI Impostazioni → Esporta e importa, `tools/hestia_transfer.py`) builds one `.hestia` file and
imports it elsewhere with a mode — `append` (Aggiungi: new only), `merge` (Unisci, default: new + newer `updated_at`),
`replace` (Sostituisci: the file wins, target-only records deleted, never for a partial section). Every import can be a
dry run (the preview).

```python
from hestia_common.transfer import StoreSection, Section, Transfer

transfer = Transfer("hercules", hub, sections=[
    StoreSection("exercises", "Esercizi", store, ["exercise"], icon="dumbbell"),
    StoreSection("sessions", "Sessioni", store, ["session", "set"], item_kinds=["session"],   # sets travel with
                 depends_on=["exercises", "plans"]),                                          # pulled when named
    StoreSection("photos", "Foto", store, ["photo"], file_fields=["original", "medium", "thumb"]),  # Archive blobs
])
app.include_router(transfer.router())       # /api/transfer/describe|items|export|import|files
caps.update(transfer.capabilities())        # Hub registration: capabilities.transfer
```

- `StoreSection` covers the module stores (`hercules-store` & co.); other data subclasses `Section`
  (`records`, `write`, `title`/`subtitle`, optional `check`, `same`, `refs`, `migrate`) — see Scout (listings),
  Oracle (memories), Chronos (agenda), Themis (settings, `sections=lambda: …` built per call).
- Never secrets, tokens, logs or runtime state: a section lists only what the user made. Settings travel only
  through Themis. Files only with `include_files` (or the section chosen by hand). Without files a section made of
  photos is left out, one whose records say something anyway (`optional_files=True`: diary, products) leaves without its
  pictures, and the import clears the references to files that are not there. `restore_point: true` = every record,
  no file: the copy taken before an import, valid on the same Hestia. `POST /api/transfer/files` stores a
  blob of the module and the import rewrites the ids (`files_map`).
- Versioning: file `format` and a `schema` per section; newer than this Hestia → refused with «aggiorna Hestia».

## Coach contract (`hestia_common.coach`)

A domain module becomes a coach of the weekly plan (Chronos) with the Hub tag `coach` and one router:
`CoachRouter(module, domain, label, needs=, fit=, placed=, review=).router` serves `GET /api/coach/needs?start=&end=`
(`{module, domain, label, state, needs, refused}`), `POST /api/coach/fit`, `POST /api/coach/placed`,
`GET /api/coach/review`. `need(id, title, **fields)` / `validate_need` give the canonical need (kind
block/slot/target, count still to do, per week|day, minutes/min_minutes, days, fixed_dates, time_of_day,
not_before/not_after, min_gap_days, not_same_day, with{tag, relation}, tags, priority must|should|could, reason,
link, value/unit/progress); unknown fields are refused. `CoachClient(module).done(need_id, at)` / `.skipped(...)` /
`.changed()` push events to `POST /route/chronos/api/agenda/coach/report` (fails soft, `[🔄] event=coach_report_failed`).
`week_bounds(day, week_start)` → `[start, end)`. Dossier `docs/work/2026-10-20-coach-of-every-kind`.

## Weather client (`hestia_common.weather_client`)

`WeatherClient(hub_api_url).now(place)`, `.forecast(place, date_from, date_to, hourly=False)`, `.at([{id, place, at}])`
call Hecate through Hub (`/api/gateway/weather/*`); `is_rainy(day_or_hour)` and `day_summary(day)` give one shared
reading. Failures answer `{status: "unavailable"}`; never raises. Place = saved place name/id, a city, or empty = Casa.

## Downloads (`hestia_common.downloads`, dossier `docs/work/2026-10-30-one-click-setup` §4.3)

`files(id, what, [{url, dest, size}])` (2026-12-24): several files as one download, one progress; whole files are kept.

Each module downloads its own things; `Downloads(module, state_path, hub, page)` gives them one job format and one
door. `file(id, what, url, dest, size_hint, sha256)` = built-in source `http` (resumes from `dest.part` with HTTP
Range, checks free disk **before** starting — «Servono X GB, ne hai Y…» —, optional sha256, rename when complete);
`source(name, run, remove)` adds a custom source (`run(job)` reports `job.progress(done, size)`, which raises
`Stopped` on pause/cancel; `DownloadError(msg, final=True)` = no retry). One worker per module; 3 retries
(2/4/8 s, `[🔄] event=download_retry`). Job `{id, what, source, module, size, done, speed, eta_s, state, error}`,
states `queued · running · paused · fatto · errore`; jobs persist in `state_path` (a running one comes back
paused). `wait(id)` blocks a caller that needs the file now. `add(…, again=True)`: what a finished job downloaded is gone (a model deleted by hand), so it starts over. Router `GET /api/downloads`, `POST
/api/downloads/{id}/{pause|resume|retry|cancel|remove}`; `capabilities()` → `downloads` (the WebUI page finds the
modules by it). A failure, or a finished download over 200 MB, goes to Notifiche through Hermes. Used by Oracle
(source `ollama`) and Echo (`http`, `whisper`).

## Constraints

- No domain logic — pure library code.
- No service registration or Hub contracts.
- No runtime dependencies beyond Python stdlib + common third-party packages.

## Wave 1 helpers (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`)
- `hestia_common.file_kinds`: `mime_of(name, declared)` = the type to treat a file as (the extension decides when the declared one says too little), `readable(mime)` = the assistant can read it. One list for chat, Documents page and Telegram.
- `hestia_common.product_page`: `read(html, url)` = what the page of a shop declares (name, brand, colour, material, price, pictures, visible text), `is_public(url)` = an address of the internet, never of the home network. Used by Atlas and Wardrobe.
- `hxk-dialog` (webui-sdk) is the one window of the site: on the phone it covers the whole screen and closes with a pull down. The wardrobe's first page shows the outfits of an item in it.
- `hestia_common.prices`: what a thing cost over time (`clean_prices`, `add_price`: it grows only when price or shop change) and where it is sold (`clean_links`,
  `is_link`), the same rows in every module that keeps things bought; the pages draw them with `bought()` of the SDK.
- `hestia_common.typed_numbers.typed_number(text)`: a number as a person writes it («82,5», «350.000 €», «1.250,50») → float, `None`
  when it is not one. Use it for every typed number; values from the model keep the dot as decimal.
- `hestia_common.errors.why(exc)`: what an answer may say about an exception. An error raised on purpose (our own classes,
  `ValueError`, `RuntimeError`, `HTTPException`…, a wrong pydantic field) keeps its message; one of a library says only its
  kind (`ConnectionError`), the whole text goes in the log. The MCP tools and `signals_client` already answer with it.
- `hestia_common.redact` (Cindy 19): `redact(text)` / `redact_obj(obj)` replace secrets and personal data (keys,
  tokens, passwords in assignments and URLs, emails, phone numbers, IBAN, card numbers, chat ids, home paths, private
  IPs) with `[segreto]`, `[email]`, … before text leaves the house (Argus → Oracle, Forge task prompts).
- `hestia_common.origin` (Cindy 6): `X-Hestia-Origin: <kind>[:<ref>]` + `X-Hestia-Origin-Label`; `headers()`,
  `parse(headers, client)` (no header: user client = `user`, else `autonomous`), `prompt_line`, `blocks_write`
  (autonomo: only proposals/notifications/questions; routine: no deletes). `MCPClient.call(origin=…)` puts it in
  `hestia.origin`; `tool_call.build_request` turns `ctx["origin"]` into the header.
- `hestia_common.ui_blocks` (Cindy 9): ```` ```hestia-ui ```` blocks in answers (card, stat, table, list, chart,
  checklist, button; tones primary/success/warning/danger/info); `segments`, `to_text` (plain text for Telegram),
  `buttons`.
- `hestia_common.mcp_helpers.undo(tool, label="Annulla", **args)` (Cindy 13): what a write tool puts in its result as
  `"undo"`, so clients can show «Cancel» under «I did it».
- `create_mcp_router` / `mount_missing_rest_routes` (2026-11-27, dossier `docs/work/2026-11-27-core-modules-review`):
  a sync tool handler runs in a worker thread and an `async def` one is awaited, never on the event loop (before, one
  slow tool froze the whole service and its health check).
- `reminders.reminder_settings` / `voice_setting` declare plain English labels and help (translated by Themis).

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge. `display.money` and the SDK `locale()` / `plural` follow the language; `areas` accepts English and Italian area names.

**2026-11-16 (LLM bus, dossier `docs/work/2026-11-16-bus-llm`)**: Italian text of the new Oracle setting `oracle.bus.local_workers` added to `locales/it/messages.json`. No library change: modules keep calling `/api/llm/generate`; Oracle queues local model calls and an `X-Hestia-Origin` of level `user` gives the call the owner's priority.

**2026-11-18 (problems of the real test, dossier `docs/work/2026-11-18-real-test-problems`)**: Italian texts of the Development and Deliveries pages, the chat waiting list, «Add now» (site and Telegram) and the «/» commands added to `locales/it/messages.json`. No library change.

**2026-11-27 (Scout house-hunt review, dossier `docs/work/2026-11-27-scout-house-hunt-review`)**: `locales/*/words.json`
lists `scout.status.*` and `scout.page.sold` narrowed (no bare «sold»-like words that appear in every description or
page menu); `locales/*/tools.json` summaries of the Scout tools rewritten (Italian added, no module names), with the
help of the new flat `scout.search` parameters. No library change.

**2026-11-27 (core review §4, dossier `docs/work/2026-11-27-core-modules-review`)**: `locales/it/messages.json` gets
the texts of the notice for a queued chat message never answered («Message not answered») and the «was €{0}» of a
listing whose price fell. No library change.

**2026-11-27 (v1.1 of the same dossier)**: tool `scout.search` renamed `scout_search` in `locales/*/tools.json` and in the
`mcp_helpers` docstring example; Italian texts of the Scout retry settings and agenda title in `locales/it/messages.json`.
No library change.

**2026-11-27 (installer busy ports, dossier `docs/work/2026-10-30-one-click-setup` v2.26)**: Italian texts of the new installer messages (a busy port named with its holder, «another Hestia is on, stop it?») added to `locales/it/installer.tsv`. No library change.

**2026-11-27 (installer download progress, same dossier v2.27)**: Italian of «ready» / «not downloaded» added to `locales/it/installer.tsv`. No library change.

**2026-12-24 (address for the other devices, same dossier v2.38)**: Italian of «From another device at home: {0}» and of the space needed to update (v2.40) added to `locales/it/installer.tsv`. No library change.

**2026-11-27 (Google with one button, dossier `docs/work/2026-10-30-one-click-setup` v2.30)**: Italian of «Use your own Google app» and the «app not verified» hint added to `locales/it/messages.json`. No library change.

### WebUI SDK: page header and empty state (2026-11-28)

`hxk-page-head` and `hxk-empty` join the kit (README of `webui-sdk`); both send `hxk-ask`, which `HestiaElement` turns into `host.assistant(...)` with the page as context. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

WebUI SDK `moduleLabel(id)` (2026-11-28, `docs/work/2026-11-28-page-by-page-review`): people's name of a module in the owner's language, mirror of `hestia_common.areas.MODULE_LABELS`; plugin pages use it wherever a `service`/`owner`/`module` field is shown. Italian catalog (2026-11-28 group 3a): agenda labels say «attività» instead of «job»; `tag::` texts for the Self care diary tags. Group 3b: Italian for the development states shown in the agenda («pronto da rivedere», «in verifica»…). Group 2 (2026-12-14): Settings chapters («Capitoli», «Vai a», «I tuoi spazi»).

### Search providers (`hestia_common.search`, 2026-11-28)

What a module gives to the WebUI «Search everything» box (dossier `docs/work/2026-11-27-webui-rethink` piece 3).
`plugin_client.search(id, label, path, icon=, order=)` declares the provider (contribution type `search`, path under
the `api_prefix`; `webui(searches=[...])`); `ModuleKit.search(label, rows=, title=, link=, hint=, icon=, more=)`
declares it and adds the route `GET <api>/search/<id>` in one call (before `kit.webui`). The answer is
`search.results(q, rows, title=, link=, hint=, icon=, more=, limit=)` → `{items: [{title, hint, icon, link}]}`:
every word of the query must appear (case and accents ignored), titles that start with the query first, at most 20.
`link` is a page of the module («person/12») or `chat:<session_id>`. Providers today: conversations, memory and
shared files (Oracle), people, deadlines, documents, workouts, expenses, clothes, email.

### Page events (`host.event`, 2026-11-28)

`HestiaHost.event?(kind, data)` joins the SDK types (`PageEventKind`: `mood_logged`, `workout_done`, `deadline_done`, `budget_over`, `item_added`, or any string). A page calls it after an action succeeded; the WebUI maps it with fixed rules to a mascot reaction (unknown kinds are ignored). Dossier `docs/work/2026-11-27-webui-rethink` piece 4.

`changed` (2026-12-22) is not a reaction: it says that the module's data changed without a call of the page (a job finished), and the
site reads again what it shows of that module.

### Plain errors in the plugin (2026-11-28)

The plugin decides «offline» / «not available» on `r.status` (the host now gives `r.error` as a sentence for people, not a code). Dossier `docs/work/2026-11-28-real-test-webui-fixes`.

**2026-12-14 (settings cleanup step 1, `docs/work/2026-12-14-settings-cleanup`)**: `settings_client.setting(...,
ends=(low, high))` gives a float the words of its slider ends; `editor="date"` asks clients for a date picker
(`themis.personal.birth_date`); `translated()` also translates `ends` and keeps the untranslated declared unit as
`unit_id` (clients convert durations with it). `reminders.reminder_settings` gives «Most reminders per week» a help
line. Italian catalog: the settings texts rewritten without module names, the English leftovers (addresses, Gmail
instant notices, WebUI settings) and the new Personal chapters. New gate `tools/governance/check_settings_texts.py`.

**2026-12-14 (settings cleanup step 2)**: `settings_client.setting(..., technical=True)` marks a developer knob
(implies `advanced`): clients keep it off the Settings page and list it in Technical settings; `declare_log_level()`
is technical. The reminder settings of `hestia_common.reminders` are shown by the WebUI as one table in Personal.
Italian catalog: Technical settings, the reminders table, «connect it first» for empty live lists, the site voice
uses («Sito · dettatura»…), «Calendario principale», the phone's Wi-Fi choice.

**2026-12-14 (settings cleanup step 3)**: Italian catalog for the System activity chapters («Cervello e modelli»…), the repair choice («Dimmelo e basta / Ripara chiedendomelo / Ripara da sola»), the presets (Discreta/Normale/Intraprendente, Tranquillo/Normale/Vigile, Risparmio/Equilibrato/Il meglio) and the Modules and Home counts.

**2026-12-22 (Hestia inside Claude ready to test, dossier `docs/work/2026-10-30-hestia-in-claude` v2.2)**: Italian texts of the install lines on the *Accessi AI* card added to `locales/it/messages.json` (the old single «Install (Claude Code terminal)» line removed). No library change.

**2026-12-22 (dossier `docs/work/2026-12-22-connections-review`)**: `connections.send_keys(module, {env: value})` is the only way a module saves a key; `clean_key` drops «Bearer »; `Connections(env_file, legacy=)` and `env_keys.reload` make the file win over the container's variables at start (empty line = removed); `AddressConnector` asks again an answer older than 60 s. In the kit, `hxk-connections` confirms every `danger` action and keeps what was typed when a form is refused (never passwords or codes).

**2026-12-22 (own Google app only, dossier `docs/work/2026-10-30-one-click-setup` v2.31)**: the two Italian texts of the built-in Google app removed from `locales/it/messages.json`. No library change.

### Characters on the site (2026-12-22)

`locales/{it,en}/tools.json`: `look_characters` replaces `look_pet` and `look_pets`, `look_choice` takes `assistant` and `pet`, `look_generate` takes `profile`. `hestia_common.stage` = the grammar of the orders (`WHO ACT [WHERE]`: `clean_stage`, `parse`, `grammar`), one for Oracle (chat) and Aphrodite (director). `STICKERS` + `stickers` = the same orders as a picture, for a client without a page (Telegram). Dossier `docs/work/2026-12-22-mascot-game`. The Italian of the pet's menu and pace and of the help of «Image model» is in `locales/it/messages.json`.
The names of the ready-made characters are in `locales/it/messages.json` (woman with white hair, Moss, Snow, Drop, Sprout, Ember, Fluff, Mochi, Soot), like those of the animations (surprised, dizzy, sulks…).

### One menu, pages that speak (2026-12-22, dossier `docs/work/2026-12-22-pages-redesign`)

`plugin_client.page(..., inside="")`: the page's label in the side bar of its own space. SDK: `hxk-hero`, `hxk-say`, `talkStyles`, `host.side(sections)` (entries of
the page in the side bar; an entry may be a tick with `checked`, `color`, `run`, a section a small `month`), `host.say`, `host.seat`, `host.box`, `host.here(about, hints)` (what is open on the page: attached to the chat opened there; `hxk-say` says it by itself). `i18n.localize` never translates `brand` and `store`. Token `--surface-float`: opaque surface for what floats. `recap.item(why=, page=)`: the reason and the page of what the assistant did, for its diary. A seat's `data-zoom` makes the figure bigger.

`SettingsClient.first_load` is True while `on_change` tells the values read at start, not a change of the owner. SDK: `<hxk-dialog ?open heading @close>` with the slot «footer» is the one window over a page (Chronos' `chronos-dialog` is the same element).

`hestia_common.photos` (2026-12-23): photos given by the owner to a module: `decode(upload, max_mb)`, `process(raw, trim=)` → original, medium and
thumb with orientation fixed and metadata stripped, `keep(hub, module, parts, owner)` → the three Archive blob ids. Needs Pillow in the
module's `requirements.txt` (Wardrobe, Hygieia); without it the photo stays as it came.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): `i18n.catalog(name, lang)` opens only the folder of a language that exists; anything else is an empty catalog.

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): `display.localized(text)`: a number written the English way («1,234.50») with the owner's separators; `number`, `money`, download sizes and chart values use it. No fixed decimal comma anywhere else.

**2026-12-23 (asking before deleting)**: `locales/*/words.json` has `oracle.no_confirm` («do it without asking») and
`oracle.ask_confirm` («ask me first»), read by Oracle in the owner's own message.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns of `redact` and `areas` take linear time also on very long texts.

**2026-12-23** (dossier `docs/work/2026-12-23-clients-final-check`): the Italian catalog has the two texts of a visit already past (Scout), of a mail conversation that is gone (Iris) and of the control state in a copy (Oracle).

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): `input_errors.accept(app)`, right after `FastAPI(...)` in every service: a date or a number that cannot be, sent by a caller, is a 422 in plain words; every other `ValueError` stays a 500. A tool called over REST keeps the status its module chose. `compact_output` no longer breaks on lists inside lists (big answers of a tool were lost to the model). `downloads` tells a cut download, `signals_client` no longer loses a change made while it evaluates. a number typed in words answers 422 in every module (`input_errors`); a name made only of signs finds nobody (`search.named`). `web_origin.accept_home_pages(app)` in place of `CORSMiddleware(allow_origins=["*"])`: scripts of pages that are not at home get 403. The kit: `hxk-quicklog` undoes the day it marked, `hxk-field` reads decimals with a comma in every browser and says «Choose…» for a choice not made, `hxk-connections` keeps the cards of a module that misses an answer, `hxk-list` works from the keyboard, charts write numbers in the owner's language. catalog of the texts: a few new Italian entries (weeks, tools).

**2026-12-24** (dossier `docs/work/2026-12-24-nothing-lost`): `display.money(value, lang, currency)` writes any currency («30,00 $», «12,00 CHF»); words `plutus.statement.balance` added, `control.hint` taken away.

### Finding a thing by its name (`hestia_common.search`, 2026-12-24)

`named(ref, rows, name)` finds the record a person (or a model) names: exact name, then name contained, then every content
word whatever the article, preposition or plural («bollo dell'auto» → «Bollo auto»; glue words = `common.glue_words` of every
`words.json`). More than one = the caller asks which. `closest(q, rows, texts, limit)` ranks rows for a loose query. Used by
Kairos, Demeter, Hera, Lares, Calliope, Hygieia, Wardrobe and the settings search of Themis. dossier `docs/work/2026-12-24-oracle-real-ai`.

### `MCPTool(read_only=True)` (2026-12-24)

A POST tool that saves nothing (ideas, a check, a list to propose) says it: `readOnlyHint` for external AIs, no «Done» in the
chat, and not refused on a question. The name rule (`search`, `list`, `suggest`…) still works by itself.

### Numbers and mistakes of the caller (2026-12-24)

`module_kit.number(value, what, whole=, low=, high=)` reads what a person or a model typed as a number and refuses the rest with
a sentence; the numeric parameters of the module tools accept «1.250,50» too. `input_errors` answers 422 also to words where a
number goes. `search.named` finds nobody for a text made only of signs.

The catalog of the texts holds the names of the export sections too («Appointments and reminders», «Activities»): the label is
written in plain English in the module and translated where it is shown.
`transfer` answers the same way for a section that cannot be described.

**2026-12-23** (dossier `docs/work/2026-12-23-web-search-own-browser`): Italian texts of Atlas's recipes and of the installer step that starts it.

**Icons** (2026-12-24): the SDK set also has `lock`, `phone`, `tablet`, `laptop`, the same as the WebUI.

**2026-12-24** (dossier `docs/work/2026-12-24-memory-by-meaning`): translations of the memory settings («Memories used in an answer», the areas with several descriptions).

**On the owner's devices** (2026-12-24, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`):
- `plugin_client.on_device(hide, paths, prices, writes, ready)`, passed as `webui(offline=…)`: what a phone or tablet may keep of
  the module. Nothing declared = nothing kept. Expenses, costs and bank data never. `ready` = what the pages read when they
  open, written exactly as they ask it (`{day}` = today and tomorrow, `{day-30}` = 30 days before, `{month_first}` / `{month_last}` = the weeks a month calendar draws): the app takes it by itself, so a page never opened
  and the morning after open without network. A new page of a module adds its address there.
- `hestia_common.occurred`: `accept(app)` in `main.py`, then `occurred.now()` for «now» and «today»: a thing marked
  without network is written at the moment of the tap (header `X-Hestia-At`, at most 60 days back). `module_kit` uses it.
- SDK: a component with `load()` and no `refresh` handler of its own reads itself again on `refresh`. A write may answer
  `status` 202 (it waits on the device): close the form, do not read the result. `host.waiting()` = the module's marks still
  to send: the page draws them as done (a tap that seems lost is made twice). A copy can be of yesterday: a page of the day
  checks the date before saying «done».

**2026-12-24** (dossier `docs/work/2026-12-24-app-on-phone-and-tablet`): words `telegram.connect` («connect me») and the Italian texts of the page «Connection».

**2026-12-25** (dossier `docs/work/2026-12-24-real-test-fixes`): `host.openConnection(id, true)` opens a card and begins its sign-in (`<hxk-connections>` `start`); `back` hands the card what a provider's page answered. Every press on a card says where the site is open (`?browser=`): a connector reads it with `connections.browser_address()` to be brought back there (Google).

**2026-12-25** (dossier `docs/work/2026-12-25-from-zero-and-power-cut`): `hestia_common.safe_file` (`write_text`, `write_json`, `settle`): the content is on the disk before the change of name, so a power cut leaves the old file or the new one, never half. Italian texts of the safety copy and of the installers.

**2026-12-25 (downloads folder, same dossier v1.6)**: Italian of the installer's new lines (how far a long step is, what stays after a removal, the address at the end) in `locales/it/installer.tsv`. No library change.

**2026-12-25** (dossier `docs/work/2026-12-24-clear-model-choice`): `hestia_common.claude_limit`: `reached(text)` and `resets_at(text)` for the words of Claude's program about its limits (used by Oracle and Hephaestus).

**2026-12-31** (dossier `docs/work/2026-12-31-understanding-requests`): `locales/*/tools.json`, summaries of `away_*` and `machines_*` in people's words (link from outside home, another computer); Italian of the new texts of the WebUI. No library change.

**2026-12-31** (dossier `docs/work/2026-12-31-all-listing-data`): new label words of the listing pages (`scout.label.condition`, `exposure`, `land`, `total_floors`, `usable_surface`) and Italian texts of the house page. No library change.

**2026-12-31** (dossier `docs/work/2026-12-31-device-access`): Italian texts of «Devices and access» (which device it is, two lines joined, the number on Telegram, the second step, «Block it»). No library change.

**2026-12-31** (dossier `docs/work/2026-12-31-all-listing-data`, v1.1): Italian texts of the assistant's house search. No library change.

**2026-12-31** (dossier `docs/work/2026-12-31-all-listing-data`, v3.0): a saved place of the owner has an optional `icon` (one emoji, the pin on the map of the houses); word lists `scout.kind.*`, `scout.label.to_renovate`, `scout.word.land`; `hxk-dialog` has the size `photo`; Italian of the new house page and of the installer.
**2026-12-31** (dossier `docs/work/2026-12-31-strata`): Italian texts of Strata on the page Models. No library change.

## Why it did not work, how far it is (2026-12-31, dossier `docs/work/2026-12-31-faults-of-1-2-0`)

`SettingsClient.refusal` = why Themis refused the last `put` («» = it did not answer); `connections.not_saved(settings)` says that reason. `setting()` refuses a default that is not of its type.

- `hestia_common.failures`: the one place that explains a failure. `why(exc, what="Gmail")` and `of_answer(status, payload, what)` give
  `Failure(problem, text, status)`; `answer(exc)` the HTTP answer `{detail, problem, retry}`; `say(problem, …)` a sentence. Kinds: `off` · `slow` ·
  `network` · `broken` · `limit` · `key` · `missing` · `refused`. An exception with `.said` brings its own sentence. `retry` = waiting helps, and then
  the page asks again by itself. `tools/governance/check_vague_errors.py` refuses a text that only says «try again» (`vague-ok: <reason>` on the line).
- `hestia_common.model_pause.ModelPause`: automatic work that no model answered comes back later and later (`waiting()`
  before asking, `failed()` / `answered()` after); what the owner asks for never waits.
- `hestia_common.long_job.LongJob`: a job started by the owner that takes a while: `with job.run()`, `job.step(text, done, total)`,
  `job.result(text)`, `job.fail(text)`; `job.view()` is the body of its GET, drawn by `<hxk-job path=…>`.
- `hestia_common.downloads`: a job tells `stalled` (nothing arrived for 20 s) and `trouble` (why, while it starts again by itself); the attempts
  count again from zero after some progress; «resume» on a stalled one starts it over from what has arrived.
- `hestia_common.secret_hint.saved_hint(value)`: what a page may show of a saved secret (dots and the last four characters). Connection cards
  carry `saved` for each secret field, `links` (buttons to another site) and `watch` (the card reads itself again while it waits).
- `plugin_client.on_device(each=[each_of(source, *take, rows=…, pictures=[…], where=…)])`: the device takes also what opens **from the rows** of a
  list (a piece, an outfit, a house) and its pictures: without it a detail never opened is missing without network. Every module with
  detail pages declares it.

**2026-12-31** (dossier `docs/work/2026-12-31-service-limits`): Italian texts of the limits of each service and of the busy graphics card. SDK: `<hxk-limits .windows @limit-change>` (how far a service may be used, one row per limit; pages Models and Voice) and `atTime(iso)` («at 14:05», «on 19/11 at 09:00»).

**2027-01-01** (dossier `docs/work/2026-12-31-strata`): Italian texts of favourites and visits in the list of houses told in chat.
Also the sentence for a model stopped because it was stuck on the same words.
And of `fitness_fix_set` (correct a set).

**2027-01-01** (dossier `docs/work/2027-01-01-new-year-fireworks`): Italian name of the effect «Fireworks». No library change.

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): `display.page(page_id, params, module)` + `open=` on `display()` and `item()`: the page of the site where a thing lives, opened by the button under an answer of the chat; `item(image=)` its picture. `mcp_client.call(..., with_display=True)` keeps the block for a caller that shows it to a person. Icons `sidebar-right`, `image`, `keyboard` in the SDK.

**2027-01-01** (dossier `docs/work/2027-01-01-what-i-am-doing`): SDK: `<hxk-doing base job .live>` draws what was asked and answered in one background job, with the three levels of detail of the chat; the controller `DoingNow` reads what runs now. Used by the page «What I am doing» and by the Diary. Italian texts of both.

**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`): `day_steps`: `rank` = minutes after the start of the part of the day, so a step without an hour has its place among those with one. SDK icons `pizza`, `fish`, `meat`, `sandwich`, `egg`, `cake`, `glass` for the dishes.

**2027-01-01 (short names of the exercises)**: `locales/*/words.json`, `hercules.exercise.<slug>`, has the names people use
alone («bench», «row», «curl», «rematore»), each on one exercise only.

## Mails: text, drawing, shops (2027-01-01, dossier `docs/work/2027-01-01-mail-and-expenses`)

- `hestia_common.mail_text`: `read(plain, html)` = the clean text a person reads (for models and modules); `to_page(html, pictures, inline)` =
  `(document, remote pictures left out)`, the mail as it was made without scripts, forms, frames or anything asked outside; a link that shows
  one address and opens another says where it goes.
- `hestia_common.shops`: `shop_name`, `same_shop`, `norm_merchant`, one way to recognise a shop.
- `mail_client`: `mail_rule(html=…, things=…)`; `MailClient.read([read_result(record, ok, why)])` tells Iris which mails were read well.
- SDK: `hxk-mail` (a mail, in a frame without scripts), `hxk-path` (steps of a purchase), `fromMail(host, ref)` («the email I read it in»),
  `hxk-dialog size="screen"`.
**2027-01-01** (dossier `docs/work/2027-01-01-everything-from-the-page`): Italian of the page `/secure` and of the file that makes a computer trust the
safe address. That file is a Windows program: `SecureController.Say` takes the characters with a meaning there out of a translation.

**2027-01-01** (same dossier): `locales/<lang>/installer.tsv` also holds the texts of the page of the installation (`installer/page.html`), which reads it
before anything else exists; the cards of the phone that says when its owner is at home have their Italian in `messages.json`.
**2027-01-01** (dossier `docs/work/2027-01-01-a-build-for-every-change`): the note of the «Updates» page speaks of the other computers, without Docker and Ollama. 2027-01-02: Italian texts of an update that is not ready or fails.

**2027-01-01** (dossier `docs/work/2027-01-01-a-build-for-every-change`): messages say what happened without naming Docker or Ollama; the name of the program stays only where the owner chooses it.

**2027-01-01** (dossier `docs/work/2027-01-01-day-food-training`): Italian text of the supplements page. No library change.

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): a plugin page that has blocks side by side puts them in `<hx-board key="module/page" arrange>`, a tag the WebUI defines (children with `data-block` and `data-cells`); the kit has no grid of its own for them.
