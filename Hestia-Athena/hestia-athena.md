# Hestia-Athena

Role: Proactive cognition and advisory strategy engine.

Athena is the "thinking brain" of Hestia. It runs a periodic observation-and-reasoning
loop: gathers system state, generates action candidates via Oracle LLM, scores them
through a relevance gate, and emits accepted actions to Hermes. Every thinking cycle
is archived for audit and client display.

## Two tracks (docs/work/2026-10-20-layered-reflection)

| Track | Reads | Produces | When |
|---|---|---|---|
| **Sistema** | Hub, Argus health/errors, Metis weak spots, settings, presence (no life data) | Hermes briefs, Forge hand-offs, setting proposals | idle cycles in window `athena.thinking` |
| **Vita** | only module **signals** + weekly metrics (Archive `signals-store`), details via `/api/module/context?topic=` | **observations** stored for the evening recap (never sent to Hermes), at most one setting proposal via Themis | once a day in window `athena.reflection` (default 18–20, before the recap) |

### Life reflection («Vita», `app/core/reflection.py`)
1. Read active signals (`hestia_common.signals_client.SignalReader`) and weekly series (26 weeks).
2. **Link** series of different areas: Pearson at lag 0 (same week) and lag 1 (the week after), closed weeks only,
   ≥ `athena.reflection.min_weeks` paired weeks and |r| ≥ `athena.reflection.min_correlation`. Numbers, not the model.
3. **Topics**: `high` signals, then links (strongest), then `warning` signals; at most `max_topics`; anything told
   within `repeat_days` is skipped (dedup on `topic_key`).
4. **Details**: `GET route/<module>/api/module/context?topic=<key>&budget=<detail_budget>` per signal topic; the
   normal context line of both modules for a link.
5. **Think**: one Oracle call, use case `athena.reflection` (chain `strong`), caveman prompt, same `AZIONE/TIPO/…`
   format plus `TEMA: T<n>`; kinds `observation` | `setting`.
6. **Gate** (same score and threshold). Accepted observations → Archive `signals-store` (`kind=observation`,
   `ref_id=athena`, `day`, `title`, `text`, `domains`, `topic_key`, `link`, `page`, `score`), outcome `observed`,
   at most `max_per_day` per day. Settings → Themis proposal (`setting_proposed`).
7. **Record**: thinking record with `track: "vita"` and `life{signals, links, topics, details, series}`.
Oracle down → record with `error`, nothing stored, no static fallback.

### Recap piece
Athena advertises `recap_endpoint` like any module: `GET /api/module/recap?day=` → `{module: athena, title: «Da tenere
d'occhio», icon: eye, order: 900, done: [{text, tone}]}` with that day's observations, or `{empty: true}`. The daily
recap (`app/core/recap.py`, dossier `2026-10-20-daily-recap`) collects it like the other pieces.

## Event contract
- Event type: `athena.focus_brief`
- Destination: Hermes `/api/events/ingest`
- Domain: cognition (or candidate-specific domain)
- Payload: brief + gate decision and component signals

## Gate factors
- urgency
- usefulness
- novelty
- interruption_cost
- confidence

Weighted score:
- 0.30 × urgency
- 0.25 × usefulness
- 0.20 × novelty
- 0.15 × confidence
- 0.10 × (1 − interruption_cost)

## Architecture (Phase 3)

```
┌─────────────────────────────────────────────────────┐
│                  Athena Runtime Loop                  │
│                                                       │
│  1. OBSERVE ──► Observer queries Hub, Archive, Argus │
│  2. THINK   ──► Strategist calls Oracle LLM          │
│  3. SCORE   ──► Relevance gate with retrospective    │
│  4. ACT     ──► Emit to Hermes, hint to Oracle       │
│  5. ARCHIVE ──► Store thinking record                 │
│                                                       │
└─────────────────────────────────────────────────────┘
```

### Modules

| Module | File | Responsibility |
|--------|------|---------------|
| Observer | `app/core/observer.py` | Gather system state via Hub-routed calls to Archive, Argus, and self |
| Strategist | `app/core/strategist.py` | Call Oracle LLM for reasoning, parse structured action candidates |
| Runtime | `app/core/runtime.py` | Main loop: observe → think → score → act → archive |
| Schemas | `app/core/schemas.py` | Data models: RelevanceSignals, ObservationSnapshot, ActionCandidate, ThinkingRecord |

### Observation sources
- **Hub registry**: registered services, base URLs, types, tags, topology tags
- **Argus health**: per-service health status (up/down/degraded)
- **Archive entities**: domain summaries (counts, recent activity, pending steps)
  - Domains are **discovered dynamically** from Hub: services with `layer:domain` tag
    (e.g. Scout with `domain:real_estate`) map to Archive domains
  - No hardcoded domain list — if Hub is unreachable, domains are simply empty (logged)
- **Self-state**: active commitments, unresolved commitments, failure streaks
- **Settings (Themis)**: up to 12 proposable system settings as `key=value [scelte]` (not advanced, not personal)

### Strategist (LLM reasoning)
- A model is asked only when a fact not seen yet today appears (`core/situation.py`: numbers, times and presence left
  out), and in the first round of the day. A round with nothing new writes nothing: `event=thinking_cycle_skipped`
- No model answered: the next automatic try comes after 10, 20, 40, 80, then 120 minutes
  (`hestia_common.model_pause`; memory and life reflection too, at most 60 there). «Think now» does not wait
