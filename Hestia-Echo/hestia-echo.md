# Hestia-Echo 🎙️

**Role:** Voice — the only module that listens (speech → text) and speaks (text → speech), for files and streams,
for every client. Built like Oracle a blocchi: named providers, chains, uses declared by modules, external mode.
**Node:** main host (local engines want the CPU/GPU of the PC)
**Stack:** Python · FastAPI · ffmpeg · faster-whisper · Piper · Kokoro (onnx) · Docker · WebUI plugin bundle (Lit, `ui/`)
**Port:** 19021 · Core module (`kind="core"`, page «Voice» order 125) · Dossier: `docs/work/2026-10-20-voice-module/`

---

## Responsibility

- **Listening** (`listen`): audio of any format (ogg/opus from Telegram, webm from the browser, mp3, wav, m4a…) → text.
- **Speaking** (`voice`): text → audio (`ogg_opus` for Telegram voice notes, `mp3` for browsers, `wav`, `webm`).
  **Language follows the conversation** (Marko 2026-11-07): the text to speak is read in its own language
  (`core/lang.py`, langdetect; short or unsure texts keep `echo.language`, Italian when it is `auto`), and a local
  voice of another language is swapped for that language's voice of the same kind (Kokoro: `if_sara` + English →
  `af_heart`; Piper: `PIPER_BY_LANG`, downloaded on first use); a language the engine has no voice for is an error,
  so the chain moves on. A program at home (Chatterbox…) gets `language` in the OpenAI request. Listening with
  `auto` lets Whisper recognise the language. A `say` stream fixes the language on its first long sentence.
  Before speaking, the text is made speakable (markdown, links, code and emoji dropped; very long texts cut at
  `echo.voice.max_chars` with « The rest is in the text»).
- **Streams in blocks**: `listen` (microphone in chunks → partial text, trailing silence for the end of a turn) and
  `say` (text while it is written → audio sentence by sentence). Live mode on every client is Oracle (the same chat,
  the same models) + Echo. **No external live service** (no OpenAI Realtime, no Gemini Live): Marko's decision.
- **Keeping audio** (rule: never throw away what cannot be made again): Marko's recordings are never deleted
  automatically; generated audio is kept while useful and made again from the text.
- Nobody else calls speech engines: Oracle's documents, Telegram, WebUI and Hermes all go through Echo
  (`hestia_common.voice_client`). Whisper left Oracle.

## Blocks (Themis settings, page «Voce → Motori»)

