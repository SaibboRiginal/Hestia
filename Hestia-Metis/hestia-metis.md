# Hestia-Metis 🦉
**Role:** Continuous Improvement Organ
**Node:** Main PC (best-effort)
**Stack:** Python · FastAPI · Docker
**Port:** 19014

## Responsibility

Metis is the fifth organ in the Hestia organ model. While the other four organs operate on the system's *current state*, Metis operates on the system's *trajectory* — are we improving over time?

| Organ | Question | Scope |
|---|---|---|
| Argus | Is the system healthy? | Current state → incidents |
| Athena | What should we do? | Current state → advisory hints |
| Oracle | Execute this task | Current state → LLM reasoning |
| Hephaestus | Fix this problem | Current state → remediation |
| **Metis** | **Are we improving?** | **Trajectory → datasets, benchmarks, adapters** |

## Core Features

### Dataset Curation
- Pulls graded feedback records from Archive via Hub routing
- Deduplicates near-identical user messages
- Balances across quality tiers and domains
- Exports as ChatML, Alpaca, or ShareGPT JSONL for LoRA training
- Built datasets are saved as `$METIS_DATA_DIR/datasets/<name>.json` (mounted `Hestia-Metis/data`) and read back after
  a restart (`docs/work/2026-10-30-open-items`)

### Training dataset from the owner's chats (dossier `docs/work/2026-10-30-training-dataset`)
Scope (Marko 2026-10-30): build the dataset only; training happens elsewhere (e.g. online). Phase **D1 «Logs»**:
- Oracle pushes one **trace** per finished chat turn the owner typed (`POST /api/metis/traces`): system prompt,
  history text, user message, tool calls with arguments and results, answer, model, route (see `hestia-oracle.md`
  § Turn traces). `core/traces.py` stores it in Archive **`dataset-store`** (not `metis-store`: big rows, read with
  filters, never mirrored): kind `trace` (`parent_id` = session), kind `toolset` (tool schemas by hash, once), kind
  `signal` (`ref_id` = the trace it judges).
- Automatic **signals**: `rephrase` (next message within 3 min, ≥ 60% similar), `correction` (next message starts
  with «no», «intendevo», «non è quello»…), both on the previous turn; `tool_failed` on the turn itself. Votes stay in
  Archive feedback with `interaction_id` = trace_id (Telegram and WebUI now send it).