- Single Oracle round-trip per cycle via Hub routing (`POST /route/oracle/api/llm/generate`)
- Compact prompt format optimized for local models
- Structured `AZIONE:/TIPO:/PRIORITA:/DOMINIO:/MOTIVO:/RIASSUNTO:` output format
- Graceful responses: `NESSUNA_AZIONE` when nothing actionable, `None` on Oracle failure
- Oracle is a **core dependency** — if it is unreachable, Athena returns no candidates
  (the observation cycle still runs and is archived, but no static rules are substituted)

### Idle retrospective (autonomous mode)
- Cycles run **only when the user is idle**: Athena reads Oracle `GET /api/activity` and defers the cycle while the
  last real chat is younger than `athena.loop.idle_seconds` (default 300; `0` = always run). The local model is never
  contended with the user.
- Retrospective inputs on top of health/domains: **Argus errors of the last hour** (`/api/argus/logs?level=ERROR&since=1h`)
  and **Metis weak spots** (`/api/metis/insights`).
- Candidate kind `improvement` (code/prompt change) is handed to **Hephaestus Forge** via Hub. Forge's permission
  mode decides (`ask` waits for you, `auto` codes on a branch, `full_auto` may also merge). Defaults: local=auto, cloud=ask.
  Max `athena.forge.max_per_day` (2) hand-offs/day, deduplicated by title. Disable: `athena.forge.enabled`.
- Strategist prompt is caveman-style (short lines, exact output format) to save context on local models.

### Action candidate kinds
- `advisory` — suggestion for user consideration
- `remediation` — fix action for Hephaestus
- `notification` — user-facing alert
- `maintenance` — routine housekeeping
- `improvement` — change to Hestia code/prompts → Hephaestus Forge
- `setting` — change one listed setting (`CHIAVE:` + `VALORE:` lines) → `POST /route/themis/api/settings/proposals`
  with `proposer: athena`. Themis validates and dedupes, Hermes asks you on every client, nothing changes until you
  approve. Max `athena.settings.proposals_per_day` (setting, default 2; 0 = off) per day, one per key.

### Central settings
All tunables live in Themis, declared in `app/core/athena_settings.py` (`SettingsClient("athena")`), editable
from every client. All `live` (read at use time) except `athena.tasks.store_max` (`restart`).

| Key | Type | Default | Notes |
|---|---|---|---|
| `athena.settings.proposals_per_day` | int | 2 | setting proposals/day (0 = off) |
| `athena.loop.enabled` | bool | true | thinking loop on/off (thread always runs, checks every cycle) |
| `athena.loop.interval` | int s | 300 | seconds between rounds; a model is asked only for something new, or once a day |
| `athena.loop.idle_seconds` | int s | 300 | idle gate (0 = always) |
| `athena.gate.threshold` | float | 0.55 | minimum relevance score to emit |
| `athena.retro.window` | int | 24 | outcome history for boosts (advanced) |
| `athena.retro.failure_urgency_boost` | float | 0.07 | per consecutive failure (advanced) |
| `athena.retro.unresolved_urgency_boost` | float | 0.04 | per unresolved commitment (advanced) |
| `athena.retro.unresolved_usefulness_boost` | float | 0.03 | per unresolved commitment (advanced) |
| `athena.commitments.ttl` | int s | 604800 | commitment / hint expiry (advanced) |
| `athena.hints.enabled` | bool | true | publish hints to Oracle (also skill-curator hints) |
| `athena.hints.timeout` | int s | 8 | Oracle hint call timeout (advanced) |
| `athena.thinking.archive_enabled` | bool | true | push thinking records to Archive |
| `athena.thinking.store_max` | int | 100 | in-memory thinking records (advanced) |
| `athena.tasks.store_max` | int | 500 | task lifecycle records, `restart` (advanced) |
| `athena.observe.timeout` | float s | 8 | observation call timeout (advanced) |
| `athena.observe.entity_window_hours` | int h | 24 | "recent" entity window |
| `athena.strategist.enabled` | bool | true | LLM reasoning via Oracle |
| `athena.strategist.timeout` | float s | 120 | strategist Oracle timeout (advanced) |
| `athena.strategist.max_candidates` | int | 3 | candidates per cycle |
| `athena.forge.enabled` | bool | true | hand-off to Forge (`oracle=read`) |
| `athena.forge.max_per_day` | int | 2 | Forge hand-offs/day (`oracle=read`) |
| `athena.memory.active_days` | int giorni | 7 | sessions active in last N days are consolidated |
| `athena.memory.lookback_hours` | int h | 24 | min time between consolidations of one session |
| `athena.memory.oracle_timeout` | int s | 120 | consolidation LLM timeout |
| `athena.memory.preference_decay_days` | int giorni | 90 | preference decay |
| `athena.memory.reinforce_threshold` | int | 3 | occurrences to reinforce a pattern (the weight of the memory that already says it goes up; never a new copy) |
| `athena.skills.min_sessions` | int | 3 | sessions per cluster to create a skill |
| `athena.skills.sim_threshold` | float | 0.90 | clustering similarity |
| `athena.skills.dedup_threshold` | float | 0.95 | duplicate-skill merge similarity |
| `athena.skills.stale_days` | int giorni | 30 | deprecate unused skills |
| `athena.skills.hard_delete_days` | int giorni | 90 | hard-delete dead skills (<3 uses) |
| `athena.skills.core_use_count` | int | 50 | uses to promote to core |
| `athena.audit.timeout` | float s | 40 | auditor LLM timeout |
| `athena.audit.max_turns` | int | 20 | default turns per audit |
| `athena.recap.style` | enum | amichevole | recap tone (amichevole / asciutto) |
| `athena.recap.max_chars` | int | 900 | recap length cap |
| `athena.recap.piece_timeout_seconds` | float s | 5 | wait for each area's piece |
| `athena.reflection.max_per_day` | int | 2 | life observations per day (all in the evening recap) |
| `athena.reflection.max_topics` | int | 4 | topics per life cycle |
| `athena.reflection.min_weeks` | int settimane | 6 | paired weeks before a link counts |
| `athena.reflection.min_correlation` | float | 0.6 | minimum |r| (advanced) |
| `athena.reflection.repeat_days` | int giorni | 14 | same topic not repeated before (advanced) |
| `athena.reflection.detail_budget` | int caratteri | 600 | detail asked to a module (advanced) |
| `athena.talk.max_per_day` | int | 2 | times a day she may write first (0 = never) |
| `athena.talk.min_gap_hours` | int ore | 4 | pause between two of her messages (advanced) |
| `athena.talk.eagerness` | int 1–5 | 3 | «How talkative»: the drive she needs to write first (1 = only with much to say) |
| `athena.evidence.min_days` | int giorni | 5 | days of observation after the first start before any improvement / setting proposal |
| `athena.evidence.seen_days` | int giorni | 3 | different days the same finding must come up before she proposes it |
| `athena.evidence.window_days` | int giorni | 14 | older sightings stop counting (advanced) |
| `athena.log.level` | enum | `LOG_LEVEL` env | log verbosity |