- **Providers** `echo.providers`: name → `{type, label, url, options}`. Standards (`app/core/standards.py`):
  `whisper_local` (faster-whisper, ascolto), `piper` (voce), `kokoro` (voce, voices `if_sara`, `im_nicola`), `openai`
  (any OpenAI-compatible audio API: OpenAI, Groq, a local speaches/LocalAI…), `google` (Cloud STT/TTS with key),
  `elevenlabs`, `wyoming` (Home Assistant's protocol: a Piper/Whisper on another machine). Every standard declares
  its own options (beam, initial prompt, speed, pauses, style…). **Keys only in env** as `ECHO_KEY_<NAME>`
  (e.g. `ECHO_KEY_GROQ`), never in Themis.
- **Chains** `echo.chains`: name → `{label, direction: ascolto|voce, steps[{provider, model, voice, options}]}`.
  The first ready step is used; a step out of quota (429) is skipped until its reset (`Retry-After` or
  `echo.chains.cooldown`), «Try again now» clears it. Defaults: `listen` (Whisper locale small → Groq
  whisper-large-v3-turbo), `listening-precise`, `voice` (Kokoro if_sara → Piper it_IT-paola-medium), `voice-natural`.
- **Limits** `echo.service_limits` (`core/limits.py`, 2026-12-31): how far each cloud service may be used, set on its card
  (`<hxk-limits>`), never on a model or a voice. Groq tells the requests of the day (`x-ratelimit-*` headers), ElevenLabs
  the characters of its billing month (`/user/subscription`, read at most every 10 minutes, only when needed; a key
  without «User: read» = counted here); the others count minutes and characters of this month from the usage rows. At
  the limit the step is skipped (`limit`), as when its quota ends (`quota`); a number that is not known never stops
  a service. ElevenLabs' 401 `quota_exceeded` is a quota, not a wrong key.
- **Uses** `echo.usecases`: every module declares its uses in Hub capabilities `voice_usecases`
  (`hestia_common.voice_usecases.usecase(id, label, direction=, chain=, help=, mode=)`); the page chooses chain and
  mode per use. Undeclared uses still work on the default chain of their direction and are listed as «not declared».
  The page groups them under the name people read (`moduleLabel()`), never the module's own.
- **Mode** `echo.mode`: `internal` (Echo's chains) or `external` (one engine does everything, `echo.external.provider`
  + `echo.external.model`; Echo is only the door: cuts blocks, keeps audio, counts use). If the external engine fails:
  `echo.external.fallback` = `internal` (back to the chains) or `none` (say it does not work). Each use may override.

Declared uses today: `echo.test.*` (page «Test»), `oracle.documents` (audio in documents, chain `listening-precise`),
`telegram.voice_note`, `telegram.answer`, `webui.voice_note`, `webui.listen`, `webui.live.listening`, `webui.live.voice`,
`hermes.notification`.

**Small computer** (under 7 GB of memory and no graphics card, e.g. a Raspberry Pi; asked to Hephaestus at start,
`Blocks.small`): chains nobody changed become `SMALL_CHAINS`: listening = Groq (skipped without its key) → whisper `base`;
voice = Piper Paola. The setup catalog marks `base` and Paola as recommended and the heavy ones as too heavy; they stay
selectable. Memory measured (2026-12-24): about 110 MB with cloud only, 250 with Piper, 670 with whisper `base` too,
1.36 GB with `small`. So a «central» home has Echo from the version after 1.1.1; only Metis is left out.

## Keeping audio (Archive)

Bytes in Archive blobs (owner `echo`), index in Archive `/api/echo-store/records` (`kind=audio`, `ref_id` = message or
notification id, `parent_id` = session). Classes:

| Class | What | Kept |
| --- | --- | --- |
| `recording` | Marko's voice (voice notes, «Talk») | forever (opus 16 kbps); only Marko deletes them |
| `file` | audio sent as a document | like a document |
| `generated` | replies read aloud | `echo.audio.generated_days` after the last listen, then regenerated from the text |
| `notification` | voice of a notification | as long as its notification (dropped when superseded) |

Daily agenda job `echo.audio_cleanup` (04:30): expired generated audio, then the space rule `echo.audio.space_mb`
(oldest regenerable first). If recordings alone exceed the limit nothing is deleted: Marko gets one notice.
The same text for the same message is never generated twice (`text_hash`).

## Notifications in voice

Each module decides with its own setting `<module>.notifications.voice` (`hestia_common.reminders.voice_setting`; on for
Hercules, Hygieia, Wardrobe; off for Plutus and Scout). The event carries `_voice`; Hermes publishes the written
notification first, then asks Echo (use `hermes.notification`) and sends an `update` with `voice`: Telegram sends a voice
message replying to the notification (deleted with it), the WebUI inbox shows «Ascolta». The written notification
never changes.

## «Your voice»: voiceprint and personal dictionary (W4, dossier `2026-10-24-whole-cindy-brainstorm`)

- **Voiceprint** (Cindy 10, `app/core/voiceprint.py`): Marko records ~10 s once (page «Voice», Telegram «Registra la
  mia voce», tool `voiceprint_record`, at least 6 s of speech). Echo keeps a speaker embedding (WeSpeaker
  ResNet34 ONNX, downloaded on first use into `ECHO_MODELS_DIR/speaker`) in `echo-store` (`kind=voiceprint`) and the
  recording as a kept `recording`. On the uses in `echo.voiceprint.uses` (default the WebUI live listening) every 1.5 s
  window of speech under `echo.voiceprint.threshold` (cosine, 0.45) becomes silence **before** transcription and before
  the live end-of-turn check: the TV or other people neither enter the message nor keep a turn open. All windows
  muted → «I didn't hear your voice». No voiceprint = no filter; engine missing → audio unchanged (`[🔄]`).
- **End of turn**: live mode closes a turn after `echo.live.silence_ms` (1250 ms) of real silence of the owner.
- **Personal dictionary** (Cindy 17, `app/core/dictionary.py`): names and terms passed to every listening engine as
  a hint (Whisper `initial_prompt`, OpenAI `prompt`, ≤ 80 words). Words added by hand are confirmed at once; a
  correction of a transcript (`POST /dictionary/learn`, tool `voice_correction`) makes the new words candidates,
  confirmed after `echo.dictionary.confirmations` (2) corrections. Rows `kind=word` (id = normalised word).
  The hint always starts with the assistant's chosen name and the owner's name (personal settings), so a new
  name is written right from the first word; the setup «Ascolta» says «Hi, I am <name>» in the voice's language
  (`lang.sample`, dossier `docs/work/2026-11-16-name-everywhere`).

## Clients

- **Telegram**: a voice note becomes a chat message (transcript shown, then handled like typed text, recording
  kept); every reply has «Ascolta»; `/voice` switches spoken answers to voice notes on or off.
- **WebUI**: voice messages in the chat like any messenger (hold to record, release to send, slide left to cancel;
  with a mouse click to record, then bin or send), audio bubble with transcript; «Ascolta» under every reply;
  **Parla** (live): the browser notices start and end of speech (`echo.live.silence_ms`), streams the mic to `listen`,
  sends the answer to `say` while it is written and plays it sentence by sentence; speaking again interrupts.
- **Page «Voce»** (plugin): Prova (mic → text, text → voice, with provider and chain that answered), Motori
  (`<echo-models>`, the SDK's `ModelChoice` shared with the page Models: jobs with their ordered list, services with key and limits), Uso (operations, minutes, characters, cost from `echo.pricing`, errors by use and
  engine), Audio conservati (space by class, listen, download, delete). **La tua voce** (`<echo-your-voice>`, W7): record the voiceprint
  (≥ 6 s, a sentence to read, «Remove the voiceprint»), the personal dictionary (sure words and candidates «n of N»,
  add, remove with «Cancel»). In Prova «Fix the transcription» sends `{heard, corrected}` to `/dictionary/learn`.
  In Prova «Prepare the voice now» (`POST /models/prefetch`) downloads at once what listening and speaking need on
  this computer, with what it does written next to it (it was «Download the voices» in the WebUI Download page).

## Settings (Themis, `echo.*`)

`echo.providers`, `echo.chains`, `echo.usecases`, `echo.mode`, `echo.external.provider`, `echo.external.model`,
`echo.external.fallback`, `echo.language` (auto = follow the conversation), `echo.voice.max_chars` (1200), `echo.listening.max_seconds` (600),
`echo.live.silence_ms` (1250), `echo.chains.cooldown` (60 min), `echo.service_limits`, `echo.audio.space_mb` (2048),
`echo.audio.generated_days` (30), `echo.pricing`; group «Your voice»: `echo.voiceprint.threshold` (0.45),
`echo.voiceprint.uses` (`["webui.live.listening"]`), `echo.dictionary.confirmations` (2).

## API (via Hub `/route/echo/...`, prefix `/api/voice`)

| Method | Path | What |
| --- | --- | --- |
| POST | `/transcribe` | `{audio_b64, mime_type, use_case, language?, keep?}` → `{text, language, duration_s, provider, model, chain, mode, fallback, blob_id?}` |
| POST | `/speak` | `{text, use_case, format?, voice?, keep?}` → `{audio_b64, mime_type, duration_s, provider, voice, blob_id?}` (reuses kept audio of the same message + text); an answer under 0.2 s or with no sound (peak under `MUTE_PEAK`) is a 400 with the reason, never a mute file |
| POST | `/listen`, `/listen/{sid}/chunk`, `/listen/{sid}/end` | mic stream: open · chunk `{seq, audio_b64, partial?}` → `{partial, silence_ms, duration_s}` · end → like `/transcribe` |
| POST | `/say`, `/say/{sid}/text`, `/say/{sid}/end` | voice stream: open `{use_case, format}` · text `{delta}` → `{blocks[{seq, text, audio_b64, mime_type}]}` · end `{keep?}` |
| GET | `/live` | `{silence_ms, language, voiceprint}` for clients' live mode |
| GET, POST | `/dictionary` | personal dictionary: list · add `{word}` (confirmed) |
| DELETE | `/dictionary/{word}` | remove a word |
| POST | `/dictionary/learn` | `{heard, corrected}` → `{confirmed, candidates}` |
| GET, POST, DELETE | `/voiceprint` | status · record `{audio_b64\|audio:{data_b64, mime}}` (≥ 6 s) · forget |
| GET | `/standards`, `/providers`, `/providers/options`, `/chains`, `/usecases` | blocks and their state |
| PUT | `/blocks/{providers\|chains\|usecases}` | the page's edit, stored through Themis |
| POST | `/providers/{name}/key` | `{key}` typed on a provider's card (empty = removed): `ECHO_KEY_<NAME>` through Hephaestus, used at once, never returned |
| POST | `/providers/{name}/retry` | forget the quota state |
| GET, PUT | `/providers/{name}/limits` | how far a service may be used `{limits: {windows[{id, unit, label, used, max, limit, resets_at}], note}}` ({} = an engine of the house) · write `{limits: {id: number \| null}}` |
| GET | `/usage?days=`, `/recent` | use and cost |
| GET | `/audio`, `/audio/{id}?format=`, `/audio-for?ref_id=` | kept audio (list with space, one, the one of a message) |
| DELETE | `/audio/{id}`, `/audio?notification_id=\|message_id=` | delete one; drop regenerable audio of a removed notification |
| POST | `/audio/cleanup` | agenda job |
| GET | `/setup/catalog` | guided setup «Voice» (`core/voice_setup.py`): providers per direction, local first, with their models/voices (a cloud one once its key is there) and the chain's current first step; each provider has `note` (one line on what it is: Kokoro natural, Piper light) and each direction `steps` (the whole chain); `?hosts=` also looks on other computers of the house: speech programs found at home (Chatterbox 8004 and Kokoro-FastAPI 8880 through `/v1/audio/voices`, Speaches 8000 / LocalAI 8080 through `/v1/models` with speech models, Home Assistant's Wyoming 10300/10200 through `describe`) are listed as local with `found`, `url`; a block at a private address counts as local too; each direction has `programs` (free speech programs not found, offered to install with their site: Chatterbox, Kokoro-FastAPI, Speaches); Kokoro lists all its 54 voices, Piper every voice of its project (about 190, `voices.json` read once a day; without internet the usual ones), each voice with `lang` + `lang_label` (the setup filters by a language selector, names stay plain: «Sara»); «Ascolta» says a sentence in the voice's own language |
| POST | `/setup/reload-keys` | Echo re-reads the `ECHO_KEY_*` lines of its own `.env` (`Hestia-Echo/app/.env`, `blocks.reload_keys` → `hestia_common.env_keys`) → `{keys}` (names only): a key saved by the setup works at once, no container re-create; also at startup |
| POST | `/setup/test` | «Test» of a speech service `{provider}`: its list read with the key (no audio made) → `{ok, detail, models, voices, recommended {ascolto, voce}}` (preselected once the key works) |
| POST | `/setup/preview` | «Ascolta» on a voice chosen in the setup `{provider, voice, model?, text?}`: a short sentence spoken by that provider only (no chain, nothing saved) → `{ok, audio_b64, mime_type}` or `{ok: false, detail}` (a local engine not downloaded yet, a service without key) |
| POST | `/setup/hear` | «Test» of listening in the setup `{provider, model, audio_b64, mime_type}`: the recording heard by that provider only → `{ok, text}` or `{ok: false, detail}` |
| POST | `/setup/apply` | `{listen, speak}`, each a list of steps in order (one local engine, then cloud services; one object still accepted; a found program's step carries `url/type/label` and becomes a block) → `echo.chains` (the chosen steps first in `listen`/`voice`, the other providers' steps kept as fallbacks), then the local models are queued → `{queued, downloads}` |
| GET | `/library?q=&use=listen\|voice` | any other model or voice, read live from Hugging Face (`core/speech_library.py`, dossier `docs/work/2026-12-24-any-local-model`): faster-whisper models, Piper voices published by others; `installed` = the ids already here |
| GET | `/library/versions?name=&use=` | what a repository offers, size and whether it suits this computer (`hestia_common.model_fit`); 404 with the reason |
| GET/POST | `/library/downloads`, `/library/downloads/cancel` | the downloads; `{model, use}` starts one, `{id}` stops it |
| POST | `/models/prefetch` | queue the local models of the first local step of the «listening» and «voice» chains (guided setup «Voice», Download page) → `{queued, downloads}` |