- **Privacy**: everything stays in Archive. A conversation with `training_off` (WebUI history «Non usare per
  l'allenamento», tool `chat_tag`) is never stored and its rows are dropped; deleting a conversation drops them too
  (`DELETE /api/metis/traces?session_id=`, tombstones with empty data). Archive meta unknown → the trace is skipped.
- Retention: setting `metis.traces.keep_days` (365), pruned by the agenda jobs `metis.now.*` with the taps.
- `GET /api/metis/traces/status` (counts), `GET /api/metis/traces/recent` (short list, no prompts).
- Phase **D2 «Fix»** (`core/review.py`): agenda job `metis.dataset.review` (seed 02:30, move it in the agenda)
  → `POST /api/metis/review/run` re-reads the next `metis.review.batch` turns older than 30 min (where the last run
  stopped, Archive kind `state`) with their signals and votes (Archive feedback by session, `interaction_id`).
  Teacher = Oracle use case `metis.dataset.review` (default chain `cloud`, Marko's choice: a cloud model). Before the
  call everything is **masked**: names of Persone (Hera `GET /api/people`), e-mails, phones, IBAN, street addresses
  → `<PERSON_1>`…; the corrected text gets the real values back. Hera away → no turn is sent that night. The
  teacher answers JSON `verdict keep|fix|drop, confidence, answer, remove_steps, reasons (R1–R8), needs_owner`; it may
  drop wrong tool calls and rewrite the answer, never invent a tool result. Kind `review` (id = trace, `ref_id` =
  status): `accepted` when confidence ≥ `metis.review.auto_accept` (0.85), no `needs_owner` and no 👎 with words;
  otherwise `pending` → **«To review»** (WebUI Miglioramento, Telegram `metis_review`): Accetta, Correggi io (your
  answer, status `edited`), Scarta (`rejected`). Teacher away or unusable answer → the run stops there (`[🔄]`).
- Phase **D3 «Export»** (`core/export.py`): `POST /api/metis/export {plain, include_unreviewed}` builds a zip
  with `sft.jsonl` (OpenAI `messages` with `tool_calls` / `tool` roles + `tools` schemas of the turn), `dpo.jsonl`
  (`prompt`, `chosen` = corrected answer, `rejected` = original), `eval.jsonl` (~10% of the conversations, split by
  session, never also in sft) and `card.json` (counts, routes, models, dates, masked). Only turns the review kept or
  corrected and accepted, or that you edited; a fix drops the tool calls the teacher removed and uses the corrected
  answer. The owner picks at each export: **oscurato** (default, the same masking as the review: Persone names,
  e-mails, phones, IBAN, addresses; Hera away → refused, never half masked) or **in chiaro**. The zip is an Archive
  blob (owner `metis`), the export a dataset-store row kind `export`; download from Miglioramento («Scarica
  oscurato» / «Download in clear» + the last five) or Telegram `metis_training_export` (file under the card).

### Benchmark Evaluation
- Runs held-out eval comparing candidate model vs baseline
- Scores style adherence, accuracy, and conciseness
- Uses Oracle LLM for judgment (pluggable model)

### Training Orchestration
- Triggers external Unsloth/QLoRA training script
- Tracks job status via job ID (`GET /api/metis/lora/jobs`, persisted in `METIS_DATA_DIR/lora_jobs.json`)
- Dataset exported as JSONL before training kickoff
- **Planned in the assistant agenda**: window `metis.training` (seeded daily 01–06; edit it in the agenda —
  Chronos owns scheduling, so it is neither env nor a Themis setting). `schedule=auto` (default):
  user request → starts now; module request (e.g. Athena) → agenda task `metis.train.<job>` at the next window
  opening, fired via Hub with `schedule=now`. `schedule=window|now` forces it. Move/cancel it from the agenda.

### Usage log, «Now», «Discover» (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 6)
- **Taps**: clients push what the owner starts (`POST /api/metis/usage`, Telegram in the background at every action
  start; the WebUI in wave 7). Rows in Archive `metis-store` (kind `tap`: client, kind tool|page|action, ref, weekday,
  hour). Kept 180 days. Only the owner's own taps; nothing leaves Hestia.
- **Adesso** (`GET /api/metis/now?client=`, tool `metis_now`): no model at read time. In order: agenda items of
  the next 3 hours whose `params.tool` names a tool; up to 3 habits (score per tool = recency decay of 21 days ×
  same hour ±1 × same weekday / same kind of day) or recent tools; then up to 3 **ideas**. Each item has its reason
  («Usually on Monday at this time», «In agenda alle 18:00: …», «Used recently», the idea's own words). Only
  tools of the Hub catalog (`GET {HUB}/discovery/catalog?type=tool`, cached 10 min, last one kept if Hub is away)
  that the client can run; delete/cancel tools never appear.
- **Ideas**: agenda jobs `metis.now.0700`, `.1230`, `.1800` (seeds: move them in the agenda) call
  `POST /api/metis/now/refresh`: Oracle use case `metis.now` (chain veloce) picks 3 tools different from the
  habits, better if little used; the answer is validated against the catalog, kept 8 hours per client. Model away →
  `[🔄]` habits only. The same job prunes old taps.
- **Scopri** (`GET /api/metis/discover?client=`, tool `metis_discover`): catalog tools used at most twice in 90 days,
  one per module first, with what they do.
- Telegram: the Oggi card shows «Now» (reason + one button each) instead of its fixed actions when Metis has
  something; `/now` and `/discover` open the two tools.

## MCP Tools

| Tool | Description |
|---|---|
| `metis_dataset_build` | Build cleaned dataset from graded feedback records |
| `metis_dataset_export` | Export dataset as ChatML/Alpaca/ShareGPT JSONL |
| `metis_dataset_status` | Show dataset statistics |
| `metis_benchmark_run` | Evaluate candidate model vs baseline |
| `metis_loRA_train` | Orchestrate LoRA fine-tuning run |
| `metis_now` | «Now» card: what fits now, each with why and a button |
| `metis_discover` | «Discover» card: features never or rarely used |
| `metis_review` | «To review»: the next nightly correction waiting for the owner, Accetta / Correggi io / Scarta |
| `metis_review_decide` | `trace_id`, `decision` accept / reject / edit, `answer` (edit); returns the next card |

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Service health |
| `GET` | `/api/logs` | Filterable log buffer |
| `POST` | `/mcp` | MCP JSON-RPC endpoint (tools/list, tools/call) |
| `POST` | `/api/metis/dataset/build` · `/benchmark/run` · `/lora/train` | REST mirrors of the MCP tools (auto-mounted by `mount_missing_rest_routes`; were 404 via Hub/Telegram) |
| `GET` | `/api/metis/dataset/export` · `/dataset/status` | idem |
| `POST` | `/api/metis/usage` | Taps `{taps:[{client, kind, ref, label?, at?}]}` (422 if none valid) |
| `GET` | `/api/metis/usage/stats` | Taps by client, top tools |
| `GET` | `/api/metis/usage/recent` | The owner's last taps, newest first (`limit` ≤ 20, `hours` ≤ 72): `{items[{client, kind, ref, label, at}]}` — Oracle's awareness lines (dossier `docs/work/2026-11-06-living-hestia`) |
| `GET` | `/api/metis/now` · `/api/metis/discover` | Adesso and Scopri lists (`client`, `limit`) |
| `POST` | `/api/metis/now/refresh` | Agenda job: new ideas + prune |
| `GET` | `/api/metis/tools/now` · `/tools/discover` | The two tools (display cards) |
| `POST` | `/api/metis/traces` | Oracle pushes one chat turn trace (422 if trace_id/session_id/user/answer missing; skipped when the chat is `training_off`) |
| `DELETE` | `/api/metis/traces?session_id=` | Drop a conversation's traces and signals |
| `GET` | `/api/metis/traces/status` · `/api/metis/traces/recent` | Dataset counts · newest turns, short |
| `POST` | `/api/metis/review/run` | Agenda job: the teacher reviews the next batch → `{reviewed, failed, accepted, pending, …}` |
| `GET` | `/api/metis/review/pending` | «To review» (`limit`): `{items[{trace_id, user, answer, fixed, remove, reasons, confidence, needs_owner}], pending, reviews}` |
| `POST` | `/api/metis/review/{trace_id}` | Owner decision `{decision: accept|reject|edit, answer?}` |
| `GET`/`POST` | `/api/metis/tools/review` · `/tools/review_decide` | The two tools (display card) |
| `POST` | `/api/metis/export` | Build the training zip `{plain?: false, include_unreviewed?: false}` → `{id, name, blob_id, size, sft, dpo, eval, skipped, masked, …}` |
| `GET` | `/api/metis/export` · `/api/metis/export/{id}/b64` | Recent exports (`limit`) · the zip as base64 `{name, mime, data_b64}` |
| `POST` | `/api/metis/tools/dataset_export` | Tool `metis_training_export` (card with the file) |
| `GET` | `/api/metis/lora/jobs` | Training jobs: scheduled (agenda key), running (pid), finished, `no_training_script` |
| `GET` | `/api/ui/manifest` · `/ui/webui/{file}` | WebUI plugin manifest and bundle (see below) |
| `GET` | `/api/metis/insights` | Weak spots from graded feedback: `{total_feedback, bad_feedback, bad_ratio, weak_domains[{domain, bad, labels, samples}]}` (`limit`, `since`). Good labels: setting `metis.insights.good_labels` (default `excellent, good`) |

Feedback filters (`limit`, `quality_label`, `since`) are now forwarded to Archive in the Hub envelope query
(they were appended to the URL and dropped).

`metis_benchmark_run` returns `status: not_implemented` (honest placeholder, no LLM call).
Default `baseline_model` (benchmark) and `base_model` (LoRA) = the model Oracle uses now for the `oracle.general` use case
(first usable step of its chain), read via Hub from Oracle `GET /api/llm/usecases/oracle.general`; Oracle unreachable →
`[🔄]` fallback to the first step of Oracle's default «Fast» chain, `gemma4:e4b`. Metis never picks models itself (Oracle owns them).
`metis_loRA_train` really launches `METIS_TRAINING_SCRIPT --dataset <jsonl> --base_model <m> --adapter_name <a>`
(dataset + log in `METIS_DATA_DIR`, default `/code/data` = `Hestia-Metis/data` volume); it used to report "triggered" without starting anything.

## WebUI plugin (Sistema)

Metis ships its inside view on the client plugin contract (`hestia_common.plugin_client`, SPEC
`docs/work/2026-10-18-core-modules-and-external-mcp` §A2/A3), declared in `app/main.py`: kind `core` (WebUI sidebar
section *Sistema*), `api_prefix` `/api/metis/`, no new endpoint.
- page **Miglioramento** (`improvement`, `metis-improvement`, order 180): *Dataset di allenamento* from
  `/api/metis/traces/status` (saved turns, last 7 days, signals), *Da rivedere* from `/api/metis/review/pending`
  (original vs corrected, Accetta / Correggi io with a text box / Scarta → `POST /api/metis/review/{id}`), *Esporta* (`POST /api/metis/export`, then
  `/export/{id}/b64` saved as a file; «Download masked» / «Download in clear», the last five exports), *Dove sbaglia* from
  `/api/metis/insights` (grades, negatives, negative share, weak domains with labels and examples), *Dataset* from
  `/api/metis/dataset/status` (in-memory, shown only when there are some), *Training LoRA* from `/api/metis/lora/jobs`
  (state, dataset, base model, requester, planned start). Besides the review decisions, building datasets and training
  stay chat/agenda actions; a planned training is moved/cancelled from the agenda window `metis.training`.
- No widgets, no quick actions. Metis unreachable → "non raggiungibile"; Archive feedback unavailable → only that
  card shows an error.
Bundle: `Hestia-Metis/ui/src` (Lit, `@hestia/webui-sdk`), built by the Node stage of the Dockerfile into
`/ui/dist/webui/metis.js` (outside `/code`: the dev mount of `app/` would hide it); infra env `METIS_UI_DIST`.

## Constraints

- Does NOT execute model inference → Oracle
- Does NOT store raw feedback records → Archive
- Does NOT judge individual turn quality → Athena (on-demand audit)
- Does NOT render UI → Telegram
- Does NOT implement training logic → external script
- In-memory dataset store — datasets are rebuilt on restart

## Central settings (Themis)

Declared in `app/core/metis_settings.py` (`SettingsClient("metis")`), all **live** (read at use time).
Endpoints `GET /api/settings/effective`, `POST /api/settings/reload` (used by Themis).

| Key | Type · default | Effect |
|---|---|---|
| `metis.dataset.max_examples` | int · 5000 | cap of examples per dataset (a larger `max_examples` request is clipped) |
| `metis.dataset.deduplicate` | bool · on | near-duplicate removal when the caller does not say |
| `metis.dataset.quality_labels` | list · `[excellent, good]` | labels collected when the caller gives none |
| `metis.insights.good_labels` | list · `[excellent, good]` | labels not counted as weak spots in `/insights` |
| `metis.traces.keep_days` | int · 365 (7–3650) | days a chat turn trace is kept for the training dataset |
| `metis.review.auto_accept` | float · 0.85 (0.5–1) | teacher confidence above which a correction is accepted alone |
| `metis.review.batch` | int · 30 | turns the teacher re-reads per nightly run |
| `metis.log.level` | enum · `LOG_LEVEL` boot value | log verbosity |

## Environment Variables (infrastructure only)

| Variable | Default | Description |
|---|---|---|
| `HUB_API_URL` | `http://hestia_hub:19001/api` | Hub API base URL |
| `SERVICE_*` | — | Hub registration identity |
| `METIS_TRAINING_SCRIPT` | `/code/data/train_lora.py` | Path to external training script (put it in `Hestia-Metis/data/`) |
| `METIS_DATA_DIR` | `/code/data` | Exported datasets, training logs, `lora_jobs.json` |
| `LOG_LEVEL` | `INFO` | Boot log level only (then `metis.log.level`) |
| `METIS_UI_DIST` | `/ui/dist` | Built WebUI plugin bundle (set by the Dockerfile) |

## Docker

Part of the global stack (`docker-compose.global.yml`, service `metis`, port 19014). Built from the repo root
(like every service) so the shared `hestia_common` package is copied in — the old per-folder build crashed at
import. Volume `./Hestia-Metis/data:/code/data`.

## Assistant presence

Window-mode trainings also wait for presence `work.heavy` allow/local: held → re-planned +30 min (agenda key `metis.train.<job>.<ts>`). A running training is activity `metis.training.<job>` (heavy, gpu).

## Telegram menus
Tool titles are plain Italian without emoji; each tool says where it goes on Telegram with `telegram_group` (area) and `telegram={section, primary, summary, label}` (docs/work/2026-10-23-telegram-from-scratch §5.7, checked by `tools/governance/check_telegram.py`). Here: sviluppo › Dataset and training: 7 (area › section: tools).

## Module guide for the assistant (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, Cindy 30)
The Hub registration declares `capabilities.when_to_use` (one line in the assistant's «MODULI» index) and
`capabilities.manual` (short manual the assistant loads with `module_manual` only when it needs it).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Improvement»; «Discover» items carry a description for people and `area`, `area_label`, `area_icon`, `area_order` (one per area first); agenda titles «Window to train the models», «Train the model: …».


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions, the module manual and the review, ideas and dataset system prompts are English; the reasons people read are in the owner's language. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.
**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; English texts in `Hestia-Shared/hestia_common/locales/en/messages.json`.

**2026-11-16** (dossier `docs/work/2026-11-16-name-everywhere`): the fixed texts of this module that speak of the assistant
as a person (pages, help, agenda titles, notes) write `{assistant}` and say the name the owner chose; texts about the
app keep «Hestia».

### Page pattern (2026-11-28)

The plugin pages use the shared page header (`hxk-page-head`: title, one line, one primary action, «Ask») and, where a list can be empty, the shared empty state (`hxk-empty`, with an example to say in chat); people texts never name a module. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: «Lowest confidence to accept a fix by itself» translated, slider «Accepts more by itself ↔ Asks you more».

**2026-12-14 settings cleanup step 2 (`docs/work/2026-12-14-settings-cleanup`)**: the developer knobs of this module (internal limits, caches, timeouts, log level) are `technical`: off the Settings page, in Settings › Technical settings.

### Dataset export (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
The export honours «masked» and «include what is not reviewed» as the caller asked; the two were lost on the way.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

«Download redacted» and «Download in clear» of the page build the file again (`POST /api/metis/export` passed the choices by position and always
failed; the tool used by the assistant worked).

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). ideas arrive in the owner's language; the nightly review leaves aside a turn that the teacher cannot judge after three attempts; filters `min_score` and `since` really filter; a training job ends by its exit code. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. Feedback that cannot be read is 503, not «no feedback».

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute» when a command cannot be run.