### Thinking archive
- Every cycle is stored in-memory (ring buffer, `athena.thinking.store_max`) and pushed to Archive
- Archive entity type: `athena_thinking` under domain `cognition`
- Clients can query `/api/athena/thinking` (full records) or `/api/athena/thinking/summary` (compact) to see
  "what Athena is thinking"
- A record keeps **every** candidate the strategist proposed, accepted or discarded: `score`, the 5 `signals` (after
  the retrospective boost), `accepted`, `gate_reason` (Italian: «punteggio 0.48 < soglia 0.55 (urgenza bassa, utilità
  bassa)» — the factors that cost the most points, or the strongest ones when accepted) and `outcome`
  (`emitted` · `collecting` · `forge` · `forge_skipped` · `setting_proposed` · `setting_skipped` · `failed` · `discarded`). The record
  also has `threshold` and `duration_ms`. Log: `event=thinking_cycle_done trigger= candidates= accepted= emitted= ms=`.

### «Talks to you»: she writes first (`app/core/talk.py`, dossier `docs/work/2026-11-12-identity-and-proactivity`)
Third output, next to the system briefs and the life observations (those stay in the evening recap):
1. **When**: agenda window `athena.talk` («Writes to you first», default 9–21; paused = never), at most
   `athena.talk.max_per_day` a day (0 = never), `athena.talk.min_gap_hours` apart, never while he is chatting
   (Oracle `/api/activity` < 10 min; a «not now» wait survives midnight, the day reload never shortens it). No clock and no dice (dossier `docs/work/2026-11-13-observe-first-then-propose`):
   she writes when her **drive** (0–1) reaches the bar of `athena.talk.eagerness` (1 → 0.80 … 3 → 0.50 … 5 → 0.20).
   Drive = 0.45 × silence (full after 36 h) + 0.40 × true things to say today (two = full) + 0.10 if he answered
   her last message − 0.25 for each of her last messages left unanswered, all damped in the first days (× 0.5 on
   day 0, × 1 after 7 days of observation). Weighed again every 30 min (`event=talk_quiet drive= bar=`). Checked
   at every loop tick **before** the thinking gate, so she can write while he is awake.
2. **Why**: mood of today (Psyche `/api/mood/today`), signals `high`/`warning`, a long silence (≥ 20 h); plus
   the **last days** (`past`): how he felt each of the last 3 days (Psyche `/api/mood/history`), what she wrote
   and whether he answered (he wrote after it = yes; 12 h without a word = no, kept on the stored row), and «do
   not insist» after unanswered messages. These lines are hidden text for Oracle, in English.
3. **What**: Oracle `POST /api/chat/opener {reasons, avoid, past}` writes it in the persona; empty text = nothing
   true to say → no message, new try in ~90 min. Model or delivery down → new try in ~30 min (`[🔄]`).
4. **How**: Hermes event `service.action_required` with `kind: athena.talk`, no title, `_chat: true` (clients show
   it as chat text, never retracted). Kept in Archive `signals-store` (`kind=talk`, `ref_id=athena`): the last six
   go back to Oracle as «already written».
`POST /api/athena/think?track=parla` = «Write to me now» (past the drive, the limit and the pause);
`GET /api/athena/talk?days=` lists what she wrote with the reasons, the drive and whether he answered, plus `state`
(her drive now); the reasons come back in Italian for the owner (`talk.shown`), the hidden `past` lines do not.
Shown in the page **Pensieri**, third tab «Writes to you» (drive against the bar, reasons, what she wrote, answered or
not, button «Write to me now»). No new page.