A searched model's id says where it comes from (`owner/model` for listening, `owner/model/path/voice.onnx` for a voice): it
goes in the chains as any other `model` / `voice`, lives in `/models/whisper-library` or `/models/piper-library`, and is
downloaded again by itself if its files get lost. A listening model must be in the faster-whisper format (`model.bin`).
The same element of the brain's models (`<hxk-models>`) draws the search in the setup and under every chain of «Engines».

Downloads (`/api/downloads`, `hestia_common.downloads`, state `/models/downloads.json`): Whisper (source `whisper`,
faster-whisper's own download, no byte progress), Piper voices and Kokoro files (source `http`, resumable), the
voiceprint model. A model still missing on first use is downloaded through the same manager (`standards.fetch`),
so it shows on the Download page and the call waits for it.

`keep` = `{kind: recording|file|generated|notification, message_id?|notification_id?, session_id?, client?}`.

Audio plumbing note: ffmpeg writing WAV to a pipe cannot fill the header sizes (0xFFFFFFFF); `to_pcm16k`
rewrites the header and `wav_duration` counts the frames really there (bench 2026-10-30: a 2.5 s reply was read as
134217 s and rejected as «audio too long»). Local Whisper gets float samples, never a file: faster-whisper's own
decoding calls PyAV with an argument PyAV ≥ 14 no longer has (every transcription failed, same bench).

## Configuration (infrastructure only)

`ECHO_KEY_<NAME>` (keys of cloud providers, `Hestia-Echo/app/.env`; typed on the provider's card or in the guided setup, never by hand), `ECHO_MODELS_DIR` (`/models`, volume
`hestia_echo_models`, or the folder in `HESTIA_VOICE_FILES`: Whisper, Piper and Kokoro files are downloaded on first use or by `/models/prefetch`), `HUB_API_URL`, `TZ`.

## Tests

```
python -m pytest -q -m "unit or api or format" Hestia-Echo/tests
```
Fake engines and a fake Archive: chains and fallback, quota skip, external mode and its fallback, streams (partials,
silence, seq dedupe, sentence blocks), keeping (reuse, cleanup, space rule, warning, forget), endpoints, manifest;
`test_your_voice.py`: dictionary (add, learn to confirmation, hint in the engine options), voiceprint (enroll,
other voices muted, live cache, unchanged without print or engine).

MCP tools (Telegram + WebUI, section «Voice»): `voice_dictionary`, `voice_word`, `voice_word_remove`,
`voice_correction`, `voiceprint`, `voiceprint_record` (a voice note), `voiceprint_remove`.
Echo's Hub capabilities declare `owns_tool_domains: ["voice"]`, so Oracle's domain gate keeps these tools in chat
(without it they never reached the assistant; found on the real-model bench, 2026-10-30).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: tool descriptions are English (for the model). What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-14 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the module follows the personal setting «Language» (`settings.follow_personal()`), so the fixed texts it shows go out in the owner's language through `hestia_common.i18n.t`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

## Module agent (Oracle operating mode «agents», 2026-11-17)
The Hub registration declares `when_to_use`, `manual` and `title`: in Oracle's operating mode `agents` they are this module's agent (job area, rules, label in the clients), which works only with this module's tools. Dossier `docs/work/2026-11-06-modules-as-agents`.


## WebUI page (2026-11-28)

Page review (2026-11-28, `docs/work/2026-11-28-page-by-page-review`): the Voice page has the page pattern title line («Voce», «Come ti ascolto e come parlo») above its tabs, so on the phone nothing sits under the shell's menu button.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: help on «External engine», «If the external engine does not answer» and «Language»; mode options without the module name; «How much it must resemble your voice» is a slider «Tolerant ↔ Strict».

**2026-12-14 settings cleanup step 2 (`docs/work/2026-12-14-settings-cleanup`)**: `GET /api/voice/usecases/options` (listening uses) feeds «Where I recognise only your voice», shown as checkboxes. The engine cooldown and prices are `technical`.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): making a text speakable takes the same short time on endless brackets.

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): sizes and costs on the page follow the language's decimal separator.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). a recording no engine can hear is kept; the last words of a stream are spoken; code is never read; prices written badly never stop a voice; Whisper is loaded once; the Archive being away never stops listening; an unreadable audio answers 422, a missing recording 404. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. `Hub.ok` raises `HubError(503)` when nobody answers: 503 instead of 500.

