# Hestia-Oracle 🧠

**Role:** AI Chat Interface — Conversational Layer
**Node:** Raspberry Pi (Always-On)
**Stack:** Python · FastAPI · Docker

---

## Responsibility

The conversational AI brain of Hestia. Receives messages from interface services (e.g. Telegram), maintains chat sessions, routes queries to the correct data domain via Archive, and returns intelligent responses. Abstracts the underlying LLM provider behind a universal connector.

---

## Core Features

### Universal LLM Connector — providers, chains, use cases (dossier `docs/work/2026-10-19-oracle-blocks`)
Three object settings (Themis, live; edited on the page **Models**, below):
- **Providers** `oracle.providers` = `{name: {type, label, url}}`. Type = the standard it speaks: `ollama`,
  `openai` (any OpenAI-compatible server: Strata, llama-server, vLLM, DeepSeek, OpenRouter), `anthropic` (Anthropic API or a
  compatible endpoint), `gemini`, `claude_cli` (Claude subscription through the `claude` CLI). Defaults: `ollama`
  (address from infra `OLLAMA_URL`), `llamacpp` (llama-server `http://host.docker.internal:8080/v1`), `gemini`,
  `deepseek`, `claude-api`, `claude`. **Keys only in env** as `ORACLE_KEY_<NAME>` (upper-case, non-alphanumerics → `_`,
  e.g. `ORACLE_KEY_CLAUDE_API`); a cloud provider without its key, or `claude` without a login, is skipped.
  Code: `core/services/llm_providers.py`; one class per type in `app/agents/providers/`, config dict in, no env reads.
- **Chains** `oracle.chains` = `{name: {label, steps: [{provider, model, thinking?}]}}`, reusable like a CSS
  font-family: the first usable step answers; a **quota** error (429, `RESOURCE_EXHAUSTED`, «quota», «usage limit»)
  marks that provider/model pair exhausted until its reset (Retry-After, `retryDelay`, midnight Pacific for Gemini per-day
  quotas, else `oracle.quota.cooldown_minutes` = 60) and every chain skips it until then; any other error just moves
  to the next step. **Learned limits** (`core/services/llm_limits.py`, dossier `2026-11-18-real-test-problems` E): when a
  429 names its request limit (Gemini `quotaId` …RequestsPerMinute…/…PerDay… + `quotaValue`) the limit is learned for
  that pair; every request is counted (`llm_usage.step`), and once the count reaches a learned limit the step is
  skipped *before* the request until its window resets. Nothing is declared or hardcoded: a learned limit is trusted
  for one day, then the next 429 teaches it again. Exhausted pairs and learned limits are kept in Archive
  (`oracle-store`, kind `llm_quota`), so a restart keeps «available again at …». All steps failing → `ChainExhausted` (503 on `/api/llm/generate`). Defaults: `veloce`, `potente`,
  `codice`, `visione`, `embedding` (the memory: several models allowed — every stored vector keeps the model that made it, `embedding_model`,
  and a search embeds the query with every model it can reach, so Archive compares each row with the query of its own
  model; rows stored before models were recorded belong to the first model; nothing is re-read when the list changes), `cloud` (Gemini only, for the
  Metis dataset review `metis.dataset.review`, 2026-10-30; an owner who saved his own chains adds it in Sistema). Gemini steps use the aliases
  `gemini-flash-latest` / `gemini-flash-lite-latest` (Google stops serving dated models to new keys: 2.0-flash and
  2.5-flash-lite in 2026-10), served by the API version `v1beta`: Oracle asks for it by name (`GEMINI_API_VERSION`), because
  google-genai 3 defaults to `v1`, where they are 404. Gemini native tools send each tool's JSON Schema as `parameters_json_schema` (the
  OpenAPI-subset `parameters` refused `contentMediaType` and arrays without `items`, failing the whole call).
  `chat` = the conversation and `fast` = the work in the background (split 2026-12-25; a home saved before has no `chat`:
  it is a copy of its `fast`; an undeclared use falls back to `fast`). Two marks on a chain: `set: true` = this list
  alone decides who answers, Claude's subscription included (else the older brain mode adds its model on top);
  `auto: true` = filled by Hestia (`model_start`), it may change when another service is connected.
  Code: `core/services/llm_chains.py`.
- **Use cases** `oracle.usecases` = `{use case: {chain, mode, thinking}}` overrides. Oracle's own: `oracle.general`
  (chat, classify, tools, memory, format), `oracle.reasoning`, `oracle.code`, `oracle.documents` (vision),
  `oracle.embedding`. Modules **declare** theirs in the Hub registration (`capabilities.llm_usecases`, helper
  `hestia_common.oracle_usecases`): `scout.listings`, `athena.strategy`, `athena.review`, `argus.analysis`,
  `chronos.agenda`, `wardrobe.photo`, `forge.code`… with a suggested chain; Marko picks chain/mode/thinking in one
  place. A use case nobody declared runs like `oracle.general` and is listed as «not declared».
- `ChainAgent` (same interface as `UniversalAgent`) walks the chain at every call, reading settings live (no restart,
  no reconfigure); `AgentFactory.create()` builds one per Oracle use case (`generic`, `reasoning`, `code`,
  `documents`, `embedding` slots). Streams fall back only before the first token.