### First observe, then propose (`app/core/evidence.py`, dossier `docs/work/2026-11-13-observe-first-then-propose`)
One sighting is not enough to judge, and on the first day she does not know how the system normally behaves. For
accepted candidates of kind `improvement` (→ Forge) and `setting` (→ Themis proposal) of the system track:
- she proposes only after `athena.evidence.min_days` days of observation since the first start **and** when the
  same finding came up on `athena.evidence.seen_days` different days within `athena.evidence.window_days`;
- same finding = same setting key, or improvement titles sharing at least half of their words;
- until then: outcome `collecting`, the reason in `gate_reason` («Raccolgo prove: visto in 2 giorni su 3
  richiesti»), nothing emitted; when proposed the proof goes in the reasoning and the count restarts from zero;
- never wait: other kinds (faults, notices), and «Think now» (`trigger=manual`);
- ledger in Archive `signals-store` (`kind=evidence`, `ref_id=athena`; row `_start` = first day). Not readable →
  nothing proposed in that cycle (`[🔄] event=evidence_read_failed`). Log `event=evidence_weighed`.
The life reflection has its own wait (`athena.reflection.min_weeks`).
Shown in the page **Pensieri**, tab Sistema, card «Collecting evidence» (`GET /api/athena/evidence`).

### «Think now» (one cycle now)
`POST /api/athena/think` runs one full cycle (observe → think → gate → act → archive, `trigger=manual`) in the
background, past the idle gate and the `athena.thinking` agenda window (the user asked for it). One cycle at a time:
a lock is shared with the loop (`busy` if one is running; the periodic cycle skips with
`event=thinking_cycle_skipped reason=cycle_running`). `POST /api/athena/trigger` stays the "reflect on a theme" action
(agenda template `reflect`, custom title/summary/signals).

### WebUI plugin: Pensieri (core module, Sistema section)
Declared in `app/main.py` (`hestia_common.plugin_client`, `kind="core"`, `api_prefix=/api/athena/`; SPEC
`docs/work/2026-10-18-core-modules-and-external-mcp` §A2). Bundle `ui/` (Lit, SDK kit) built in the Docker image (Node stage
→ `/ui/dist/webui/athena.js`, outside `/code/app` because of the dev mount; infra env `ATHENA_UI_DIST`).

| Kind | Id | What |
|---|---|---|
| page (order 130) | `thoughts` → `<athena-thoughts>` | status (loop on/off, strategist, threshold), open commitments (Fatto / Ignora → `/commitments/{id}/resolve`), each cycle: 1 Osserva (services, down, errors, domains, weak spots, presence) · 2 Pensa · 3 Filtra (threshold) · 4 Agisce, and every candidate with score vs threshold, the 5 factor bars, the gate reason and the outcome. *Pensa ora* → `POST /think`, then polls until the cycle ends and opens it. Athena down → «Athena not reachable» |
| page (order 131) | `signals` → `<athena-signals>` | active signals per area (severity icon + tone, «Open» opens the module page), links between areas, recent observations, weekly series charts; area filter |
| widget (auto) | `latest` → `<athena-last-widget>` (m/l) | «Latest thought»: last cycle, best candidate, accepted/total |
| quick action | `pensa` «Think now» | `POST /api/athena/think` |
| page (order 133) | `learned` → `<athena-learning>` | «What I learned»: the learning log (added, merged, let go, weaker) with the owner's quote and «Cancel» (`POST /learning/{id}/undo`; an edit made after wins), pending clean-up proposals (`GET /memory/proposals`, «Apply» / «Leave») and «Review what you know about me» (`POST /memory/review`); proposal notifications link here |

Pensieri has a **Vita / Sistema / Ti scrive** switch (default Vita; «Writes to you» and the card «Collecting evidence» in Sistema: see above): a life cycle shows 1 Legge i segnali · 2 Collega · 3
Approfondisce · 4 Pensa e filtra · 5 Per il recap; «Think now» runs the selected track.

### MCP tool `athena_signals(domain?, limit?)`
Read only (GET `/api/athena/signals`), clients `ui` + `external`, not in the Telegram menu.

### «Today» (dossier `docs/work/2026-12-22-today-page`)
The first page of the site and the «Today» of Telegram. `app/core/today.py` `TodayView`:
1. **Facts** (`GET /api/athena/today`): Chronos `GET /api/agenda/day` for what has a time, the recap pieces asked with
   `day = next = today` for the rest. `assemble()` says nothing twice (a routine in the plan and in its piece is one
   line, done if either says so), leaves out «not done» of a day that is not over, and lists apart what the assistant
   did (`handled`). Module offers (`actions`) only from 17:00. Not from pieces: Chronos (times) and Hermes (own list).
2. **Sentence** (`POST /api/athena/today/headline`): Oracle use case `athena.today` (chain fast, `voice: true`), kept in
   memory until the next thing, what is done or the part of the day changes. Model away → fixed sentence, retried after
   10 minutes (`[🔄] event=today_sentence_fallback`). Pieces marked `private` (mood) never enter the prompt.
3. **Telegram and chat**: tool `day_view` (`POST /api/athena/today/card`), with the notices waiting and the card.

### Daily recap (dossier `docs/work/2026-10-20-daily-recap`)
One message a day, «how it went and what is on tomorrow». `app/core/recap.py` `RecapComposer`:
1. **Collect**: every module with capability `recap_endpoint` (Hub registry) is asked `GET /api/module/recap?day=&next=`
   in parallel (`athena.recap.piece_timeout_seconds`); a module down or slow is just left out. Athena's own piece
   «To keep an eye on» (reflection thread) comes the same way.