### Tried with a real AI (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

`voice_dictionary` answers a `note` (which words are in use, after how many corrections one enters); the area names the dictionary of the owner's words.

**2026-12-25** (dossier `docs/work/2026-12-25-from-zero-and-power-cut`): Setup catalog: `free` marks the cloud services with a free part without a card (Groq, ElevenLabs), listed first; Groq is not offered as a voice outside English; other speech programs are not suggested on a small computer.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute»: when no voice answers, one reason per service (key missing, limit used up, still downloading). A saved key goes to the page as its last four characters (`key_hint`); a refused one stays in its field. Sizes from the SDK. The page tries a key right after saving it (`/setup/test`): a wrong one is told beside its field.

**2027-01-01** (dossier `docs/work/2027-01-01-usable-chat`): the text of `listen` is written while he speaks, beside the request (a slow computer writes later, it never holds the microphone). Only the part after the last pause is listened to again (`PARTIAL_*` in `core/service.py`), with the engine of this computer that comes first in the list; without one a cloud service is asked at most every 5 s, because it has few requests a day. The final text still comes from the whole recording.

### One page for models and voice (2027-01-01, dossier `docs/work/2027-01-01-models-and-voice`)
- **Doors** `/api/voice/models/*` (`core/voice_choice.py`): the same as Oracle's `/api/ui/models/*`, so the page Voce, the guided setup
  (`ctx.params.place = setup`, `only` = `listen` | `voice`) and the page Models are one SDK element, `ModelChoice`. Every change is saved at once
  (Themis `echo.chains`, `echo.providers`); a list nobody touched fills itself when a service is connected, free cloud first and a local one behind.
- **Voices** (`core/voice_catalog.py`): a readable name, woman / man, character (calm, lively, warm, serious) and a line in the owner's language;
  never an id as a filter. `best` marks the 3-4 advised ones among those that speak the owner's language; «Show all» holds the others. Nothing is
  chosen beforehand. «Listen» and «Try speaking» work before choosing (`preview`, `hear`).
- **Keys**: each service says step by step what to choose when its key is created, before it is typed. A refused key (test, or a 401 while it
  is used) is noted (`blocks.note_key`): its row and the steps that use it say so and are skipped, until the key changes or answers.
- **Minutes left** of ElevenLabs are beside the service and the list of its voices.

**2027-01-01** (dossier `docs/work/2027-01-01-everything-from-the-page`): where the browser gives no microphone (http from another computer) the recordings of this
page lead to `/secure`, the page of the site that solves it, and back.