- **LLM bus** (dossier `docs/work/2026-11-16-bus-llm`, `core/services/llm_bus.py`): every model call of a **local**
  step (`llm_providers.is_local`: Ollama, llama-server, a local OpenAI-compatible server) takes one worker of a single
  queue; setting `oracle.bus.local_workers` (default 1, live) = local calls served together (match Ollama
  `OLLAMA_NUM_PARALLEL` / llama-server `--parallel`). One call waits, never a whole turn, so between two steps of a long
  job a chat call passes ahead. Priority `chat` (turn started by the owner: `/api/chat` and `/api/chat/document` with
  origin level `user`) before `background` (routines, autonomous turns, `/api/llm/generate`, `/api/llm/chat`, memory
  threads); same priority = arrival order. A `/api/llm/generate` call made while an owner turn waits for its tools is
  promoted to `chat` (it is that tool's work). Cloud steps and embeddings never wait; a nested call on the thread that
  holds a worker never waits (no deadlock with 1 worker); a stream holds its worker until it ends. Log
  `event=llm_bus_wait priority=… use_case=… waited_ms=…` when a call waited ≥ 0.5 s.
  Since `docs/work/2026-11-18-real-test-problems` (A): a call still in line when its caller gave up never runs
  (Hub header `X-Hestia-Deadline` → `llm_bus.Expired`, `/api/llm/generate` answers 504, log `[🔄] event=llm_bus_expired`);
  the same when a model failed slowly and the caller is gone meanwhile: the next one is not asked (`llm_chain_stopped`);
  an owner turn that finds every worker busy with background work asks the newest one to stop (`[🔄]
  event=llm_bus_preempt`): an Ollama call made by a background thread is read as a stream (`universal_agent.ollama_post`)
  and its connection is closed, then the chain puts it back in line (`[🔄] event=llm_call_requeued`); other providers
  finish their call. While the owner waits for background work the chat says so (status «Finishing a background job,
  then it's you»). Oracle and Hub run with 200 server threads (`startup_utils.widen_threadpool`), so calls waiting in
  line never leave the pages and the chat without a thread.
- One-time migration: old `oracle.models.*` values (before 2026-10-19) become chains `<use case>-personale` when neither
  `oracle.chains` nor `oracle.usecases` was ever stored (`core/services/llm_migration.py`).
- Claude Code for Forge (`/api/llm/code`) uses the first `claude_cli` step of use case `forge.code` (none → CLI default).
  Its status is «available» only with the subscription login (`CLAUDE_CODE_OAUTH_TOKEN` or `~/.claude` credentials):
  an API key is never handed to Claude Code (2026-11-27).
- Confirm questions (`ask_user`) answer `yes` / `no` (English values, labels in the owner's language).
- `UniversalAgent.ask_with_attachment(file_bytes, mime_type, user_message)` enables multimodal reasoning over images and PDFs (see Multimodal below).

### Brain mode: interna / esterna (§D)
- Since 2026-12-25 a list written on the page Models decides alone: its first usable step of type `claude_cli` runs the
  turn as the external agent (with that model and its reasoning), any other step runs the internal loop, and when Claude
  does not answer the next model of the list takes the turn (Claude rests 60 s). The settings below count only for a list
  never written there and for Codex, which is not a service of the page.
- `oracle.brain.mode` = `internal` (default: classifier, Rapida/Pensata/CoT, agent loop, chains) or `external`: an agent
  CLI runs the tool loop — `oracle.brain.agent` = `claude` (Claude Code, subscription login `CLAUDE_CODE_OAUTH_TOKEN`)
  or `codex` (Codex, `codex login`, image built with `ORACLE_INSTALL_CODEX=1`, login mounted in `/root/.codex`),
  `oracle.brain.model` (e.g. `sonnet`), `oracle.brain.fallback` = `internal` (redo the turn with the chains) or `none`.
  A use case can override the mode (Modelli).
- In esterna Oracle keeps the door work: history, classification (domain filter), context, tools, saving to Archive,
  memory, usage rows; quick shortcuts are skipped (the agent answers every turn). Code: `core/services/external_agent.py`.
- Tools: the CLI starts `python -m core.services.mcp_bridge` (stdio MCP, standard library only), which forwards
  `tools/list` / `tools/call` to Oracle's loopback `/api/agent-bridge/<token>` (one random token per turn, loopback only):
  the same tool handlers, approval gate, logs and Hub routing as the internal loop. Built-in file/shell tools stay off.
- Sessions: Archive is the source of truth; the agent session id is an in-memory cache keyed by (session, agent, model),
  dropped when a turn of that session is answered in interna. A new agent session is primed with Oracle's context.
- `/api/llm/generate` of a use case in esterna asks the agent one shot without tools.

### Usage rows (§E)
Every LLM call (chain step, Forge chat, external agent, Claude Code) becomes one row pushed to Archive store
`llm-usage` (one background worker started by the first row, batches of 200, a failed send is dropped): time, module
(prefix of the use case), client and session, use case, chain, step, provider, model, tokens in/cached/out, context window,
duration, cost and kind (`api` reported or from `oracle.pricing`, `subscription`, `locale`, `unknown`), outcome
(`ok`/`quota`/`error`). Archive deletes rows older than `oracle.usage.retention_days` (90) on each write.
`GET /api/llm/usage` sums them. Code: `core/services/llm_usage.py`; `llm_stats` keeps the in-memory live gauge.

### What she does in the background (dossier `docs/work/2027-01-01-what-i-am-doing`)
`core/services/background_jobs.py` records every question to the models that is not the owner's chat turn nor a vector:
what was asked, the models that failed before the one that answered, reasoning, tools, answer, outcome. An **exchange** is
opened where the calls already pass (`ChainAgent`, `llm_gateway.chat`, `external_agent._timed`, `claude_code_runner.run`);
the exchanges of the same use (or of the same routine turn) less than three minutes apart are one **job**. What Oracle does by itself
on uses shared with the chat takes its name with `about("memory")`; a new one is added to `TITLES`. Providers that receive
the answer in pieces (Ollama, Strata, Claude Code) add them with `piece`, so it is seen being written; the others show it whole.
Ended exchanges go to Archive (`background-store`) on one worker; what it refuses leaves with the next one; the last 120 stay
in memory. Setting `oracle.background.words_days` (7): then only the fact stays. Page «What I'm doing» (`ui/src/doing.ts`),
kit `hxk-doing`, diary of Athena, tool `oracle.background_jobs`.

### Personal chat settings (Themis, scope user)
- `oracle.chat.tone` (warm · neutral · direct · formal) and `oracle.chat.instructions` (text) are declared by
  Oracle and shared by every client. Resolution: session → client → profile (your defaults) → default.
- Clients send `"client": "<name>"` in `/api/chat`, `/api/chat/document[/json]` and `/api/format`; Oracle appends
  the resolved sentences to the client instructions (`main._with_personal_settings`, values cached 20 s by
  `SettingsClient.user_values`; Themis down → defaults). Clients no longer send tone lines themselves.
- `oracle.chat.mode` (auto · quick «Quick» · thinking «Thoughtful» · cot «CoT») is the conversation mode, same
  layers. `/api/chat` with an empty `mode` uses it (`oracle_settings.chat_mode`); an explicit mode wins
  (WebUI composer sends it and saves it for the conversation; Telegram Impostazioni → Modalità).

### Hestia viva: persona, spoken turns, awareness, reactions (dossier `docs/work/2026-11-06-living-hestia`)
- **Persona** (`prompt_config` key `analyst_persona_default`, also served by `assistant_profile` to other AIs): a
  person who lives alongside the owner (sections: see «Prompts» below; LENGTH 1–2 sentences by default).
  Only who she is: the operating rules are `tool_rules` (added where the turn has tools), the format is the client's.
- **One identity on every path**: the persona is the system prompt of every chain, also on Ollama native tool
  calling (system prompt + a short TOOLS rule, no separate «tool-calling engine» prompt); the agent-loop preambles
  say «Speak as <name>, always». Before (Marko's
  real run 2026-11-07) a local model answered «Sono il motore di ragionamento di Hestia».
- **Name, she/he, owner** (dossier `docs/work/2026-11-12-identity-and-proactivity`): the prompts that speak to the
  owner hold tokens (`{assistant}`, `{owner}`, `{owner_rule}`, `{g:amica|amico}`) filled by `prompt_config.prompt()`
  with `hestia_common.identity` from the personal settings `themis.personal.assistant_name` (default Hestia),
  `assistant_gender` (lei/lui), `owner_name`, `owner_call` (Oracle follows them, live). The persona opens «You are
  <name>, the personal assistant of <owner>: theirs and nobody else's»; name unknown → she asks. The chains read the
  persona at every call (`ChainAgent` takes a function), so a change needs no restart.
- **Language** (dossier `docs/work/2026-11-14-personal-language`): the chat answers in the language of the owner's
  last message (`language_rule`). What she writes on her own follows the personal setting `themis.personal.language`:
  `module_voice_instruction` (`/api/llm/generate {voice:true}`) says «Write in {owner_language}», the opener uses it,
  and `/api/format` without `locale` uses `prompt_config.owner_language()`. Module prompts never name a language. Internal extractors
  («compilatore di Hestia»…) and the product keep the name Hestia.
- **Style contract** (`conversation_style_contract`): forbids bot closings and status lines («sono qui, pronta»),
  not the personality: on small talk she answers warmly and may ask ONE real question; on a task she goes to the
  point. (Before: «saluto di una parola», «nessuna domanda» switched the persona off.)
- **She writes first** (`core/services/opener.py`, `POST /api/chat/opener {reasons[], avoid[], past[]}`): Athena brings the
  reasons and the last days (`past`: how the owner was, what she wrote and whether they answered), Oracle writes one or two plain-text sentences in the persona with the memory digest and the awareness
  lines; `NIENTE` → `{text: ""}` (no message). Oracle only writes: Athena decides when, Hermes delivers.
- **Her first message stays in the conversation** (`core/services/opener_history.py`, dossier
  `docs/work/2026-11-16-name-everywhere`): at an owner's chat turn that saves history, the newest Hermes item
  `kind: athena.talk` of the last 3 days is saved in that conversation (Archive `/chat/history`, role assistant,
  `timestamp` = when she wrote it) before his message, once: skipped when any conversation was written after it,
  when the conversation list cannot be read, or when it is already there (`[🔄] event=opener_history_*`).
  Transcripts the model reads (history, compaction) mark her turns with her chosen name
  (`prompt_config.assistant_label()`).
- **Spoken turn**: `/api/chat` `spoken: true` (WebUI «Talk», Telegram voice note with spoken replies on) adds
  `voice_turn_contract` (1–2 spoken sentences, no lists/markdown/links/emoji).
- **Awareness** (`core/services/awareness.py`): owner turns get up to three background lines — mood of today
  (Psyche `/api/mood/today`), the last notifications sent today (Hermes `/api/notifications`), the last things he
  opened or started (Metis `/api/metis/usage/recent`); read in parallel through Hub, 2 s each, cached 60 s; a source
  down leaves its line out (`[🔄] event=awareness_source_*`). Items per line: `oracle.chat.awareness_lines`
  (3; 0 = none).
  A fourth line, when she wrote first today (Hermes item `kind: athena.talk`): the whole sentence, so his answer
  in any chat has its context; those items are left out of the notifications line.
- **Orders to the characters on screen** (`core/services/stage_marker.py`, dossier `docs/work/2026-12-22-mascot-game`): a
  client says who is on the owner's screen with `ChatRequest.stage` (`{who, places}`); only then, and only on owner turns, the
  prompt explains `[[m:WHO ACT WHERE]]` (grammar in `hestia_common.stage`). The stream filter takes the markers out of tokens,
  `final.reply` and the saved history, also when cut across tokens, and sends `{"type":"signal","event":"mascot.stage",
  "data":{who, act, where?}}` (at most 3). Unknown orders disappear. An answer made only of orders is written as 👌.
  With `stage.stickers` (Telegram, no page) the prompt offers `[[m:WHO ACT]]` with the poses that work as a picture (`STICKERS`): one
  at most, no place.
- **Reactions** (`core/services/reaction_marker.py`): for `webui`/`telegram` owner turns the prompt allows a leading
  `[[r:EMOJI]]`; the stream filter turns it into `{"type":"reaction","emoji"}` before the text, strips it from
  tokens, `final.reply` and the saved history; a marker-only answer → `final.reaction_only: true`, `reply: ""`.
  The owner's reactions to her messages: `POST /api/chat/reaction {session_id, emoji, text}` saves one history line
  «(reazione 👍 al tuo messaggio «…»)» (empty emoji = taken away). No LLM call.

### Session Management
- Each interface (e.g. Telegram) has one active session at a time.
- Sessions store the full conversation history.
- Sessions are persisted to and retrieved from **Archive** (`user` domain) — Oracle holds no local state.
- Sessions can be cleared via an explicit command (triggered by the interface service).

### Temporal Context Awareness
- Every chat turn injects explicit current date/time context (timezone-aware) into routing and analysis prompts.
- Relative temporal expressions such as "today", "domani", and "la prossima settimana" are resolved against that context before planning/tool reasoning.
- Timezone = container `TZ` (infrastructure, same as every module; default `Europe/Rome`).
- Today's agenda from Chronos is added to the context when `oracle.context.today_agenda` is on (default).

### User Preferences
- Oracle reads and writes user preferences from Archive (`user` domain).
- Preferences are injected into the system prompt to personalize every response.
- Preferences are updated by Oracle itself when the user expresses new preferences in conversation.
- **Selective memory (Claude-like)**: `memory_intent.is_memory_worthy()` gates the background extractor — greetings,
  tests, acknowledgements and plain questions never reach it; only "ricorda / d'ora in poi", removals, notification
  requests and first-person durable facts/preferences do. The extractor prompt (`memory_preferences_template`)
  keeps only durable, user-stated facts. Each save/removal is announced with a `notice`.
- **One fact = one row** (real-model bench, 2026-10-30, `docs/work/2026-10-30-real-ai-gemini`): `memory.save` and
  the extractor skip a fact an active memory already says in other words (`memory_intent.same_fact`: ≥ 80 % of
  its stemmed words already there; `memory.save` answers `already_known`, no «Ricordato»). When the chat used
  `memory.save`/`memory.forget` in the turn the extractor does not run; otherwise it gets the turn's successful
  writes («AZIONI GIÀ FATTE»: a routine, an event, a person are not saved again as memories) and the rule that
  «ricordami di…» is a reminder and a passing state («stanco oggi») is not a memory. When a module write already
  stored what the turn said (a person, a routine, an expense) the extractor does not run at all, unless the user
  asked to remember it («ricorda che…», `memory_intent.asks_to_remember`).
- **Quiet mood capture** (2026-10-30, `docs/work/2026-10-30-mood-diary`, `core/services/mood_capture.py`): moods
  never become memories, they go to the mood module («Mood»). In the same background step, before the memory
  extractor, a deterministic gate (`mood_clauses`: first-person present cue + mood lexicon per clause; questions,
  hypotheticals, negations, «yesterday», other people and quoted text excluded; a subject-less clause continues the
  previous first-person one) decides whether to look at all. Only then one short prompt (`mood_capture_template`,
  same chain as the memory extractor) returns `{mood, energy, stress, labels, causes}` or `NONE`; an offline or
  unparsable model falls back to the lexicon guess, `NONE` wins. The result is POSTed with the user's words as
  `quote` to the service that declares the Hub capability `mood_capture_endpoint` (no module name in Oracle); no
  confirmation. «Non segnarlo» / «togli l'umore» (`is_undo`) calls `<endpoint>/undo`. The reply never claims it:
  a `notice` `mood.saved` «Umore segnato: 2/5 · stanco» (or `mood.removed`) follows the answer.
- The "no action executed" contract is injected into quick answers only when the message has write intent
  (`has_write_intent`), so "test" / "ciao" no longer get "Non risulta eseguita alcuna azione".

### Domain Routing
- Oracle inspects context to determine relevant domains.
- Oracle discovers module tools via Hub discovery endpoint.
- Oracle queries module tools via generic contract, then falls back to Archive generic search.
- Oracle contains no domain-specific branches.
- **System domain structural invariant:** `domain=system` always implies `domain_query` mode regardless of classifier confidence — system introspection requires live tool calls to answer factually.

### Proactive Subscription Compiler
- Oracle infers notification intent/preferences from natural language.
- Oracle writes generic subscriptions to Archive.
- Hermes consumes subscriptions from Archive and performs event matching + dispatch.
- Oracle never dispatches notifications directly.

### Multimodal Document Understanding
- Oracle accepts file attachments (images and PDFs) via `POST /api/chat/document` (multipart/form-data).
- `POST /api/chat/document/json` — same, JSON body `{message, session_id, notify_target, client_instructions,
  filename, mime_type, content_base64 | data_uri}` for Hub clients (Hub envelopes cannot carry multipart; used by the WebUI).
- Supported types: `image/jpeg`, `image/png`, `image/webp`, `image/gif`, `image/heic`, `image/heif`, `application/pdf`.
- **Gemini path:** file bytes are sent natively as `types.Part.from_bytes()` in the contents list — Gemini handles images and PDFs without preprocessing.
- **Ollama path:** images are base64-encoded and passed in the `images` field; PDFs are pre-converted to text with `pypdf` before the text prompt.
- The analyst LLM reasons over the document and the user's instruction together, then returns a streamed NDJSON reply (same protocol as `/api/chat`).
- Document turns are persisted in chat history so the session remains coherent.

### Audio in documents → Echo (`core/document/transcription.py`, 2026-10-20)
Oracle has no speech engine (WhisperX removed, dossier `docs/work/2026-10-20-voice-module`). When an audio/video
file needs a transcript (archiving, or a model that does not take audio natively) Oracle asks Echo through the Hub
(`hestia_common.voice_client`, use `oracle.documents`, chain `listening-precise`, declared in `voice_usecases`).
Echo down or nothing heard → `[🔄]` and the file is analysed/archived without transcript.

### Chat attachment hand-off to modules (`core/document/handoff.py`, 2026-10-19)
Generic: Oracle knows no domain. A module declares in its Hub capabilities
`attachment_handlers: [{mime: [...], match: [...], min_hits (default 2), path, label}]` (Plutus: bank statement PDFs).
In `analyser.py`, before the normal analysis (not for audio/video), Oracle extracts the text (PDF/text) and picks
the first handler whose `mime` fits and whose `match` words appear in the user's message (any) or in the text
(≥ `min_hits`). On a match it stores the file in Archive blobs (`owner_module=chat`, meta name/session/for) and calls
`POST route/<module>/<path> {blob_id, filename, mime, message, session_id}`. The module answers `{handled, text, …}`:
that text is the chat reply (saved in history; it carries no ids: a following «yes» reaches the module's tool, which
finds its latest preview), plus signal `attachment_handled` («Handed to «area»», the area name, never the module); the file is not copied into the RAG archive. No match, module declines
or any error → `[🔄]` and the usual document analysis (nothing lost). Handlers list cached 60 s.

### Photos and files to the right place (`core/document/filing.py`, 2026-12-24)
Dossier `docs/work/2026-12-24-photos-to-the-right-place`. A handler with `about` (English: what belongs there) is a *place*. When no
words match, one look of the documents chain at an image or a PDF chooses among the places (`{place, sure}`); a question about the
file, a view, people or no answer from the model → the normal analysis. `fields` (what to read) = a second look, passed to the module in
the body as `fields`; `keep: true` = also searchable from the chat. The module may add to its answer: `title`, `undo {method, path, query}`,
`more [{tool, args, label}]` (next steps) and `read: false` (nothing usable: normal analysis, unless the owner named the place).
- Sure → done at once; unsure → the normal answer with the places as buttons. Both send a `changes` frame after `final`: item
  `{tool, title, detail, undo, more, places}`; clients draw «Undo», the next steps and «Change place».
- The filing is an Archive record (`oracle-store`, kind `filing`, `ref_id` = chat blob); the copy goes with the last filing that holds it,
  or after 30 days (the area has its own).
- Tools `file_move {place, file?}` and `file_undo {file?}` (no file = the last one of the day), always among the chat tools: «no, it's an
  expense» works. A move writes in the new place before undoing the old one.
- The words of the owner travel apart from the request written for them (`own_words`); the history keeps only the owner's.

### Retrieval Strategy
- Oracle invokes module tools via a generic endpoint (`POST /api/module-tools/query`) using domain + query + routing metadata.
- Modules interpret domain-specific filters/preferences internally.
- If no module tool responds, Oracle falls back to Archive `/api/entities/search`.
- Context sent to the analyst model is compacted to avoid context bloat.

### Athena Advisory Hints
- Oracle can ingest Athena advisory hints through `POST /api/athena/hints`.
- Hints are advisory-only context and do not bypass Oracle action execution contracts.
- Chat/planner prompt assembly can include relevant non-expired hints for the active session and domain.
- Settings `oracle.hints.enabled` (on), `oracle.hints.ttl` (7200 s), `oracle.hints.max` (300).

### Prompt Variant Gating (A/B)
- Planner and alert formatter prompts support settings-gated variant selection:
  `oracle.prompt_ab.{alert,planner}.{enabled,variants,default,force}` (off, `control,experimental`, `control`, "").
- Deterministic variant selection uses a stable bucketing seed (`session_id`, command/trace context, fixed salt).
- Selected variant IDs are logged for regression and quality comparisons.

### Operating mode: classic / agents (dossier `docs/work/2026-11-06-modules-as-agents`)
Setting `oracle.operating_mode` (Models group, live): how a chat turn works. More values may come later.
- `classic` (default): what follows in this document (classifier → quick chat or one agent loop with the domains' tools).
- `agents`: **every module is a specialist agent inside Oracle** (`core/services/module_agents.py`). No classifier:
  the main brain gets Oracle's own tools (memory, documents, chat, session, `ask_user`, goal tools) plus
  `agenda_assistant_add` and `routine_create`, and **one tool `agent_<module>(task)` per module** (description =
  the module's `when_to_use`). `module_manual` and the «MODULES» index are not used: the manual is in the agent's prompt.
  - Small talk = one call, no tool. A job = the main brain hands it to an agent; the agent runs `run_agent_loop` with
    **only its module's tools**, its manual, the owner's own words, the last `oracle.agents.history` messages, date,
    origin line, at most `oracle.agents.steps` steps, on the chain of its use case `agent.<module>` (listed on Models
    as «Module agent»; no chain of its own = «General use»), with the persona (`agent_for(..., voice=True)`).
  - **Direct answer**: when the turn's only call is one agent, its answer is the reply (`ToolDefinition.direct`).
    Several agents = the main brain joins their answers.
  - **Parallel or serial = the LLM bus**: agents of one step start in threads (turn context copied); with
    `oracle.bus.local_workers = 1` their local calls queue, cloud steps run together. **Turn board**: each finished
    agent posts one line, read by the others at every step. `oracle.agents.max_per_turn` caps the agents of an answer.
  - **Writes and safety unchanged**: tools are wrapped by the origin gate and `TurnGuards(owner's message)` *before*
    grouping (a job text can't turn a question into a write); the agents' tool log joins the turn (`changes` +
    Annulla, notices, confirm cards, turn trace, activity log route `agents`). An agent never calls another agent.
  - The loop runs in a worker thread and its frames (`agent`, `thinking`) reach the client **live**. Brain mode
    esterna gets the same small manifest; the agents run in Oracle.
  - Logs `event=agent_start|agent_done|agent_failed module=… ms=…`, `event=chat_agents_manifest`.

### Agentic Tool Calling (Unified)
- All tool execution flows through a single ReAct-style agent loop (`core/agent_loop.py`).
- A single tool manifest is built per turn: domain search tools + all Hub-discovered commands + memory tools.
- The LLM decides which tools to call and in what order — no separate pre-check or heuristic routing.
- **Max agent turns:** setting `oracle.agent.max_turns` (default 25; CoT uses at least 50). Complex multi-step tasks can use many turns; simple tasks exit early (1-2 turns).
- **Early exit:** when the LLM produces text without tool calls for `oracle.agent.early_exit_no_tool_turns` (2) consecutive turns after having already called tools, the loop terminates.

### Turn safety, origin and goal (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 1)
- **Loop guard** (`core/services/loop_guard.py`, Cindy 1): before the turn cap, the loop stops when the same call
  (tool + arguments) repeats `oracle.agent.rounds.repeats` times in a row, on A-B-A-B ping-pong or on a sequence of
  3-4 calls repeated 3 times inside `oracle.agent.rounds.window` calls. A repeat made at least
  `oracle.agent.rounds.wait_seconds` after the previous one is a real wait, not a loop. On a suspicion the light use
  case `oracle.check_rounds` says «Wait» or «gira» (at most `oracle.agent.rounds.checks` checks per answer; a
  failure = stop). Stop = one last turn without tools, the model answers with what it has.
- **Truth about writes** (real-model bench, 2026-10-30, `docs/work/2026-10-30-real-ai-gemini`): a write tool whose
  every call failed puts «AZIONI NON RIUSCITE: <title>…» in the next prompt (the model must say it did not work);
  the same write tool with the same title/name/text again in one loop is not run («GIÀ FATTO», next turn = final);
  a module answering 200 with `{"error": …}` (no `ok`/`saved`) counts as failed (no «Done», not in `changes`);
  a successful write that returns `confirm` (a Themis proposal) is notice `action.needs_approval` and not a
  change. A whole answer that is a Python-style call (`memory.search(query="…")`, Flash-Lite does this) is parsed as
  a tool call. Module tools keep their own JSON Schema (enums, array items) instead of a flattened copy.
  A near-miss tool name (`memory:save`, `memory_save` → `memory.save`) runs the one manifest tool it matches; the very
  same call (tool + arguments) that already failed in the loop is not run again («GIÀ FALLITO»). A write tool whose
  result says `unchanged` / `already_known` (a read call of a read-or-write tool like `food_diet`, a known fact)
  is no «Done» and no change. Analyst rules 10–12: write tools only when the user asks or tells something to
  record (a question or advice reads only), never «fatto» without a successful tool, memory in third person and
  «Forget» = `memory.search` + `memory.forget`; rule 13: a one-off «ricordami» goes to `agenda_assistant_add`
  (works with no calendar linked), a repeated one to `routine_create`. Quick chat has no tools and never claims an action: an answer
  matching «ho registrato / ho salvato / riduco gli…» (`_CLAIMED_ACTION`) is asked once more with prompt
  `quick_chat_no_claim_retry`. An answer that is only `<call:name>{…}</call:name>` is parsed as a tool call.
  `memory.search` also matches word forms (stems: «work» finds «lavora»).
- **Asking first** (`core/services/confirmations.py`, dossier `docs/work/2026-12-23-ask-before-deleting`): in a turn written by the
  owner a deleting tool (every module write in `manual` mode) is kept and asked with one `kind: confirm` question per turn, id
  `confirm:…`, answers `yes` · `chat` (no more questions in this chat) · `no`; «yes»/«no» typed works too, right after the card only (a later «yes» answers something else), also on the card
  of a module (a setting to change: first option = yes, last = no). `question-answer`
  returns `action: {ok, approved, message}` and the outcome is added to the conversation. A tool that asks by itself says
  «confirm…» in its description; one with a `confirmed` argument (it asks with its own notification outside the chat) is
  asked here on Oracle's card, which sets it after the yes. A gated tool says to the model «call it at once»: it never asks in words first.
- **Writes of one turn** run one after the other, in the order asked; reads run together (`agent_loop`, 2027-01-01): two
  likes of one person read the same card and the second wiped the first.
- **Turn guards** (`core/services/turn_guards.py`, 2026-10-30): fixed rules in code in front of every write tool of
  a chat turn, whatever the model decides: a question or a request for advice writes nothing (`settings_propose`
  and `forge_develop` excepted); once a module stored what the user said, `memory.save` does not copy it unless the
  user said «ricorda» (answer `already_known`, no notice; the note says that another thing asked is not saved yet); delete/cancel tools need the user's own words for it, or
  a «yes» to her own question about it (a tool that asks with a card is never refused);
  `forge_develop` needs an explicit build ask or a «yes» to the proposal (else «chiedi con ask_user»); at most 6
  writes per turn. On a question a write tool called with no values passes (a read, e.g. `food_diet`). A refused
  call returns `BLOCCATO: …` to the model and is `refused` in the tool log: no «Failed» notice, no failed-write
  note. An empty streamed final answer gets one plain ask, then the turn's text (never an empty reply).
- **Tools per turn** (small-model bench 2026-10-30, real Claude 2026-12-24): the agent gets only the tools of the areas the
  classifier chose (`_turn_tool_domains`), sure or not, plus `_ALWAYS_TOOLS`
  (`agenda_assistant_add`, `routine_create`, `ask_user`, `module_manual`) and Oracle's own memory/document tools;
  the rest is one call away (*Opening a module* below). Every tool of every module was ~250 tools / 30k tokens per call, more
  than a small local model's context (8192 on a bare Ollama): Ollama cut the start of the prompt (rules
  and tools).
- **No replay** (Cindy 2): when the external brain fails after it already ran tools, its tool log
  (`AgentError.log`) seeds the internal loop as «GIÀ FATTO … non ripeterlo», and is kept in the turn's tool log.
- **Origin** (Cindy 6, `hestia_common.origin`): `/api/chat` reads `X-Hestia-Origin: <kind>[:<ref>]` (+ optional
  `X-Hestia-Origin-Label`) set by the **caller's code** (never by the model or the body). No header: a user client
  (`telegram`, `webui`, …) = `user`, anything else = `autonomous` (fail closed). Levels: `user` (also `external`, an
  external AI through Hestia-MCP), `routine` (a Chronos rule: writes allowed, deletes and destructive tools
  blocked), `autonomous` (only proposals, notifications and questions; every other write is refused with a clear
  message). The prompt gets one line saying who started the turn; presence is marked only for `user`; module
  calls of the turn carry the same header (`MCPClient.call(origin=…)` → `hestia.origin`). `final` carries
  `origin {kind, level, label}` so clients can show «From one of your routines».
- **Changes with undo** (Cindy 13): after `final`, a `changes` frame lists the successful writes of the turn
  (`{tool, title, detail, undo {tool, args, label}}`); `undo` comes from the module's write result
  (`hestia_common.mcp_helpers.undo("finance_delete", id=…)`). Clients show «Cancel» per change and call the undo
  tool through Hestia-MCP. `title` is the tool as people call it, `detail` what the owner named in the call (title, name,
  text…): never the tool's raw answer.
- **Goal of a conversation** (Cindy 23, `core/services/conversation_goal.py`): «Goal…» at the start of a
  message (or tool `goal_set`) fixes a goal; after each answer to the owner the loop works on it for
  `oracle.goal.rounds_per_answer` rounds (at most `oracle.goal.rounds` in all), emits `goal.progress`
  notices and appends a short «Obiettivo (giro n/N)» line. «ferma l'obiettivo» or `goal_stop` ends it, the model
  closes it with `goal_done`. Stored in Archive `oracle-store` kind `goal`. Only `user` turns run rounds.
- **Module index** (Cindy 30): modules declare `capabilities.when_to_use` (one line) and `capabilities.manual` in
  their Hub registration; the prompt gets a short «MODULI» index and the tool `module_manual(module)` loads the
  manual only when needed.
- **Opening a module** (dossier `docs/work/2026-12-24-oracle-real-ai`): `module_manual` also adds that module's tools to the running
  turn (`{manual, tools_you_have_now}`), in the internal loop (`run_agent_loop(tool_inbox=)`), in the external brain
  (`tools/list_changed` of the bridge) and in goal rounds. A wrong area is no longer a dead end («I can't do that»).
- **Areas** (same dossier): the classifier chooses among the domains and the modules that own none but declare
  `when_to_use` and tools (`module_registry.extra_areas`: what to do now, backups, the day and the diary…); it reads each
  area with its `when_to_use`. `{domain}.search` exists only where a module answers searches over its records.
- **Notices under the answer**: a write that only asked shows «needs your ok», never «Done»; a failure shows the sentence of
  the module, never its JSON, and nothing when the next try worked; a saved memory shows what was remembered.
- **Components** (Cindy 9, `hestia_common.ui_blocks`): for the WebUI with a capable (non-local) model the prompt
  allows ```` ```hestia-ui ```` blocks (card, stat, table, list, chart, checklist, button); Telegram turns them into
  plain text and reply buttons.
- **Vision bridge** (Cindy 16): an image sent to a chain step whose model has no vision is first described by the
  use case `oracle.describe_image` (chain `vision`), then the text model answers with that description.

### Visible Thinking
- The agent loop emits **thinking** NDJSON events (`type: "thinking"`) for real-time visibility:
  - `action: "reasoning"` — LLM reasoning before a tool call; sent only when there is text to read
    (`stream_emitter.clean_reasoning` drops empty `<think></think>` wrappers), so a client can title its block
    «reasoning» only when such a frame arrived
  - `action: "tool_call"` — about to execute a named tool
  - `action: "tool_result"` — tool execution completed (with result count, duration)
- A **tool summary** signal (`event: "tool.summary"`) is emitted after the final answer, carrying a compact log of every tool invocation with parameters, results, and timing.
- Clients (e.g. Telegram) render tool activity as status updates during the loop and a compact summary card after the answer.
- **Ollama models**: To enable reasoning content in the stream, the `think` parameter must be set to `true` in the API payload. This is automatically handled by the UniversalAgent when `thinking=True`.

### Memory as First-Class Tools
- `memory.save` — agent loop tool to persist a durable user fact immediately.
- `memory.search` — agent loop tool to recall saved preferences/memories during conversation.
- `memory.forget` — agent loop tool to forget one memory by the id `memory.search` returned (notice `memory.removed`).
- `memory_note` / `memory_recall` (2026-10-20, docs/work/2026-10-20-memory-note) — also open to external AIs
  (Claude, ChatGPT through Hestia-MCP): `memory_note` saves the durable facts the external AI distilled from its
  conversation (one per line, max 10 × 300 chars) as `durable_user_preference`, domains from the embedding classifier,
  no LLM call; duplicates of an active memory (same words, case/punctuation ignored) are skipped. Origin in
  `extra_data`: `{source: external, access: <X-Hestia-Access>, topic, noted_at}`; Oracle's own saves carry
  `{source: chat}`. `memory_recall` = keyword search, max 20 compact rows. Page **Memoria** lists and forgets them.
- `assistant_profile` (2026-10-30, docs/work/2026-10-30-hestia-in-claude, `core/services/assistant_profile.py`) —
  external only: the block another AI follows when the user switches Hestia on inside it (Claude Code mod
  `claude-plugins/hestia`). Same pieces Oracle uses itself: persona (`analyst_persona_default`), style contract and language rule, the user's tone and instructions (`oracle.chat.*`), the client contract
  `client_contract_claude` (prompt key), and a memory digest (`memory_recall("")`) in what is left of the cap
  `oracle.chat.profile_max_tokens` (Contesto, default 5000 since the full system prompt; persona and contract never cut). Returns
  `{client, revision, text, tokens_estimate, memories, max_tokens, language, name}`; `revision` = hash of the text; `language` =
  the owner's language code (the mod's band texts follow it, 2026-12-22); `name` = the name the owner gave the assistant. No LLM call.
- `chat_tag` / `chat_list` (2026-10-29, Cindy 26, `core/services/chat_sessions.py`): coloured tags, title and pin on
  a conversation (no `session_id` = the one written last, i.e. the one the turn runs in; result carries `undo` back
  to the previous tags) and the conversations newest first filtered by tag/words (display card for Telegram). Also
  REST `POST /api/chats/tag`, `GET /api/chats`. Archive keeps everything (`chat_session_meta`). They are also in the
  chat's own tool set (`_build_domain_tools`, schemas `chat_sessions.TAG_*` / `LIST_*`; Oracle's tools are not in the
  module commands), where `chat_tag` defaults to the session of the turn.
- Background memory extraction still runs as a safety net, but the primary memory path is tool-driven.
- Memory taxonomy (P1-8): `conversational_history`, `durable_user_preference`, `task_goal_state`, `domain_fact_entity`, `assistant_commitment`.

### Internal Architecture (SoC)
- `core/oracle_engine.py`: thin orchestration layer — wires services, runs the chat phases.
- `core/agent_loop.py`: ReAct-style multi-turn tool execution loop with thinking emission.
- `core/services/chat_classifier.py`: single LLM call for mode + domain + action_intent.
- `core/services/module_registry.py`: Hub-based dynamic tool discovery and per-domain endpoint registry.
- `core/services/retrieval_service.py`: module-tool query + Archive fallback retrieval pipeline.
- `core/services/memory_service.py`: LLM-first preference extraction + subscription intent extraction + agent-loop memory tools.
- `core/services/context_builder.py`: history/entity compaction + final analyst prompt assembly.
- `core/services/prompt_config.py`: centralized prompt management with A/B variant gating.
- `core/services/stream_emitter.py`: NDJSON event formatting for all stream types.
- `core/document/analyser.py` + `handoff.py`: document chat path; attachment hand-off to modules (above).

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/chat/opener` | She writes first: `{reasons[], avoid[], past[]}` → `{text}` (plain, ≤ 400 chars) or `{text: "", skip}`; 503 = no model. Called by Athena only |
| `POST` | `/api/chat/reaction` | The owner's emoji on one of Hestia's messages `{session_id, emoji, text}` → one history line `{ok, line}` (empty emoji = taken away) |
| `POST` | `/api/chat` | Send a message, receive NDJSON stream; `spoken: true` = heard and answered aloud (voice contract); `quoted: {text, from, at, ref}` = the message the user replied to or quoted (one context line for this turn, `core/services/quoted_context.py`; the saved user message stays `message`); `queued: [{text, written_at}]` = messages kept while unavailable, answered in one turn (v3 C); 503 `{models: "none"}` when no step of the chain is usable (out of quota / not configured; a chain that only failed recently is still tried) |
| `GET` | `/api/chat/questions?session_id=` | Questions the assistant asked and still open in that session (clients draw them again after a reload) |
| `POST` | `/api/chat/document` | Send a file + optional message, receive NDJSON stream |
| `POST` | `/api/format` | Format a structured payload into human-readable text |
| `POST` | `/api/subscriptions/compile` | Compile a notification subscription from natural language |
| `POST` | `/api/llm/generate` | Plain generation for services `{prompt, use_case?}` — the use case's chain (default `oracle.general`; esterna → external agent one shot) → `{response, model, provider, use_case, chain}`; every step failing → 503 |
| `GET` | `/api/llm/models?provider=` | Model choices of a named provider (Ollama installed models, Gemini curated list, Anthropic Models API, OpenAI-compatible `/models`, the subscription's list from the Claude program) → `{options:[{value,label,note}]}` |
| `GET` | `/api/llm/brain/models?agent=` | Models of the external agent (`options_source` of `oracle.brain.model`): the live list of the Claude program, a short list for Codex |
| `POST` | `/api/ui/models/list/refresh?provider=` | «Update the list of models»: looks now for a newer Claude program, in the background → `{updating}` |
| `GET` | `/api/llm/providers` | Named providers: type, address, `key_env`, `key_set`, available, exhausted models (never a key) |
| `GET` | `/api/llm/chains` | Chains with each step's state (available, out of quota until, learned limits) and `use` (chat / embedding) |
| `POST` | `/api/embed` | `{text, all?}` → `{embedding, dimensions, model}` (the model that made it: store it with the vector); `all: true` → also `query_vectors` (every model usable now) + `untagged_model`, for a search |
| `GET` | `/api/llm/usecases` · `/api/llm/usecases/{id}` | Every use case (Oracle's, declared by modules, undeclared seen) with effective chain/mode/thinking · what one would use now (first usable step, window, billed) — Forge engine `oracle` |
| `GET` | `/api/llm/usage?group=module\|session\|usecase\|model\|step\|day&days=&module=&session_id=&use_case=` | Sums of the usage rows kept in Archive |
| `GET` | `/api/llm/usage/calls?session_id=&days=&limit=` | Latest single calls (detail of a session) |
| `GET` · `POST` | `/api/agent-bridge/{token}/tools` · `/call` | Loopback only: tools of the external agent's running turn (stdio MCP bridge) |
| `GET` | `/api/settings/effective` · `POST /api/settings/reload` | Central settings: effective values / reload (called by Themis) |
| `POST` | `/api/athena/hints` | Ingest Athena advisory hint payload |
| `GET` | `/api/athena/hints` | List non-expired Athena hints (optional `session_id`) |
| `DELETE` | `/api/chat/{session_id}` | Clear a session |
| `GET` | `/api/chat/context?session_id=` | Context-window stats (token breakdown, compaction availability) |
| `POST` | `/api/chat/compact?session_id=` | Force-compact conversation history via LLM summarisation |
| `GET` | `/api/sessions` | Global Oracle state (models, uptime, Hub URL) |
| `GET` | `/api/ui/manifest` · `/ui/webui/oracle.js` | WebUI plugin manifest and bundle (see «WebUI plugin: Cervello») |
| `GET` | `/api/ui/activity?limit=` | Recent chat turns, newest first (route, domains, tools ok/failed, model/provider, ms, LLM usage of the turn) + last user activity |
| `GET` | `/api/ui/doing?day=` · `/api/ui/doing/now?job=` · `/api/ui/doing/{job}` | Background jobs of a day · what runs now (memory only, with the words so far) · one job with its conversation |
| `GET` | `/api/ui/stats?days=` | LLM use: tokens/cost per day (≤31), today per use case × provider × model, rolling averages per use case |
| `GET` | `/api/ui/code` | Claude Code status (`/api/llm/code/status`) + recent runs (`running`, `runs[]`: task folder, state, ok, ms, turns, cost) |
| `GET` | `/api/ui/models/choice` · `/api/ui/models/list?provider=&use=` · `/api/ui/models/found?hosts=` | Page Models: every job with its ordered models and every service with its state (never a key) · models of a service · programs for local models found now (none: `programs`, the ones to install) |
| `PUT` `DELETE` `POST` | `/api/ui/models/choice/{row}` · `…/choice/{use_case}/own` | New list `{steps}` · back to the common list · a list only for one use |
| `PUT` `DELETE` `POST` | `/api/ui/models/services/{name}` · `…/{name}/test` | Connect or rename (`{label, url}`) · disconnect (its key is forgotten, its models leave every list; a list left empty is filled by what stays or comes next) · does it answer (then the untouched lists use it; `limited` = the access is good, its limit is used up now) |
| `GET` `PUT` | `/api/ui/models/services/{name}/rules` | Limits with what is used now, where the numbers come from, state of the graphics card · change them (`{limits: {window: number or null}, busy: next\|wait\|force}`) |
| `POST` | `/api/ui/models/start` | The page inside the guided setup: untouched lists filled, then the page |
| `POST` | `/api/ui/models/providers/{name}/key` `{key}` | The key typed on a provider's card (empty = removed): `ORACLE_KEY_<NAME>` through Hephaestus (`hestia_common.connections.send_keys`), used at once, never returned |
| `POST` | `/api/ui/models/quota/reset?provider=&model=` | «Try again now»: forget a quota state |
| `GET` | `/api/ui/usage` · `/api/ui/usage/calls` | Tab Uso: same as `/api/llm/usage` · `/api/llm/usage/calls` |
| `GET` | `/api/ui/documents?limit=&domain=&permanent=` | Documenti page: documents from Archive (via Hub) `{documents, count, domains}`; Archive down → 502 |
| `GET` | `/api/ui/documents/search?query=&limit=` | Semantic search over passages (same as the chat, threshold `oracle.documents.search_threshold`) |
| `POST` | `/api/ui/documents` | Add a file `{name, mime, data_b64}` → `{status: ingesting, document_id}`; archiving (extract → chunks → embeddings → Archive) runs in background, session `webui-documents`; 415 type, 413 too big |
| `PATCH` | `/api/ui/documents/{id}/permanent` | `{is_permanent}`: keep for good (never pruned) or temporary |
| `DELETE` | `/api/ui/documents/{id}` | Delete document and passages (404 unknown) |
| `GET` | `/api/ui/chats` · `/api/ui/chats/tags` | WebUI history sidebar: conversations (`q`, `tag`, `since`, `until`, `pinned`, `limit`, `offset`, pinned first) · tags in use; 502 Archive down |
| `GET` | `/api/ui/chats/{id}/messages?limit=200` | One conversation oldest first `{items: [{role, content, at, model}]}` to open it again (`model` = who wrote an answer, '' when not known) |
| `DELETE` | `/api/ui/chats/{id}` | The owner deletes a conversation: messages, title, tags, pin (Archive `DELETE /chat/sessions/{id}`) and its saved training turns |
| `PUT` | `/api/ui/chats/{id}` | Title, tags (`tags` replace · `add_tags` · `remove_tags`), `pinned` → meta + `before` |
| `GET` | `/api/ui/memory` | Memoria page: active user memories `{memories: [{id, fact, domains, source, access, topic, created_at}]}` |
| `DELETE` | `/api/ui/memory/{id}` | Forget a memory (Archive `is_active=false`); 502 Archive refused |
| `POST` | `/api/memory/note` | `memory_note` `{facts, topic?}` (+ `X-Hestia-Access`) → `{status, saved[], skipped[]}`; 422 empty/too many/too long, 502 Archive |
| `GET` | `/api/memory/recall?query=` | `memory_recall` → `{count, memories: [{fact, domains, since}]}` |
| `GET` | `/api/assistant/profile?client=claude` | `assistant_profile` → `{client, revision, text, tokens_estimate, memories, max_tokens, language, name}` |
| `GET` | `/health` | Service health; `models` = `ok` · `limited` (only fallback models answer) · `none` (Argus: «Limited» / «Unavailable») |

### Module tools (agent loop)

Oracle is an ordinary client of Hestia's one MCP server: `_build_domain_tools` lists tools with
`hestia_common.mcp_client.MCPClient(client="oracle")` (it sees all and keeps only the domain owners' tools) and every
call goes through `tools/call` (session id, notify target, trace id; the session's client as `X-Hestia-Client`, timeout
`action_service_route`). Hestia-MCP fills templates and routes through Hub; Oracle no longer has its own resolver.
Oracle's own tools (memory, documents, session info, logs) stay in-process.

### MCP Tools (Plan P3c)

Exposed via `/mcp` endpoint, registered with Hestia-MCP:

| Tool | Description |
|------|-------------|
| `memory_note` | Save facts from an external AI's conversation (clients ui, telegram, external) |
| `memory_recall` | What Hestia knows on a topic (clients ui, telegram, external) |
| `assistant_profile` | Persona + user's instructions + memory digest for another AI (client external only) |

The MCP doubles `memory.save` / `memory.search` were removed on 2026-11-14 (`memory_note` / `memory_recall` do the
same for Telegram, the site and other AIs). Inside the chat the agent loop keeps its own `memory.save`,
`memory.search` and `memory.forget` (with the turn guards). Dossier `docs/work/2026-11-14-duplicate-tools`.
| `documents.search` | Search uploaded documents |
| `oracle.context_stats` | Session context breakdown |
| `oracle.compact` | Force context compaction |
| `oracle.session_info` | Global Oracle state |
| `oracle.logs_query` | Query in-memory log buffer (default level: WARNING) |

### Execution Modes (Plan P1-3)

| Mode | think | Classify | Description |
|------|-------|----------|-------------|
| `quick` (Rapida) | False | Yes | Same path as `auto` (persona, memories, tools); only the model's reasoning is off |
| `auto` | True (agent loop) | Yes | Classify → quick_chat (no think) or agent loop (with think). Default |
| `thinking` (Pensata) | True | Yes, no quick-chat shortcut | Always agent loop, model reasoning on |
| `cot` (CoT) | "deep" | Yes, no quick-chat shortcut | Deep reasoning, ≥50 turns, prompt line asking a step-by-step plan and a «Steps:» recap |
| `""` | — | — | Use the setting `oracle.chat.mode` (session → client → profile) |

Mode and model are independent — any mode works with any use case (`generic`/`reasoning`/`code` slots).
Model names come from the chains (`oracle.chains`) — no hardcoded models outside the declared defaults. In brain mode
esterna the external agent answers every turn (no quick shortcut).

### `POST /chat` payload
```json
{
  "session_id": "telegram_main",
  "message": "Hai trovato nuove case oggi?",
  "notify_target": "123456789"
}
```

### `POST /chat` stream contract (NDJSON)

All interfaces consume the same event schema from Oracle:

- `{"type":"status","content":"..."}` — progress messages (shown as live status updates).
- `{"type":"thinking","action":"reasoning|tool_call|tool_result","content":"...","turn":N,"tool":"...","metadata":{...}}` — agent loop visibility events.
- `{"type":"reaction","emoji":"👍"}` — Hestia's emoji on the owner's message of this turn, before the text (webui/telegram owner turns; `final` then has `reaction`, and `reaction_only: true` when there is no text).
- `{"type":"token","text":"..."}` — incremental LLM output tokens.
- `{"type":"final","reply":"...","domain":"...","origin":{"kind":"routine","level":"routine","label":"..."},"trace_id":"..."}` — terminal answer event (`origin` only when the turn was not started by the owner's client; `trace_id` names the turn: clients send it back as `interaction_id` with a 👍/👎).
- `{"type":"agent","event":"start|tool|end","agent_id":"a1","module":"plutus","label":"Expenses","task":"...","model":"...","provider":"...","tool":"finance_search","ok":true,"summary":"...","ms":1234,"tools":1}` — operating mode `agents` only: a module agent at work (`start` with task/model, one `tool` per tool call, `end` with outcome). `label` is the module's short English title (clients translate it). `final` then carries `"operating_mode":"agents"`.
- `{"type":"changes","session_id":"...","items":[{"tool":"finance_add","title":"...","detail":"...","undo":{"tool":"finance_delete","args":{"id":"..."},"label":"Annulla"}}]}` — writes of the turn with their undo, after `final`.
- `{"type":"signal","event":"memory.preference.added|...|tool.summary|...","content":"...","data":{...}}` — side-channel events including tool-call summary (machine/audit).
- `{"type":"notice","kind":"memory.saved","level":"success","icon":"memory","emoji":"💾","title":"Ricordato","detail":"..."}` — **standard system message** for the user (memory saved/removed, write actions done/failed, subscriptions, documents). Every user-facing signal also emits its notice twin; write tools (`ToolDefinition.writes`) emit `action.done|failed` (successful `agenda_assistant*` writes → `agenda.planned`, `forge_develop` → `forge.task`, so WebUI pages reload live). Analyst rule 8: no tool can do it → propose a Forge task (new MCP tool / agenda template), ask, then `forge_develop` with `agenda_parent` when an agenda item is involved. Background-memory notices arrive after `final` (waits up to setting `oracle.memory.notice_wait`, default 8 s). Spec: `Hestia-Shared/hestia-shared.md` § Response packets.
- `{"type":"question","question_id":"...","header":"...","prompt":"...","kind":"...","options":[...]}` — interactive approval prompts. A module tool result with `confirm {question_id, header, prompt, options, actions}` (Themis proposal made in this chat) is emitted as a `kind: confirm` question after `final`; `POST /api/chat/question-answer` then routes `actions[answer]` through Hub (`"<client>"` in the body → answering client) and returns `{resolved, action: {ok, result}}`. Oracle sends `X-Hestia-Client` (the session's client from `ChatRequest.client`) with `X-Session-Id` on every tool call.
  Questions the model asks (tool `ask_user`, `core/services/user_questions.py`, oracle-offline v3 A) use the same frame with ids `ask_…`, kinds `confirm` · `single_choice` · `multi_choice` · `free_text` and `allow_other` («Other…»). The turn stops at the question (`final` = the question text). They are kept in Archive (`/api/oracle-store`, kind `question`) for `oracle.ask.timeout` h; `question-answer` returns `resume.message` («Risposta alla tua domanda «…»: X»), which the client sends as the next chat turn of the same session (no paused thread, nothing lost on restart); multiple answers one per line; empty answer → the model picks the safest choice; expired → 404. A new owner turn in the session (origin `user`, not a queued batch) closes its open `ask_user` questions (`engine.close_open_questions`, here and in Archive): an answer spoken in live voice or typed instead of tapping the card is the message itself, so a reload does not draw the card again and a late tap gets 404 (dossier `docs/work/2026-10-30-questions-in-notifications`). A routine turn's questions reach the owner as Hermes notifications that ask (Chronos `routines.py`).

This makes UI behavior standardized: Telegram, web app, mobile app, or voice UI can all render the same lifecycle and user notifications.

**A turn survives the client leaving** (`core/services/live_turns.py`, dossier `docs/work/2026-11-27-chat-turn-survives`):
`/api/chat` and `/api/chat/document[/json]` run the turn in its own thread (`live_turns.start`, the request's context
copied: priority, usage binding); the response only follows it (`follow`). A client that leaves, a timeout or a
broken connection never stops the turn: the answer is finished and saved. Every frame is kept while the turn runs and
for 2 minutes after; a silent turn sends `{type: heartbeat}` every 15 s (not a frame of the turn, clients ignore
it). `GET /api/chat/live?session_id=` = the running (or just ended) turn `{turn_id, running, user_message, text, …}`;
`GET /api/chat/live/stream?session_id=&offset=&turn_id=` = its frames again from `offset` (0 = all), live; header
`X-Hestia-Turn` on every turn stream. `POST /api/chat/stop {session_id}` is the only way to stop a turn (at its next
frame). The owner's message is saved right after the history load (`_save_user_message`; compaction drops the
trailing copy, never twice in the prompt); the answer is saved with its reasoning frames (`steps`: the `thinking` /
`agent` frames of the turn, `live_turns.steps()`, max 200), returned by `/api/ui/chats/{id}/messages`.

**«Add now» while the answer runs** (`core/services/steering.py`, dossier `docs/work/2026-11-18-real-test-problems` B):
`POST /api/chat/steer {session_id, text, id}` keeps a text for the chat turn of that session that is still running
(`accepted: false` when none runs). `run_agent_loop` marks the chat loop running (`loop_label` `chat` only, not the
module agents) and, at the start of every step, puts what arrived in the scratchpad as a `[USER]` line («USER ADDED
WHILE YOU WORKED…») and emits the signal `chat.steer_taken {ids}`. What arrives after the last step is dropped when
the loop ends (in memory only): the client sees it was not taken and sends it as the next message, so nothing is
lost and nothing leaks into a later turn. Quick turns (no agent loop) refuse it the same way.

---

### Turn traces for the training dataset (dossier `docs/work/2026-10-30-training-dataset`, D1)

After every finished turn the owner typed in a saved conversation (all three routes; not routines, modules or
external AIs), `core/services/turn_trace.py` pushes in the background `POST /route/metis/api/metis/traces`: system
prompt (agent loop: preamble + preferences + style + client instructions, from `run_agent_loop(trace_out=…)`;
quick routes: the one prompt of `_quick_answer`), the history text, user message, tool schemas offered, each tool
call (`params`, `ok`, `writes`, `result` = what the model read, `tool_log[].result_text`, never sent to clients),
the final answer, model, provider, use case, route, timings. Metis owns storage, signals and exclusions; a failed
push is logged `[🔄] event=turn_trace_dropped` and never touches the chat. Deleting a chat (`DELETE /api/chat/{id}`)
or setting `training_off` (WebUI history «Don't use for training», tool `chat_tag training_off`) asks Metis to
drop that conversation's traces.

## Settings (Themis, all live)

Operating mode: `oracle.operating_mode` (`classic` · `agents`), `oracle.agents.max_per_turn` (4),
`oracle.agents.history` (6 messages), `oracle.agents.steps` (8) — see «Operating mode» above.

Declared in `app/core/services/oracle_settings.py`, read at use time (no restart). Env keeps only infrastructure:
endpoints/keys (`OLLAMA_URL`, provider keys `ORACLE_KEY_<NAME>`, `CLAUDE_CODE_OAUTH_TOKEN`), binaries/paths
(`ORACLE_CLAUDE_BIN`, `ORACLE_CODEX_BIN`, `ORACLE_CODE_WORKDIR_ROOT`, `ORACLE_PROMPTS_FILE`, `ORACLE_UI_DIST` — WebUI bundle, set in the Dockerfile),
`ORACLE_EMBED_DIM` (tied to Archive `Vector(768)`), `TZ`, Hub/Archive URLs, `MODULE_TOOLS_URL(S)`, version,
`ORACLE_NOTIFY_DEFAULT_TARGET` (identity of the owner). Prompt text (persona, action-tool policy) is in the prompt
map (`agent_action_tool_policy`, overridable in the prompts file), not env.

| Group | Keys (default) |
|---|---|
| Modelli | `oracle.providers`, `oracle.chains`, `oracle.usecases` (object, editor page Models), `oracle.quota.cooldown_minutes` (60), `oracle.brain.mode` (interna), `.agent` (claude), `.model` (sonnet), `.fallback` (interna) |
| Uso | `oracle.usage.retention_days` (90), `oracle.pricing` (`{"provider/model": {in, out, cached}}` $ per Mtok, `{}`) |
| Agente | `oracle.agent.max_turns` (25), `.max_tokens` (0 = no limit), `.early_exit_no_tool_turns` (2), `.max_parallel_tools` (8); loop guard `oracle.agent.rounds.{ripetizioni 4, finestra 12, attesa_secondi 30, verifiche 3}`; goal `oracle.goal.rounds` (8), `.giri_per_risposta` (3) |
| Contesto | `oracle.context.history_messages` (6), `.history_message_chars` (500), `.entities` (12), `.entity_field_chars` (280), `.compact_trigger_messages` (20), `.compact_keep_recent` (6), `.today_agenda` (on); `oracle.chat.awareness_lines` (3); `oracle.provider.ollama.tool_call_mode` (auto/native/text), `.thinking_families` (gemma4, gemma3, qwen3…); `oracle.provider.llamacpp.slots` (3) |
| Tempi | `oracle.timeouts.{foreground_chat 8, action_selection 12, action_service_route 25, memory_extraction 10, background_compaction 8, notification_formatting 12, gateway_chat 600}` s; `oracle.provider.ollama.timeout` (120 s), `.embed_timeout` (60 s); `oracle.provider.retries` (3), `.retry_delay` (1.0 s, doubles) |
| Memoria | `oracle.memory.notice_wait` (8 s), `.per_answer` (8: memories that fit a message), `.preference_domains` (name → description, «;» separates several of the same area, re-embedded on change), `.force_owner_target` (on); `oracle.hints.*` |
| Domande | `oracle.ask.timeout` (24 h, 1–720): how long a question of the assistant stays open |
| Conferme | `oracle.approval.mode` (`auto` asks before deleting · `manual` before every change), `.ttl` (3600 s) — the assistant may only read them |
| Documenti | `oracle.documents.max_archive_mb` (10), `.search_threshold` (1.2), `.vision_models`, `.audio_models` (prefix lists) |
| Esperimenti | `oracle.prompt_ab.*` (above) |
| Diagnostica | `oracle.cache.schemas_ttl` (30 s), `.tool_registry_ttl` (120 s), `oracle.tasks.max_kept` (500), `oracle.log.level` |

## Constraints

- Oracle never accesses the database directly — all persistence goes through Archive.
- Oracle does not manage Hecate connectors or trigger data fetches — it only reads from Archive.
- No domain-specific logic is hardcoded — domain routing is driven by config, not code.
- Oracle does not know which interface is calling it — session_id is the only identity.
- Oracle does not dispatch push alerts; it only compiles user intent into generic subscriptions.


## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## User activity (idle signal)

`GET /api/activity` → `{last_user_activity_ts, idle_seconds}`. Updated on `/api/chat` and `/api/chat/document`
only when `notify_target` or `client` is present (real client chats: Telegram sends both, the WebUI only
`client="webui"`; internal callers like Argus narration send neither and are ignored). The same rule decides the
presence ping below.
Athena uses it to think only while the user is idle.

## LLM gateway (single owner of provider access)

Other services never hold LLM URLs/keys; they call Oracle via Hub.

| Method | Path | Description |
|---|---|---|
| POST | `/api/llm/chat` | OpenAI-compatible chat along a use case's chain: `{use_case?, messages, tools?, temperature?, max_tokens?, tool_choice?}` (default `forge.code`) → provider JSON + `hestia_step` (use case, chain, step, provider, model) |
| POST | `/api/llm/generate` | Plain prompt `{prompt, use_case?}` → `{response, model, provider, use_case, chain}` (Athena, Scout, Argus, Chronos, Metis) |
| GET | `/api/llm/usecases/{id}` | What a chat on that use case would use now: first usable step, `context_window`, `billed` (Forge engine `oracle`) |
| GET | `/api/llm/code/status` | Claude Code ready? (CLI installed, token, worktree root mounted) |
| POST | `/api/llm/code` | "code" use case: run Claude Code (Pro/Max) in a Forge worktree `{workdir, prompt, append_system_prompt, max_turns, timeout_seconds}` → `{ok, summary, turns, cost_usd, transcript_path}`. Runs `claude -p --output-format stream-json --verbose`; every line is written live to `<ORACLE_CODE_WORKDIR_ROOT>/.transcripts/<task>.jsonl` (outside the worktree) for the WebUI Sviluppo page |

`/api/llm/chat` walks the chain like every other call (quota skip, next step on error). An Ollama step is served
through Ollama's native `/api/chat` with the same window (`num_ctx` only when forced) + `keep_alive` as every other Oracle call (Ollama's `/v1`
ignores `num_ctx`: long Forge prompts were cut silently); request/response are translated to the OpenAI shape
(`reasoning_content`, `tool_calls`, `finish_reason=length` when the window is full). Other steps go to the provider's
OpenAI-compatible endpoint (Gemini `…/v1beta/openai`, Anthropic `…/v1`, any `openai` or `llamacpp` provider) with its
`ORACLE_KEY_<NAME>`; a `claude_cli` step answers through the CLI when there are no `tools`, otherwise it is skipped. Pictures (`image_url` data parts) become Ollama's `images`. A local step waits in the LLM bus like
every other call, with the caller's priority and deadline (504 when it gave up). `cache_prompt` and
`chat_template_kwargs` go only to the owner's own servers: cloud services refuse unknown fields. Timeout per call: setting `oracle.timeouts.gateway_chat` (600 s). Used by Forge engine `oracle`.

## Prompts (single source)

- **One composer** (dossier `docs/work/2026-11-12-prompt-for-every-situation`): `prompt_config.system_identity()` =
  persona + `conversation_style_contract` + `language_rule`. It is the system prompt of every chain that speaks to
  the owner (`agent_factory`), of the external agent, of `assistant_profile`, and of `/api/llm/generate` with
  `voice: true`. Nothing adds these blocks again (before, the style was in the prompt twice per turn).
  `tool_rules` is included by the two agent-loop preambles only. Tests: `tests/test_prompt_composer.py`.
- **English hidden text**: prompts, labels (`OWNER PREFERENCES`, `CONVERSATION HISTORY`, `CLIENT INSTRUCTIONS`,
  `USER:`), awareness/presence/reaction/quote lines, tone sentences. Quoted Italian is only an example of what the
  owner or a bot writes. `language_rule`: the answer is in the language of the owner's latest message.
- **No client format in Oracle**: the persona and `/api/format` carry no HTML/Markdown rule; the caller sends it in
  `client_instructions` (Telegram: setting `telegram.chat.client_instructions`; WebUI: `OracleClientInstructions`;
  spoken turn: `voice_turn_contract` on `spoken`).
- **Small talk shortcut** (`_quick_answer`, modes `quick` and `auto`): one call without tools, with the owner's
  preferences (`OWNER PREFERENCES`, same source as the agent loop).
- **Module texts** (`/api/llm/generate {voice: true}`): the prompt is prefixed with `module_voice_instruction`
  and runs with `system_identity()`; without `voice` the call has no persona (extraction, scoring, review).

- All prompts live in `app/core/services/prompt_config.py` (`_DEFAULT_PROMPTS`). Short imperative lines for
  extractors and module prompts. The prompt that speaks to the owner (persona, style, tool rules) is written in
  full, never compacted (Marko 2026-12-14, dossier `docs/work/2026-12-14-oracle-system-prompt`): about 2,600 tokens
  without tools, 3,550 with tools; static, so cached.
- **Persona sections**: NAME AND IDENTITY · CHARACTER · HONESTY AND BACKBONE · MEMORY: HOW TO USE WHAT YOU KNOW ·
  CARE AND WELLBEING · TONE · LENGTH. **Tool rules** 1-11: save only when asked, no claims without a tool, propose
  development, alerts, memory, reminders, many records, untrusted content and forged notices, facts of today's world
  (search triggers), irreversible steps confirmed once, answer after the last tool call.
- **Memory extractor** (`memory_preferences_template`): saves only what the owner said (no conclusions, enrichment,
  hearsay, assistant advice or tool results); passing tastes wait for a second mention; never anti-honesty
  instructions; a forget is never saved again. **Opener**: never raises sensitive or open matters first.
- `app/prompts/oracle_prompts.json` (or `ORACLE_PROMPTS_FILE`) is for **runtime overrides only** and ships empty `{}`.
  It used to duplicate the defaults with drifted content (two sources of truth).
- Removed dead prompts never referenced by code: `router_system`, `scribe_system`, `quick_chat_template`,
  `action_selector_template`, `action_intent_detector_template`, `arg_picker_scope_selector_template`.
- Classifier routes self-development requests ("aggiungi una funzione", "approva sviluppo", "usa il cloud") to `domain=system`.

## REST mirrors of MCP tools

`POST /api/memory {fact, domain}`, `GET /api/memory?query=`, `GET /api/documents/search?query=` — the MCP tool
descriptors declared these paths but Oracle did not serve them, so Hub/Telegram/MCP-gateway calls got 404.

Other fixes: session summaries written in a background thread to `POST /api/entities` (domain `session_summary`);
`HubClient.post` raises when Archive rejects a write inside the Hub envelope (was silently "successful");
agent loop no longer injects a duplicated `RESULTS_DICT` block and keeps parallel tool results in call order.

### Claude Code ("code" use case on the Pro/Max subscription)

- Build Oracle with `--build-arg INSTALL_CLAUDE_CODE=1`; put `CLAUDE_CODE_OAUTH_TOKEN` (run `claude setup-token` on
  your PC, sign in with the Pro account) in `Hestia-Oracle/app/.env`. Model: the first `claude_cli` step of use
  case `forge.code` (none = CLI default).
- Code tasks run inside `ORACLE_CODE_WORKDIR_ROOT` (`/forge/worktrees`, shared with Hephaestus). The CLI never sees
  `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or any `ORACLE_KEY_*` (`agents.llm_config.cli_env`).

### Claude for chat (provider types `anthropic` and `claude_cli`)

Put them as steps of a chain (page Models); skipped while not configured.
- **`anthropic` — default provider `claude-api` "Claude (chiave API)"**: official `anthropic` SDK, key
  `ORACLE_KEY_CLAUDE_API` (never `ANTHROPIC_API_KEY`, which would switch Forge's Claude Code to paid API billing); its
  address can point at any Anthropic-compatible endpoint (e.g. DeepSeek's).
  Native tools (the domain-filtered list built by Oracle), prompt caching on system prompt, tool list and the static
  part of the agent-loop prompt (`SYSTEM_PROMPT_DYNAMIC_BOUNDARY`), images/PDF natively. Log `event=anthropic_usage`
  (input/output/cache_read/cache_write tokens).
- **`claude_cli` — "Claude (abbonamento)"**: the subscription through `claude -p --output-format json` (same
  `CLAUDE_CODE_OAUTH_TOKEN` as Forge; models: see «The list of the Claude models»). One CLI start per call (slower), usage
  limits shared with Forge; Anthropic's terms meant subscription login for ordinary Claude Code use, so this is a
  personal-use grey area chosen knowingly. Claude Code's tools are off (`--tools ""`, `--strict-mcp-config`, empty
  cwd); Oracle's loop stays in charge: the filtered tools are written in the prompt and Claude answers
  `<tool_call>{"name","params"}</tool_call>` blocks, parsed into tool calls. API keys are stripped from its env.
  Pictures and PDFs travel in the message (`--input-format stream-json`, answer in the last `result` line); `/api/llm/chat`
  uses it only for chats without `tools`.
- **Thinking**: chat mode quick → off, auto/thinking → low (CLI: medium), cot → high effort; the use-case setting
  `thinking = false` keeps it off. Claude's summarized reasoning is shown as `reasoning_content` (CoT also adds
  one prompt line asking a short «Steps:» recap). No embeddings on these providers.

### Local models: real context window, prompt cache, OpenAI-compatible servers

Dossier `docs/work/2026-10-10-oracle-local-context/`. Settings group **Contesto** (Themis, no env):
- **Window of the local model = the one set in its program** (`core/services/local_window.py`, dossier
  `docs/work/2026-11-12-context-and-shortcuts/`). There is **no window setting** (removed 2026-11-18, dossier
  `docs/work/2026-11-17-compact-outputs` v1.1): Oracle sends **no** `num_ctx`, so Ollama keeps the window the owner
  set there, and Oracle reads it back from
  `GET /api/ps` (`context_length` of the loaded model) after its calls (background, at most every 30 s; never
  blocks a call). Only when Ollama's own window is under 8192 (a bare install: 4096) Oracle asks for 8192 on every
  call, because an assistant with tools never fits under it and a cut prompt loses its rules without any error;
  it reads Ollama's own value again every 6 h, in case the owner raised it. Before 2026-11-12 a setting defaulted to
  8192 and was always sent: it silently replaced a larger window set in Ollama (64k → 8k) and prompts were cut.
  OpenAI-compatible local servers are read too: LM Studio `/api/v0/models` (`loaded_context_length`),
  llama-server `/props` (`n_ctx`), vLLM and Strata `/v1/models` (`max_model_len`, `context_length`, `meta.n_ctx`).
  **Cloud models** are read from the service too (`core/services/cloud_window.py`, background, cached 24 h): Gemini
  `models.get` → `inputTokenLimit`, OpenAI-compatible cloud `/models` → `context_length` / `context_window` /
  `max_model_len`. A service that does not declare it (Claude CLI, Anthropic, DeepSeek) uses its type's usual
  `CONTEXT_WINDOW`. One answer for every loop: `agents.providers.model_window(provider, model)` (chat, module
  agents, `/api/llm/usecases`, usage rows).
  `oracle.provider.ollama.keep_alive` (`30m`, `always` = -1) is still sent on every Ollama call (embeddings too).
  The window drives `TokenCounter`, `/api/chat/context` and auto-compaction (`oracle.context.compact_threshold`,
  0.8); the agent loop takes the window of the model that **answers** (`run_agent_loop(context_window=…)`), so a
  cloud model is no longer compacted at the size of the local one; a module agent's loop takes its own model's
  window the same way (`AgentRun.window_for`). Startup logs `event=ollama_context_config mode=runtime`; every
  read logs `event=local_window_read` / `event=cloud_window_read`.
- **Context gauge** (`/api/chat/context`): `window_source` (`runtime` · `service` · `floor` · `provider` ·
  `default`), `over_window`, and `breakdown` = what the last prompt was made of (system,
  tools of this turn, history, message, tool results), noted by the agent loop (`llm_stats.note_breakdown`) and
  scaled to the size the provider reported, so the rows add up to the total; `session_usage.by_model` = the
  conversation's calls per model, each with its own `estimated` flag. With `default` (window not read yet) the percentage
  is 0 and the site shows a dash: a starting value must not say that the chat is full. A local server that did not say its
  window is asked again after 5 seconds; one that lists a single model answers for any name.
- **Telemetry**: every call logs `event=llm_call_stats agent=<use case> prompt_tokens cached_tokens cache_hit_pct
  load_ms prompt_ms output_tokens tok_per_s`; `/api/chat/context` returns `runtime` = per-agent averages of the
  last 50 calls. Ollama reports only the tokens it had to evaluate (`prompt_eval_count`), so its cache share is an
  estimate (`cache_estimated: true`); OpenAI-compatible servers report it (`usage.prompt_tokens_details.cached_tokens`,
  llama-server `timings.cache_n`). Gemini (`usage_metadata`), Anthropic API and Claude CLI (`usage`, CLI
  `total_cost_usd` = API-equivalent cost) are recorded too.
- **Per-conversation usage** (2026-10-11, dossier `docs/work/2026-10-11-chat-mode-context/`): `/api/chat`
  binds its session id around the stream (`llm_stats.bind_session`, a contextvar set at every `next()`), so each
  LLM call of the turn adds to that session's totals (in memory, last 200 conversations, reset on restart).
  `/api/chat/context` adds `active` (chat provider: label, model, billing kind, its context window —
  `CONTEXT_WINDOW`/`BILLING` on provider classes, `agents.providers.runtime_info`) and `session_usage`; the
  used % is the last real prompt of the conversation when measured, else the estimate. WebUI shows it in the
  chat header gauge.
- **Cache-friendly prompts**: the model server reuses the KV cache only for a byte-identical prefix. Agent-loop tools
  are sorted by name; the per-request ACTION INTENT hint moved after the user message (dynamic part); the history
  window grows from a fixed first message up to N + N/2 messages and then jumps to the last N
  (`ContextBuilder.stable_window`, per session, in memory) instead of sliding every turn. **Prefix watch**
  (`core/services/prefix_watch.py`, 2026-11-18): at the first step of every turn the loop compares its fixed part
  (system prompt) and tool names with the previous turn of the same conversation and loop (`loop_label`: `chat`,
  `agent.<module>`); a change logs `event=prompt_prefix_changed where=<section|tools> kept_chars of_chars detail`,
  so whatever breaks the model's cache can be found and moved below the fixed part. Log only, in memory.
  Per-message lines (current date and time, action/advisory/skill hints, domain and reasoning hints, the client's
  presence/awareness/quoted/voice lines; for module agents the owner's message and the time) are **turn notes**
  (`run_agent_loop(turn_notes=...)`): they go after CONVERSATION HISTORY, just before USER, never in the system part.
  In classic mode the tool list still follows the domain of each message, so a domain change re-reads the prompt;
  agents mode keeps the same tools every turn.
- **Context editing**: when a loop prompt passes 50 % of the window, tool results older than
  `oracle.context.tool_result_stub_after_turns` (2, 0 = off) become a one-line stub (no LLM call).
- **Shaped tool results** (dossier `docs/work/2026-11-17-compact-outputs`): every tool result goes through
  `hestia_common.compact_output.shape` (empty fields out, same-shaped lists as tables, compact JSON, «showing N of M»,
  error items kept; logs head + errors + tail). Budget `agent_loop.tool_result_budget` = 4 % of the answering
  model's window (floor 800, ceiling 24,000 chars; 16k ≈ 2,000); no setting. A shortened result says so and gives `result_more(ref="rN", part=2)`:
  a turn tool (always present when the turn has tools) that reads the whole copy kept for the turn, no new call to
  the module. Stubbed old results point to it too. **Limits next to the result** (`agent_loop.result_limits`, every reading tool of
  every module, the external engine too): a list says which filters it was called with («not everything»), an empty one that
  it does not prove the thing does not exist. **One answer**: the text written after the tools is the answer; the final prompt is
  asked only when it is empty. The `thinking` frames of a tool carry its `title`. Prompt JSON (module entities, notification payloads) has no indent.
- **Type `openai`** — "Compatibile OpenAI" (llama-server, vLLM, DeepSeek, OpenRouter): address in the provider
  (`…/v1`, default `llamacpp` = `http://host.docker.internal:8080/v1`), optional key `ORACLE_KEY_<NAME>`. Static prompt
  part goes in the system message; `cache_prompt` (setting `oracle.provider.openai.cache_prompt`) for llama-server;
  quick mode sends `chat_template_kwargs.enable_thinking=false`; native tools, SSE stream, images, `/embeddings`.
  A computer that is off is passed over after 5 seconds (`llm_providers.CONNECT_SEC`, Ollama too): only the answer has
  the whole timeout.
- **Strata** (dossier `docs/work/2026-12-31-strata`) — a type `openai` block (`llm_providers.is_strata`: its name or its
  port) on the computer with the graphics card, never on the Raspberry. No key is needed when the PC's firewall lets in
  only the Hestia computer; one that is set is typed on the page Models (the program is shown as «It wants its key»). The chat mode becomes its `reasoning_effort` (quick `none`,
  automatic `low`, thinking `high`), because without one it thinks at the highest at every answer. It has no embeddings:
  the memory search stays on its own model (Ollama). `tools/model_bench` compares its models on Italian requests with
  Oracle's real tools.
  With no video memory left (a game, a video program) it says «ready», keeps the line open and never answers: its answers
  are read in pieces, and no first piece in 20 s plus the time to read the question (`_first_piece_sec`) = `Silent`: the
  next model answers and Strata rests two minutes (`llm_chains.rest`), like a computer that is off.
  A model that gets stuck on the same words (Muse did it for 55 minutes) is stopped after about 2,000 characters
  (`agents/providers/endless.py`, every provider read in pieces), or 1,000 letters when only the marks between the words change, and no answer lasts more than ten minutes from its first
  piece (`ANSWER_SEC`): the next model answers and the stuck one rests two minutes.
  «Stop» reaches a model at home (Strata, llama-server, Ollama) while it writes: inside a live turn its answer is read in
  pieces and `live_turns.check_stop()` closes the connection at the next one (`Stopped`, not an `Exception`: no other model
  is asked). The same check lets the owner's turn take the card from a background call on Strata, as on Ollama.
- **Type `llamacpp`** (brainstorm D17, `agents/providers/llamacpp.py`) — llama-server with **slots and saved
  context**: default provider `llamacpp` = `http://hestia_llamacpp:8080/v1` (compose service `llamacpp`, profile
  `llamacpp`, off by default). Each chat session gets its own slot (`id_slot`, LRU over
  `oracle.provider.llamacpp.slots`; slot 0 = calls without a session); the evicted session's KV cache is saved
  (`/slots/{id}?action=save`) and restored when it comes back. Needs `--slot-save-path` (a refusal turns saving off,
  `[🔄]` logged). `/health` probe cached 30 s: the default chains `fast`, `strong`, `code` start with it and
  skip it at once when it is off, so Ollama answers as before.

Host tips (Ollama env on the PC, infrastructure, not managed by Hestia): `OLLAMA_FLASH_ATTENTION=1` +
`OLLAMA_KV_CACHE_TYPE=q8_0` (about half the KV memory → bigger context in the same VRAM); `OLLAMA_NUM_PARALLEL=2`
gives the classifier/memory calls their own slot so they stop evicting the chat prefix (costs VRAM per slot);
`OLLAMA_CONTEXT_LENGTH` = the same num_ctx for any client that uses Ollama's `/v1` endpoint directly (no per-request
num_ctx there). llama-server example: `llama-server -m model.gguf -c 16384 -fa --cache-reuse 256
--port 8080` (+ `-md draft.gguf` for speculative decoding); vLLM: `vllm serve <model> --enable-prefix-caching`.

## Export and import of memories (`/api/transfer/*`, dossier `docs/work/2026-10-20-import-export`)

One section `memories` (`core/services/memory_transfer.py`): active long-term memories (preferences, facts, skills,
commitments) — never `conversational_history`, chats or sessions (Marko 2026-10-20). Archive ids differ between two
Hestia, so a memory is matched by class + normalized fact; imported ones are marked `extra_data.imported`.
Rows of the domain `user_controls` in a copy made up to 1.0.3 are skipped: nothing ever read them.
«Replace» deactivates the memories that are only here. Settings travel through Themis.

## Claude Code / Codex CLIs in the image

Claude Code CLI is installed by default (`ORACLE_INSTALL_CLAUDE_CODE=0` for a slimmer image) and used only when
`CLAUDE_CODE_OAUTH_TOKEN` is set; Codex only with `ORACLE_INSTALL_CODEX=1` (external brain mode, `codex login`).

### The list of the Claude models (2026-12-24, dossier `docs/work/2026-12-24-clear-model-choice`)

No model name of Claude is written in the code. With an API key the list is the Models API. With the subscription it is
what the `claude` program answers in the handshake of its streaming protocol (`core/services/claude_program.py`): no
message, no tokens, kept for an hour; when it does not answer, the last list read, else the short names. The program knows
only the models of its own version, so: the image is built with the newest one (`CLAUDE_CODE_VERSION`, passed by the
release), and Oracle keeps a newer copy in `data/claude-code` (another folder with `HESTIA_CLAUDE_FILES`) when there is one (npm registry, looked at when a list is
opened, at most once a week, or with «Update the list of models»; about 300 MB, only with 2 GB free, used only after it has
started, the older copy removed). Every call of the program goes through `claude_program.path()`.

### Names people read

`core/services/model_names.py` gives the name of a model («Opus 5.6»), of a service and of a use; `/api/ui/*` answers
carry them as `*_label` beside the ids, and the pages show only those: ids, chain names and session ids never reach a page.

## Page «Models» (dossier `docs/work/2026-12-24-clear-model-choice`, `core/services/model_choice.py`)

The one place where models are chosen, `<oracle-models>` (`ui/src/models.ts`), in Settings and inside the guided setup.
One row per job (`JOBS`: talking, hard questions, code, photos and documents, what it does on its own, finding memories), each
an ordered list of models from any service or computer: order, removal and settings (how much a model thinks) always in
sight, what does it now when the first is out; only «Add a model» opens. There, outside the setup, «What uses this list» shows the uses, and one of them can get a list of its own (chain `use.<use>`).
The connected services, each with settings and removal: key or code, name, address, try, disconnect, connect another (`PRESETS`, a program
found at home or on another computer, any address of the OpenAI standard). A program at home that is off is not «ready»
(`llm_providers.awake`, asked at most every 10 s, only for the pages). Every change is saved at once.

**Limits and busy card** (`core/services/service_rules.py`, setting `oracle.service_rules`, dossier `docs/work/2026-12-31-service-limits`):
in the settings of each service (rows of the SDK `<hxk-limits>`, shared with the page Voice), read and written at `…/services/{name}/rules`. Claude tells the percent of its session
and week at every answer (`--output-format json --verbose` → `rate_limit_event`); free services count requests a day per
model (Groq tells them in its headers), paid ones the dollars of the month; counts restart from Archive. For a program at
home Atlas tells who holds the graphics card: `next` · `wait` · `force`. `llm_chains.usable` applies all of it;
`llm_chains.wait_card` makes background work wait. When only the owner's rules stop every model, `/api/chat` answers with
a question (`service_rules.question`) and the answer sends the same message again.

In words («for the code use Opus, then Gemini»): tool `models_choose` proposes the new list through Themis and the owner
confirms on the card; `models_in_use` says what answers now and what could be chosen.

**A new home** (`core/services/model_start.py`): the lists nobody touched fill themselves from what is connected, a
suited model for each job (Claude: Sonnet, Haiku in the background, never the biggest; a service's own light and strong models, the local model that fits the
computer; background work on the graphics card from 8 GB, then the services with a free part; one memory model only). It runs when the setup opens and when
a service passes its try. A list chosen by the owner, before or now, is never touched. A job nothing connected can do on
this computer stays without a model: a 4 GB Raspberry Pi never downloads 6.6 GB it cannot run.

## WebUI plugin: Cervello (core module, Sistema section)

Places (2026-11-27, dossier `docs/work/2026-11-27-webui-rethink`): **Memoria** and **File condivisi** (the old
«Documenti») are `place="assistant"` (rail button with the assistant's name); **Cervello** stays in Settings › System.

Icons, never emoji (DESIGN-SYSTEM rule, `docs/work/2026-10-20-icons-in-clients`): `<hxk-icon name tone>`. Tool chips: failed x; key set check (success).

Oracle ships its inside view on the client plugin contract (`hestia_common.plugin_client`, `kind="core"`; SPEC
`docs/work/2026-10-18-core-modules-and-external-mcp` §A2). Declared in `app/main.py`, bundle `ui/` (Lit, SDK kit) built in
the Docker image (Node stage → `/ui/dist/webui/oracle.js`, outside `/code` because of the dev mount; infra env
`ORACLE_UI_DIST`). `api_prefix` = `/api/ui/` (Oracle's routes are spread over several prefixes, so the page reads three
small `/api/ui/*` views instead of calling them directly). The Hub registration carries `ui_manifest`/`ui_version`.

| Kind | Id | What |
|---|---|---|
| page (order 119) | `models` → `<oracle-models>` | The page Models, above |
| page (order 120) | `brain` («Consumption») → `<oracle-brain>` | Tabs **Attività** · **Uso** (`<oracle-usage>`: rows from Archive per module — calls, calls/hour, tokens, cache %, largest prompt vs window, avg time, cost, fallbacks/errors/quota —, calls per day, conversations → their calls, which chain step answered). Attività: KPIs of today, last 40 turns (route rapida/conversazione/agente, client, domains, tools — failed in red, writes in amber —, provider · model, ms, calls/tokens/cost of the turn), tokens per day (14 d) + cost line, today per use case/model, rolling stats per use case (prompt size, cache hit, token/s, load), Claude Code (ready or why not, runs). Auto-refresh 30 s; Oracle down → «Oracle non raggiungibile» |
| widget | `uso-oggi` → `<oracle-usage-widget>` (s/m/l) | «Uso modelli oggi»: calls, tokens, cost, top models; opens Cervello |
| page (order 121) | `documenti` → `<oracle-documents>` | Ported from the built-in WebUI page (SPEC §A4). Documents in Archive (title, file, type, size, passages, uses, summary, domain, tags), domain chips, semantic search (the chat's `DocumentRAG`, passages with distance), *Aggiungi file* (SDK `host.upload`, ≤ 8 MB from the browser and ≤ `oracle.documents.max_archive_mb`; archived in background like a chat attachment, the page polls until it appears), *Tieni per sempre* / temporaneo, delete, *Chiedi a Hestia*. Oracle/Archive down → «Oracle non raggiungibile» |

Data sources of the Attività tab (all in memory, reset when Oracle restarts — an inside view, not an audit log; the
Uso tab reads the rows kept in Archive):
- `core/services/activity_log.py` — ring of the last 200 finished chat turns, written at the three `chat_done_summary`
  points of `OracleEngine.chat` (the turn's usage = delta of `llm_stats.session_usage`). Message preview ≤ 80 chars.
- `core/services/llm_stats.py` — besides the rolling window per use case, daily totals per (use case, provider, model)
  for the last 31 local days (`daily()`).
- `core/services/claude_code_runner.py` — last 20 runs (`runs()`); a finished run with `usage` also goes into the daily
  totals as use case `claude_code`.

## Assistant presence

Every user chat (text and document, see the rule above) pings Chronos presence (`<client>`, forced) and reads the state from before the ping: if `chronos.presence.oracle_context_line` is on, the system prompt gets one line (state, last interaction, notice) and «Rispondi breve.» when `chat.style=brief`. Code: `app/core/services/oracle_presence.py`.

## Tests note (2026-10-29)
Tests that stub the chat engine replace `main.engine` with their own `MagicMock` (via `monkeypatch.setattr(main, "engine", …)`) instead of patching attributes of the shared one: other test modules may leave it spec'd, which made `test_chat_endpoint_composes_queued_batch` depend on test order.

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Assistant»; the brain page is «Requests and models» («What the assistant does: requests, models, tokens»); widget offline text «Assistant not reachable».

## Guided setup «Models» (`core/services/llm_setup.py`, dossier `docs/work/2026-10-30-one-click-setup`)

The setup shows the page Models itself, so the choices are saved there at once. What it is made of:

- `runtimes(vram_gb, hosts)`: the programs for local models at home, found by asking their usual port on the same host as
  Ollama (`host.docker.internal`) and on each other computer of `hosts` (e.g. Hestia on a Raspberry, the models on the
  PC): Ollama (11434), Strata (its app 47831, shared on the home network 47832; started from the terminal 8080, told from
  llama.cpp by its `/health`), LM Studio (1234), Jan (1337), llama.cpp (8080), vLLM (8000). Hestia keeps no model list for them:
  the program knows. `CATALOG` (no video card → `gemma4:e4b`; 6–11 GB → `qwen3:8b`; 12 GB+ → `qwen3:14b`) holds the
  advised ones (`recommend`), none when the memory cannot hold it.
- `test(provider)`: spends no tokens: it reads the service's model list with its key (Gemini `v1beta/models`,
  OpenAI-compatible `/models`, Anthropic `/v1/models`); 400/401/403 = «The key is not valid.», 429 = works but out of
  quota. Only the Claude subscription gets one tiny real call, on its lightest model.
- `POST /api/llm/setup/reload-keys` (round 6): Oracle re-reads the `ORACLE_KEY_*` lines of its own `.env`
  (`Hestia-Oracle/app/.env`, `llm_providers.reload_keys` → `hestia_common.env_keys`) into its environment and answers
  the names that have a value (never a value). Hephaestus calls it right after writing a key, so a key is tried in a
  second instead of re-creating the container; also run at startup.
- `POST /api/llm/setup/apply` (`model_start.confirm`): «Next» of the setup. Refused, in words, when nothing could answer
  the owner; else the local models chosen and not here yet start to download, and `detail` says who answers.
- `POST /api/llm/setup/pull {model}` / `GET /api/llm/setup/pulls`: Ollama downloads through
  `hestia_common.downloads` (source `ollama`, progress summed over the layers, state `data/downloads.json`), also at
  `/api/downloads` (pause, resume, retry, cancel; «Delete» = Ollama `/api/delete` to free space). Idempotent per
  model; a model Ollama already has (also one made from a Modelfile, which is on no registry) is answered «fatto»
  without a job; a missing model or a full disk is a final error in plain words. Tools `models_downloads`,
  `models_download` (Telegram «Download»).
- **A model that is not on the computer** (2026-12-24, seen on the Raspberry): `llm_providers.available(provider, model)` asks
  Ollama which models it has (kept 30 s); a missing one reads «not on the computer yet: download it» and its step is
  skipped, instead of «available» and a 404 on every call. An Ollama that does not answer is tried as before.
- **Recommended memory models** (`model_library.recommended_memory`) follow the computer: light first on a small one, `embeddinggemma:300m` on a PC, the large Qwen ones offered (never first) with a graphics card.
- **Any local model** (`core/services/model_library.py`, dossier `docs/work/2026-12-24-any-local-model`): Hestia keeps
  no list of what can be downloaded, it reads it live. `GET /api/ui/models/library?q=&use=chat|embedding&provider=&url=`
  → `{models: [{name, text, use, sizes, source, exact?}], recommended?, detail}`: the search page of the Ollama library
  (memory: its embedding filter) and Hugging Face's GGUF models; without text the most used ones that the computer can
  hold and the `recommended` ones (`RECOMMENDED_MEMORY`, `llm_setup.CATALOG`; size read live). A whole name, `ollama pull
  x` or the address of a model's page is recognised (`clean_name`) and comes first, or `detail` says that it does not
  exist. `GET …/library/versions?name=` → `versions: [{model, tag, size_gb, default, fit}]` (Ollama's tags page, else the
  registry manifest; the GGUF files on Hugging Face, with the part that sees pictures counted), 404 with the reason.
  `fit`: `ok` · `slow` (bigger than the graphics card) · `heavy` (size × 1.2 + 0.3 GB is more than the memory less 2.2 GB
  kept for the system and the modules) · `disk` · empty = computer unknown; memory, card and free disk come from
  Hephaestus `/api/setup/state`, and only for the Ollama of this computer. `POST …/library/downloads {model, use,
  provider, url}` = `setup/pull`, `GET …/library/downloads`, `POST …/library/downloads/cancel {id}`. Only ollama.com,
  registry.ollama.ai and huggingface.co are called, with a checked name; answers are kept ten minutes.
- `setup/pull` also takes `provider` (any Ollama block) or `url` (an Ollama found on another computer, port 11434) and
  `use`: once downloaded, Ollama's own capabilities say when a model cannot do what it was chosen for. A model deleted
  by hand is downloaded again. Tool `models_search` (chat and Telegram): names, or with an exact name sizes and fit.
- `recommend()` preselects no chat model when the memory cannot hold it (a 4 GB Raspberry Pi: the cloud answers).
- Vectors (`_fit_embedding`): Archive's column is 768 wide; longer ones are cut and normalised, shorter ones
  (all-minilm: 384) are normalised and completed with zeros, which leaves the similarity as it was. A text longer than
  the model reads is cut by Ollama (`/api/embed`, `truncate`).
- `GET /api/llm/setup/machine` → `{address, label}` and `POST /api/llm/setup/machine {address, name}` (2026-10-31,
  page «Machines»): the local provider `ollama` points at a satellite's Ollama (`http://<address>:11434`, label
  «Ollama (<name>)») in `oracle.providers` through Themis (actor user); empty address = back to this machine's own
  (infrastructure env). The chains do not change: the same local models now run on that video card.

## Who answered and when you wrote (dossier `docs/work/2026-11-13-sidebar-and-chat`)

- The `final` frame carries `model`: the model of the last counted call of the conversation (`llm_stats.last_model`).
  It is saved with the answer in Archive (`chat_history.model`) and returned by `/api/ui/chats/{id}/messages`; clients
  mark where it changes (WebUI divider, Telegram line).
- In the history the model reads, every message of the owner starts with when it was written:
  `User [Thu 6 Nov 21:14]: …` (`ContextBuilder.message_stamp`: owner's time zone, fixed English names). The answers
  carry no time. History compaction never rewrites a message (see «Compacting a chat»).
- `DELETE /api/ui/chats/{id}`: the owner deletes a conversation (Archive `DELETE /chat/sessions/{id}`) and its saved
  training turns are dropped (`turn_trace.forget_session`).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: every hidden line is English: turn guards, loop guard and its check, conversation goal and its tools, queued messages, agent loop notes, question resume, memory notes, image description, payload summary, module manual tool and the default file messages (with no words from the owner the answer follows «Language»). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): texts and page descriptions that spoke of «Hestia» as the assistant use the chosen name (`{assistant}`).

### Page pattern (2026-11-28)

Memory, Brain and Shared files use the shared page header and empty state; people texts say «Not available», never a module name. Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

### Search everything (2026-11-28)

Three providers for the WebUI «Search everything» box (`hestia_common.search`): `GET /api/ui/search/chats` (conversations whose title or messages hold the words, Archive searches the text; opens the conversation), `/api/ui/search/memory` (what the assistant remembers) and `/api/ui/search/files` (shared files by name, title, summary, tags). Dossier `docs/work/2026-11-27-webui-rethink` piece 3.

### External mode never refuses the chat (2026-11-28)

With brain mode «External» and the agent logged in, `/api/chat` no longer answers 503 «no model available» when the general chain has no usable step (the agent answers the turn); `/health` reads `models: ok`. Settings › Assistant › Models: providers, chains and uses open the Models tab (`?tab=models`), help texts in plain words. Dossier `docs/work/2026-11-28-real-test-webui-fixes`.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: help on «If the external agent does not answer»; thought suggestions and development timeout labels without module names.

**2026-12-14 settings cleanup step 2 (`docs/work/2026-12-14-settings-cleanup`)**: «External agent model» is a `model` field with suggestions (Sonnet, Opus, Haiku, Codex models; any name accepted). Timeouts, caches, experiments and the other developer knobs are `technical`. The documents audio use is labelled «Documents · audio».

**2026-12-14 settings cleanup step 3**: Presets on «Models»: Saving / Balanced / Best (agents per answer, previous messages, today's agenda in the context).

## Compacting a chat (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
`POST /api/chat/compact` takes `session_id` in the query or in the body (tools send the body).
One path for the button and the automatic one (2026-12-23, dossier `docs/work/2026-12-23-full-review`,
`ContextBuilder.run_background_compaction`): the model summarises everything but the last messages, Archive puts the
summary in their place for the model only (`POST /chat/history/{id}/compact`), the reopened chat still shows them all.
The summary stays on top of the context whatever `history_messages` says. No answer from the model = nothing changes.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

The step «rereading the conversation» shown while the assistant works is in the owner's language like the others.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.4)**: the page «Memory» is gone, the memory is shown by «What I know about you» (module of the reflection). New `POST /api/ui/memory` and `PATCH /api/ui/memory/{id}`: a correction is a new row (its embedding follows the words), the old one is retired. The search opens `athena:known`.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). The type of an attached file comes from `hestia_common.file_kinds` (name first when the browser or the phone does not know it), for the chat, the Documents page and Telegram. A model that reads only text gets the words of the file (`with_file_text`) or refuses: never an answer about a file it did not open; a file nobody could read is not archived, and the Documents page says which one. `documents.search` in the chat looks in every document kept, whatever the conversation it came from. A store that does not answer is an error (memories, documents, records, controls), never «nothing known». The owner's controls keep one active row; `[CONTROL]` rows are never shown or used as memories. Module map: when the Hub does not answer the last known one stays. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. the standalone compose of the module builds again (from the repository: the shared code lives outside its folder). No model available = 503 on every endpoint that needs one; a card whose action failed stays open; `cancel` tools ask like the deleting ones. `GET /api/feedback` and its export are 502 when the Archive does not answer. A tool called by its name opens its module when the message had not (`run_agent_loop(open_tool=…)`).

**2026-12-24** (dossier `docs/work/2026-12-24-nothing-lost`): the preferences reach the model with the most important first (`memory_service.by_importance`). The «user controls» (service, prompt, `/api/user/controls`) are gone: they were saved with a model call and read by nobody; when the assistant may write is «Do not disturb» and her agenda, both from the chat.

**2026-12-24** (dossier `docs/work/2026-12-23-github-notices`): an unexpected error is answered with `hestia_common.errors.why`; its whole text is only in the log.

**Port** (2026-12-24): published on `127.0.0.1` only. It answers to Hestia's containers and to the computer where it runs, never to the home network (`docs/ARCHITECTURE.md`, «Ports»).

**2026-12-24** (dossier `docs/work/2026-12-24-memory-by-meaning`): every memory counts, not the first 10.
- `memory_service.choose(message, previous, areas)` → the memories of a turn: the «general» ones (how to treat the owner,
  who they are; at most 15) in the fixed part of the prompt, those that **fit the message** next to it with the count of the
  others. Fitting (`memory_relevance.py`) = similarity ranked by Archive; the bar is measured on the memory model in use with
  ten built-in pairs (`Scales`), never a fixed number. The areas Oracle saw in the message are read with it («what do I put
  on» + wardrobe), a message of a few words with the one before it. Quick answers, the external agent and the module agents
  use the same choice.
- No model answering: by words, then the most important ones (`[🔄] event=memories_by_words`).
- `memory.search` / `memory_recall`: by meaning first, then by words.
- Areas (`preference_domains.py`): the nearest description, plus those as near; `oracle.memory.domain_threshold` is gone.
- Opening phrases (`embedding_phrases.py`): a question and a text go to the model with the phrase its authors publish; the
  vectors made with them are tagged `provider/model#p1`. `POST /api/embed` takes `side`: `query` | `document`.
- `memory_vectors.VectorKeeper`: memories, passages and documents without a vector of the model in use get it in background
  (start of Oracle, a chat turn; no timer), so the model can be changed at any time. It stops when the model does not answer
  (`[🔄] event=memory_vectors_paused`) and goes on at the next turn. Skills learned by Athena keep their vector.

**2026-12-25** (dossier `docs/work/2026-12-24-clear-model-choice`): the limit of the Claude subscription is recognised by `hestia_common.claude_limit` («You've hit your 5-hour limit · resets 4:20pm (Europe/Rome)»): the pair is paused until the hour Claude says, and «Save and try» counts it as a working access.

## Models: true results, reasons, progress (2026-12-31, dossier `docs/work/2026-12-31-faults-of-1-2-0`)

`llm_providers.note_key(name, good)` keeps what the service said of its key (a test, a 401 while answering, a real answer): the row of the service and its steps say the same as the test, until the key changes or it answers.

- A model pulled from a page ended as «failed» though it was there: the check after the download used a name never imported
  (every user of 1.2.0). A test takes a pull to its end; `tools/governance/check_undefined_names.py` stops the same kind of fault.
- Ollama is tried by reading its list, not by calling a model that may not be there: `empty: true` = it answers, no model to chat with yet.
  A 404 of a service = the model is missing, and says which one.
- `ChainExhausted.said`: when no model answers, one reason per service (limit used up and until when, key refused, off).
- A pull that stops says why (disk full, connection broken, file damaged) with «Try again» in its row; speed, size and time left in the
  same line for every download (`hxk` `downloadLine`).
- A saved key goes to the page as its last four characters (`key_hint`); a refused one stays in its field.

### Model and level of one conversation, steps with what was found, dictation (2027-01-01, dossier `docs/work/2027-01-01-usable-chat`)
- **Model and level** (`core/services/thinking_levels.py`): `oracle.chat.model` (`service/model`) and `oracle.chat.thinking`, scope session.
  The model picked goes FIRST in the list of that conversation only (uses `oracle.general`, `oracle.reasoning`, `oracle.code`), the
  others stay behind it. `levels(provider, model)` holds only levels the model really has (told by Claude's program and by Ollama,
  else from the documentation of the service); another model takes the nearest one; a level the service refuses is not sent again.
  `GET /api/chat/models?session_id=&client=` = `{models, pick, automatic, now, level_labels}`.
- **Steps** (`core/services/tool_steps.py`): the `thinking` frames of a tool carry in `metadata` what was `asked`, the `result` as the
  model read it, `writes`, and `shows` = the module's `display` block (title, things, pictures, page to open). They reach the
  client while she works, also with Claude's program as the agent, and are saved with the answer. The model never reads `display`.
- **Dictation** (`core/services/dictation.py`, use `oracle.dictation`): `POST /api/chat/dictation {text, session_id}` →
  `{text, changed, said}`: names, commas and repetitions put in order with the last messages beside. An answer too different, late
  or missing leaves the owner's words.

### Models: finished actions close, programs come back, real cost (2027-01-01, dossier `docs/work/2027-01-01-models-and-voice`)
- The page is the SDK's `ModelChoice` (`<oracle-models>` gives address and words), the same as the voice. A good try closes the window and marks
  the row; «Update the list» shows the models found there; a tap on a model changes it in place; an empty list says why and what to do.
- **Programs at home**: Ollama is offered again after its removal and keeps its type; llama-server only when it answers or is in a list.
- **A service without key** is not available and never called; one that is not reachable rests two minutes with all its models.
- **Level per model**: `thinking` of a step takes a level the model has; the level picked in a conversation wins.
- **Keys**: `model_choice.key_steps` says what to choose when the key of each service is created.
- **Cost elsewhere** (`core/services/price_list.py`, `GET /api/ui/usage/elsewhere?days=`): the tokens of the period, conversations and own work
  apart, at the price of each pay-per-use service, cached tokens counted, per day and month. Prices carry the day they were read (`READ_ON`) and
  the page they come from; «Model prices» (`oracle.pricing`) corrects them. `llm_usage.price` uses the same list.

**2027-01-01** (dossier `docs/work/2027-01-01-a-build-for-every-change`): messages say what happened without naming Docker or Ollama; the name of the program stays only where the owner chooses it.

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): the blocks of the page activity sit on the WebUI's shared grid (`<hx-board>`): the owner moves and resizes them with «Arrange the blocks».