2. **Write**: Oracle use case `athena.recap` (chain veloce, caveman English prompt, `voice: true`: Oracle writes as the assistant; the prompt holds only what to say, the data and the format, never a language: Oracle writes in the personal «Language», `athena.recap.style`, `athena.recap.max_chars`);
   Oracle failing → deterministic list per area (`fallback: true`, `[🔄] event=recap_fallback`).
3. **Quiet day** (every piece empty) → nothing is sent (`event=recap_empty`); proposals belong to other moments.
4. **Deliver**: Hermes `service.action_required` (domain system, level info, `replaces: athena.recap`, target `owner`,
   `_link {module: athena, page: recap}`); stored in Archive entities, domain `recap`. Buttons the pieces ask for
   (`piece(..., actions=)`, max 3 overall, ids `<module><n>`) go in `_actions`; an empty piece with actions rides
   only for its buttons (not in the text, not in the stored pieces). Example: «Tell me about your day» (Hygieia, B9).

When: agenda job `athena.recap.evening`, daily 21:30, `flex 20:00–23:30` (Chronos moves it around the user's
events). Morning recap (previous day + today) = agenda template `recap` with `moment: morning`, added by the user.
If the user deletes the evening job, «Standard tasks» in the agenda puts it back in one click.
WebUI: page **Recap** (order 132, text + facts per area), quick action «Recap now». Chat: tool `recap_today`.

### MCP tool `athena_thinking(limit?)`
Read only (GET `/api/athena/thinking/summary`), clients `ui` + `external` (external AIs with an MCP access may read
it), not in the Telegram menu. Returns the compact cycles (default 10, max 50).

## API

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check |
| GET | `/api/logs` | Service logs (filterable) |
| GET | `/api/athena/status` | Runtime status (ticks, emissions, strategist state) |
| POST | `/api/athena/trigger` | Manual trigger with custom signals |
| POST | `/api/athena/think?track=parla` | «Write to me now»: she writes first now (background) |
| GET | `/api/athena/talk?days=7` | What she wrote first, newest first: `{items: [{id, day, at, text, reasons, trigger, drive, answered}], state: {drive, bar, wants, idle_seconds, known_days, unanswered, reasons}}` (reasons in Italian) |
| GET | `/api/athena/evidence` | What she is still collecting proof for: `{known_days, min_days, seen_days, window_days, items: [{key, kind, title, days[], first_day, proposed_day}]}` |
| GET | `/api/athena/tasks` | Task lifecycle records |
| GET | `/api/athena/tasks/{task_id}` | Single task detail |
| GET | `/api/athena/commitments` | Active commitments (action items tracked) |
| POST | `/api/athena/commitments/{brief_id}/resolve` | Resolve a commitment |
| GET | `/api/athena/thinking` | Recent thinking records, full (observation payload included) |
| GET | `/api/athena/thinking/summary?limit=&track=` | Compact cycles + `running`, `threshold`, `weights`, `loop_enabled`, `strategist_enabled` (page Pensieri, MCP `athena_thinking`) |
| POST | `/api/athena/think?track=` | «Think now»: one full cycle now in background (`system` default, or `life`) → `{status: started, trace_id, track}` or `{status: busy}` |
| GET | `/api/athena/signals?domain=&limit=&weeks=` | signals, weekly series, links, recent observations (page Signals, MCP `athena_signals`) |
| GET | `/api/module/recap?day=` | Athena's recap piece «To keep an eye on» (capability `recap_endpoint`) |
| GET | `/api/athena/memory/proposals` | Clean-up proposals still waiting for the owner (page «What I learned») |
| GET | `/api/ui/manifest` · `/ui/webui/athena.js` | WebUI plugin manifest and bundle |
| GET | `/api/athena/observation` | Most recent observation snapshot (new in Phase 3) |
| GET | `/api/athena/today` | The day for the «Today» page: timeline, loose, done, handled, offers, headline |
| POST | `/api/athena/today/headline` | The assistant's sentence of the day (model only when the day changed) |
| POST | `/api/athena/today/card` | MCP tool `day_view` (Telegram «Today», chat) |
| POST | `/api/athena/recap` | Compose the daily recap `{moment: evening\|morning, day?, deliver?, trigger?}` (agenda job `athena.recap.evening`, template `recap`) |
| POST | `/api/athena/recap/now` | Quick action «Recap now» (evening, delivered) |
| GET | `/api/athena/recaps?limit=` | Recap history (page Recap) |
| POST | `/api/athena/recap/today` | MCP tool `recap_today` (chat: text only, not delivered nor stored) |

### When Athena works = assistant agenda windows

Registered at boot in Hestia's agenda (Chronos), editable by you (move, skip a day, pause). The default
hours are constants in code (`runtime.py`, `consolidator.py`), not env vars nor settings: the agenda already
makes them user-editable and Chronos keeps your edits over the registered defaults.

| Window | Default | Effect |
|---|---|---|
| `athena.consolidation` | daily 03–05 | memory consolidation, once per day inside the window |
| `athena.skill_curation` | daily 05–07 | skill curation, once per day inside the window |
| `athena.thinking` | all day | idle thinking cycles (observe → think → propose); skip/pause = Athena silent |
| `athena.reflection` | daily 18–20 | life reflection, once per day inside the window; skip/pause = no observations |
| `athena.talk` | daily 9–21 | hours in which she may write first («talks to you»); skip/pause = she never writes first |

Missing window or Chronos down → default hours (consolidation 03–05) / always (skills, thinking). Skipped or paused
window = closed (your decision). Thinking still requires the idle gate (`athena.loop.idle_seconds`).

## Environment

Only infrastructure and model routing stay in env (tunables are central settings, see above).

| Variable | Default | Description |
|----------|---------|-------------|
| `SERVICE_NAME` / `SERVICE_BASE_URL` / `SERVICE_VERSION` / `SERVICE_TYPE` / `SERVICE_TAGS` / `SERVICE_TOPOLOGY_TAGS` | see `.env.example` | Hub registration |
| `HUB_API_URL` | `http://hestia_hub:19001/api` | Hub base URL |
| `HUB_KEEPALIVE_SECONDS` | `60` | Hub re-registration period |
| `ATHENA_ORACLE_HINT_ROUTE` | `api/athena/hints` | Oracle path for hints (route) |
| `LOG_LEVEL` | `INFO` | Boot log level only (live: `athena.log.level`) |
| `ATHENA_UI_DIST` | `/ui/dist` | WebUI bundle folder (set in the Dockerfile, infrastructure) |

Models are not Athena settings: Athena calls Oracle `/api/llm/generate` with `use_case` `athena.strategy`
(strategist + memory consolidation), `athena.reflection` (life reflection) or `athena.review` (answer audit), both declared in its Hub registration
(`capabilities.llm_usecases`, labels «Thoughts · …»: the area, never the module); their chain and mode are chosen in the page Models. Suggested
`fast`, «What I do on my own», for all of them: on `strong` they used up the day's free requests of the best model, the one the owner talks with.

## Resource-conscious design
- Single Oracle LLM call per cycle (no multi-step chain-of-thought)
- Compact prompts — never stuff full entity payloads
- Observation timeout prevents hanging on unavailable services
- Source-level failure isolation — one down service never blocks the full cycle
- Strategist can be disabled (setting `athena.strategist.enabled`) for debugging; returns empty
- Domains discovered dynamically from Hub topology tags, no hardcoded list

## Scope (Phase 3)
- [x] Real system observation (Hub, Archive, Argus)
- [x] LLM-powered reasoning via Oracle
- [x] Structured action candidate generation
- [x] Thinking cycle archiving
- [x] Client-visible thinking history endpoint
- [x] Resource-conscious prompt design

## Out of scope (future phases)
- Multi-cycle planning (today: single cycle, single Oracle call)
- Cross-domain prioritization ranking
- Persistent working memory across restarts
- Static rule-based fallbacks (by design — Oracle is core, no hardcoded substitutes)

## Skill Curator (Plan P3b-10)

Athena now manages the procedural memory lifecycle — creating, evaluating,
and curating skills from Oracle session summaries.

**Daily cycle addition (alongside memory consolidation):**
1. Read session summaries from Archive (`entity_type=session_summary`, last 24h)
2. Cluster by domain + embedding similarity (only vectors of the same `embedding_model`: the memory chain can fall back
   to another model; a skill keeps the model of its sessions and is matched only with that model)
3. For clusters with ≥3 similar sessions: extract most common tool_sequence, create/update skill in Archive
4. Lifecycle management: deprecate stale (30d unused), hard-delete dead (90d, <3 uses), merge near-duplicates (sim >0.95), promote core (50+ uses, >95% success)

**Configuration:** central settings `athena.skills.*` (see "Central settings"). Embeddings go through
Oracle `/api/embed` via Hub (no Athena embedding config).

**Files:** `app/core/skill_curator.py` (new), `app/core/runtime.py` (wired into daily cycle)

## Oracle alignment
- Athena remains a separate service with its own runtime loop.
- Athena outputs are advisory cognition events, not direct Oracle action execution.
- Oracle can ingest Athena hints as context while preserving execution truth contracts.
- Skills are created by Athena (not Oracle) — the app improves day by day without user prompts.
- Oracle writes session summaries; Athena reads them, creates skills, and manages lifecycle.
- Oracle discovers skills at session start via Archive similarity search and injects them into the agent loop prompt.
- Shared priorities with Oracle:
    - trace propagation across Oracle/Hub/Hermes/Athena
    - typed task lifecycle for background jobs
    - explicit relevance gate observability for focus_brief decisions

## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## Assistant presence

Light work (thinking cycles) waits while presence `work.light=defer`; consolidation and skill curation run only with `work.heavy` allow/local (still inside their agenda windows). Thinking runs as activity `athena.thinking` (light, gpu); the observation includes the presence context line. Chronos down → old Oracle-idle check.

## Telegram menus
Tool titles are plain Italian without emoji; each tool says where it goes on Telegram with `telegram_group` (area) and `telegram={section, primary, summary, label}` (docs/work/2026-10-23-telegram-from-scratch §5.7, checked by `tools/governance/check_telegram.py`). Here: giornata › Recap: 1; sistema › Assistente: 2; sistema › Avanzate: 1 (area › section: tools).

## What the assistant learned, memory review, docs check (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 3)
- **Only quoted facts** (Cindy 8): the nightly consolidation saves a new memory only with `quote`, the owner's exact
  words found in their messages (normalized); others are dropped (`facts_unquoted`). No user message newer than the
  lookback → no model call (`skipped: no_new_user_turns`).
- **Conflicts and patterns never lose or copy a memory** (core review 2026-11-27): a conflict retires the old memory
  only if its id is one the model was shown and the new fact was really saved in the same run (quoted); a repeated
  pattern raises the weight of the memory that already says it (learning log `reinforce`, undoable) instead of adding
  a new «[REINFORCED xN] …» memory at every run.
- **Learning log + undo** (Cindy 18, `app/core/learning.py`): every change to memory (add, retire, reinforce, decay,
  merge) is a row of Archive `/api/athena-store` (kind `learning`, `before`/`after`, `quote`). «Cancel» restores
  `before` only while the memory is still as the assistant left it (an owner edit wins → 409 `changed_since`).
- **«Review what you know about me»**: exact duplicates without a model, then one call (`athena.strategy`) for
  contradictions, near duplicates, stale facts → proposals (kind `memory_proposal`) as Hermes cards «Memoria ·
  Doppione/Contraddizione/Forse vecchia» with «Apply» / «Leave». Nothing changes without the owner.
- **Docs follow code** (Cindy 29, `app/core/docs_check.py`): monthly agenda job `athena.docs_check` (day 1, 04:30)
  compares what modules declare (MCP tools by `_meta.hestia.service`, Themis keys) with `Hestia-<Name>/hestia-<name>.md`
  and `Hestia-Swagger/swagger.yml` (read via Forge's repo browser); one Forge proposal per module (source athena).
- API: `GET /api/athena/learning` · `POST /api/athena/learning/{entry_id}/undo` · `POST /api/athena/memory/review` ·
  `POST /api/athena/memory/proposals/{pid}/apply|dismiss` · `POST /api/athena/docs/check`.
  Tools: `memory_review`, `memory_learning`, `memory_learning_undo`, `memory_proposals`, `memory_proposal_apply`,
  `memory_proposal_dismiss`, `docs_check`; `athena_thinking`, `athena_signals`, `athena_commitments` and
  `athena_commitment_resolve` (`status` resolved | dismissed) are on Telegram too (parity, `docs/work/2026-10-30-open-items`).

**2026-10-29 (texts for people, dossier `docs/work/2026-10-29-frontend-review-and-tests`)**: Plugin title «Thoughts»; agenda titles for people: «Tidy up the memory», «Care of the skills», «Reflection in the free moments»; offline text «Thoughts not reachable».


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: every internal prompt (strategist, reflection, learning, docs check, auditor, consolidator) is English; proposals, reasons and findings are asked in the owner's language (`athena_settings.owner_language()`); the strategist parser still accepts the old Italian keys. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.
**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; English texts in `Hestia-Shared/hestia_common/locales/en/messages.json`.

**2026-11-16** (dossier `docs/work/2026-11-16-name-everywhere`): the fixed texts of this module that speak of the assistant
as a person (pages, help, agenda titles, notes) write `{assistant}` and say the name the owner chose; texts about the
app keep «Hestia».

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): the area «cognition» is shown with the assistant's name in Pensieri, «Yourself» in hidden text.

## Module agent (Oracle operating mode «agents», 2026-11-17)
The Hub registration declares `when_to_use`, `manual` and `title`: in Oracle's operating mode `agents` they are this module's agent (job area, rules, label in the clients), which works only with this module's tools. Dossier `docs/work/2026-11-06-modules-as-agents`.

### Page pattern (2026-11-28)

The Thoughts, Signals, Learning and Recaps pages use the shared page header and empty state; Thoughts no longer shows scores, thresholds, the formula or setting paths (the owner reads the ideas, not the maths). Dossier `docs/work/2026-11-27-webui-rethink` piece 2.

**2026-12-14 (settings cleanup step 1, dossier `docs/work/2026-12-14-settings-cleanup`)**: labels and help no longer name modules («Thinks on its own», «Propose code improvements», groups «Suggestions to the chat», «Code improvements»); recap tone options «Friendly / Dry» translated; «Relevance threshold» is a slider «More messages ↔ Only the most useful».

**2026-12-14 settings cleanup step 2 (`docs/work/2026-12-14-settings-cleanup`)**: the developer knobs of this module (internal limits, caches, timeouts, log level) are `technical`: off the Settings page, in Settings › Technical settings.

**2026-12-14 settings cleanup step 3**: Presets on «Proactive thinking»: Discreet / Normal / Enterprising (cycle interval, relevance threshold, proposals and first messages per day, talkativeness).

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
Recaps, thinking and talk windows follow the local day and hours: `TZ` in the compose (default `Europe/Rome`).

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

Times («3 min ago») and the mood label of the plugin are in the owner's language.

### Diary, What I know about you, What I noticed (2026-12-22, dossier `docs/work/2026-12-22-pages-redesign` §3.4)

- `app/core/diary.py`: `GET /api/athena/diary?day=` puts one day on a line of time from what is already written: Hermes notices, `handled` of the
  recap pieces, learning log, observations, first messages (`talk`). A part that fails is left out, never the day. Today also carries the questions
  waiting (`POST /api/athena/diary/answer/{notice}` → Hermes) and `me` (line, limits, numbers). Tool `athena_diary` («What you did» on Telegram).
- `GET /api/athena/known` = Oracle's memories with the sentence they come from; `POST/PATCH/DELETE /api/athena/known…` go to Oracle, which owns them.
  `confirm` = facts learned in the last 14 days nobody confirmed (`POST /api/athena/learning/{id}/confirm`, or «No» = undo).
- Jobs (2027-01-01, dossier `docs/work/2027-01-01-what-i-am-doing`): the day also has one line for each kind of job done with a model
  (Oracle's `/api/ui/doing`), which opens its conversation in place (`hxk-doing`), and under her figure what she is doing now
  (`GET /api/athena/doing/now`, `/api/athena/doing/{job}`, both asked to Oracle). On Telegram they have their own command.
- Pages: `diary`, `known`, `noticed` in the assistant's space; `recap` under `diary`, `learned` under `known`; `thoughts` and `signals` in System.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.5)**: the evening recap and «writes to you first»: a sentence of «Notices and planned things» (`tells=` on the agenda rule).

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the page of the recaps reads their HTML with the browser's parser and draws only words and bold.

**2026-12-23** (`hestia_common.errors.why`, dossier `docs/work/2026-12-23-github-notices`): a thought started by hand that fails answers with the kind of error; the whole text is in the log (`manual_brief_failed`).

**2026-12-23** (dossier `docs/work/2026-12-23-full-review`): the nightly consolidation reads the conversations as they were written (`GET /api/chat/history/{id}?full=true`), not their summary; decimals on the pages follow the language.

**2026-12-23** (dossier `docs/work/2026-12-23-github-notices`): the patterns that read text from outside take linear time also on very long texts.

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): a date or a number that cannot be is a 422 in plain words, no longer a 500 (`hestia_common.input_errors`). A cycle that breaks no longer ends the thoughts until the next restart; the nightly memory and the reflection are tried again while their window is open when the model is away; evidence is kept when a proposal could not leave (daily limit, module away); a closed commitment stays readable until it expires; joining two memories writes the new text first and then removes all the old ones; a clean-up the owner left as it is is not proposed again; a skill counts its uses and its age (it was thrown away the night it was born); «Today» says when the calendar cannot be read; a recap Hermes did not take is sent again for half an hour. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. a pressed button no longer throws away the memory being corrected; areas, weeks and priorities in the owner's language; the page of the thoughts stops asking once left. Memory log and proposals: the storage that does not answer is a 502 («Memory not reachable»), never an empty list; a conversation that could not be read is consolidated again later. `GET /api/athena/diary` has `missing: true` when a part of the day could not be read (the page and Telegram say it); `GET /api/athena/recaps` is 502 when neither the storage nor the memory has them. Closing a commitment that is no longer open says so.

**2026-12-24** (dossier `docs/work/2026-12-24-nothing-lost`): commitments and the state of the day live in Archive (`app/core/kept.py`, `api/athena-store/records`, kinds `commitment` and `state`): a restart loses nothing, and the last thoughts are read back too. What could not be written is tried again; a storage that does not answer is a 502. A commitment lasts 7 days if nobody closes it (`athena.commitments.ttl`). A preference not confirmed for `athena.memory.preference_decay_days` loses importance down to 0.2 and is never taken away by itself, also one that was never changed.

### Tools within reach (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

Athena declares `capabilities.mcp_endpoint`: until then its 15 tools (the day, the diary, the recap, thoughts, commitments, what was
learned, the memory review, the docs check) reached no client. Its area in the chat is `athena`.

**Port** (2026-12-24): published on `127.0.0.1` only. It answers to Hestia's containers and to the computer where it runs, never to the home network (`docs/ARCHITECTURE.md`, «Ports»).

**2026-12-24** (dossier `docs/work/2026-12-24-memory-by-meaning`): the skill curator asks Archive for the skills with their vectors (`include_embedding=true`), which the list of memories now leaves out. A memory Athena saves has no vector or area: Oracle adds them at the next turn.

**On the owner's devices** (2026-12-24): a phone or tablet may keep only the day (`/api/athena/today`), without the headline (`on_device` in the manifest, dossier `docs/work/2026-12-24-app-on-phone-and-tablet`). The app takes what the pages read by itself (`ready`).

### The path of the day (2026-12-24, dossier `docs/work/2026-12-24-day-in-one-tap`)
Order (2027-01-01, dossier `docs/work/2027-01-01-day-food-training`): an open step without an hour stands at the start of its part of the day (`START`) plus its `rank` in minutes, never before now:
what can be done now comes before what has a later hour. An hour of the weekly plan that went by is dropped, the step stays open.
`app/core/path.py`: the steps of every module with `capabilities.day_endpoint` (`hestia_common.day_steps`) and the calendar on one line of time. The weekly plan
only gives a step its hour; a step without one stands in its part of the day (face, clothes, …). What was not done and is over leaves without a trace.
`POST /api/athena/day/do|undo|skip` passes a tap to the module; «not today» of a step without its own call is kept here until midnight. Tool `day_step` (chat and
Telegram: «face done», «no gym today»). Agenda job `athena.today.prepare`, every day 06:15, silent: the day and its sentence are ready when he opens them.

**2026-12-25** (dossier `docs/work/2026-12-24-real-test-fixes`): in the diary a notice with a `connection` action opens that card in Connections and begins the sign-in, instead of only marking the notice.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute» in the day and in «What I learned».

**2027-01-01** (dossier `docs/work/2027-01-01-blocks-effects-speed`): the blocks of the page «noticed» sit on the WebUI's shared grid (`<hx-board>`): the owner moves and resizes them with «Arrange the blocks».
