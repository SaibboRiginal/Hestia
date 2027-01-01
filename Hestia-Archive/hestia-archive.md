# Hestia-Archive 🗄️

**Role:** Generic Storage + Query Gateway
**Node:** Raspberry Pi (Always-On)
**Stack:** Python · FastAPI · PostgreSQL + pgvector · Docker

---

## Responsibility

Archive is the only database access service in Hestia.
It stores and serves all persistent state through generic APIs.

---

## Data Areas

- Raw records (`/api/archive`)
- Processed entities (`/api/entities`)
- Chat sessions (`/api/chat/history`)
- User memory/preferences (`/api/memory`)
- **Alert subscriptions** (`/api/subscriptions`) for proactive dispatch
- **Dispatch delivery log** (`/api/dispatch/logs`) for auditing and dedupe
- **Settings store** (`/api/settings-store/*`): tables `setting_values`, `setting_history` (last 10 per key,
  trimmed on write), `setting_proposals`. Pure storage: meaning, validation and permissions live in Themis,
  its only caller.
- **Hercules store** (`/api/hercules-store/*`): table `hercules_records` (kind, id, parent_id, ref_id, at, data JSONB,
  updated_at, deleted, seq). Last-write-wins writes, tombstones, `seq` cursor for sync. Pure storage for Hercules.
- **Self care store** (`/api/selfcare-store/*`): table `selfcare_records`, same columns and protocol as the Hercules
  store. Pure storage for Hygieia.
- **Wardrobe store** (`/api/wardrobe-store/*`): table `wardrobe_records`, same shape and rules as the Hercules store.
  Pure storage for Wardrobe.
- **Finance store** (`/api/finance-store/*`): table `finance_records`, same shape and protocol as the Hercules store.
  Pure storage for Plutus (expenses: transactions, categories, rules, budgets, accounts, imports, recurring).
- **Iris store** (`/api/iris-store/*`): table `iris_records`, same shape and protocol. Pure storage for Iris (mail
  subscriptions, kind `subscription`, id `<owner>:<key>`).
- **Echo store** (`/api/echo-store/*`): table `echo_records`, same shape and protocol. Pure storage for Echo (index of
  kept audio, kind `audio`, id = blob id, `ref_id` = message/notification; usage rows, kind `usage`). The audio
  bytes are Archive blobs with `owner_module=echo`.
- **Signals store** (`/api/signals-store/*`): table `signal_records`, same shape and protocol. Reflection layer
  (`docs/work/2026-10-20-layered-reflection`): modules write their signals (`kind=signal`, id `<module>:<key>`) and
  weekly metrics (`kind=metric`, id `<module>:<name>:<YYYY-Www>`) with `ref_id=<module>`, `parent_id=<domain>`; Athena
  writes its observations (`kind=observation`, `ref_id=athena`). Shape in `hestia_common.signals_client`.
- **Oracle store** (`/api/oracle-store/*`): table `oracle_records`, same shape and protocol. Pending questions the
  assistant asked the user (`kind=question`, id = question id, `ref_id` = session), so an answer still works after an
  Oracle restart (`docs/work/2026-10-19-oracle-offline` v3 A).
- **Argus store** (`/api/argus-store/*`): table `argus_records`, same shape and protocol. Journal of notable system
  events (`kind=event`, `ref_id` = service, `at` = start) shown on Argus' «Logs» page (v3 F).
- **Hermes store** (`/api/hermes-store/*`): table `hermes_records`. Web Push subscriptions of the WebUI's browsers
  (`kind=push`, id = hash of the endpoint) (`docs/work/2026-10-24-whole-cindy-brainstorm` C15).
- **Chronos store** (`/api/chronos-store/*`): table `chronos_records`. Routine results kept for the evening recap
  (`kind=routine_result`, `ref_id` = routine key) and the smart calendar's «Leave it» (`kind=smart_kept`).
  All are built by the generic `routers/module_store.py` (`build_router(prefix, model)`, one table per owner module,
  own `<table>_seq` cursor): the way to add a store for a new module.
- **Blobs** (`/api/blobs`): table `blobs` (blob_id, owner_module, content_type, size, sha256, data, meta, created_at),
  deduplicated per module by sha256, max 15 MB each. Generic byte storage for module files (Wardrobe photos, Plutus
  statement PDFs; owner `chat` = chat attachments stored by Oracle for a module's attachment handler).
- **MCP access store** (`/api/mcp-access-store/*`): table `mcp_accesses` (access_id, name, kind token|oauth,
  scope read|write, tools, token_hash (sha256, unique), expires_at, revoked_at, last_used_at, calls_day/date/total,
  meta; OAuth grants also client_id, refresh_hash, prev_refresh_hash, token_expires_at), `mcp_oauth_clients`
  (client_id, name, redirect_uris, auth_method, secret_hash) and `mcp_oauth_codes` (code_hash, PKCE challenge, consent
  choices, used_at). Pure storage for Hestia-MCP (who may use Hestia's MCP from outside); no endpoint returns a hash.
- **LLM usage store** (`/api/llm-usage-store/*`, Oracle only, dossier `docs/work/2026-10-19-oracle-blocks` §E):
  table `llm_usage`, one row per LLM call (at, module, use_case, chain, step, provider, model, client, session_id,
  input/cached/output tokens, context_window, duration_ms, cost_usd, cost_kind, outcome, detail). Oracle sends its
  retention with each write and older rows are deleted then (no timer).
- **Background store** (`/api/background-store/calls`, Oracle only, dossier `docs/work/2027-01-01-what-i-am-doing`): table
  `background_calls`, one row per question asked to a model outside the owner's chat (uid, job, at, duration_ms, module,
  use_case, title, provider, model, outcome, detail, said, words). Oracle sends two retentions with each write: first the
  words are emptied, later the row is deleted (no timer). It does not trigger the safety copy.
- **Chat queue** (`/api/chat-queue/*`, table `chat_queue`): chat messages Oracle could not take while Oracle was
  offline; each chat client (Telegram, WebUI) queues its own and answers them when Chronos says Oracle is back
  (SPEC `docs/work/2026-10-19-oracle-offline`).
- **Presence store** (`/api/presence-store/*`): tables `presence_signals` (key, value, meta, expires_at),
  `presence_snapshot` (one row), `presence_changes` (last 100). Pure storage for Chronos' presence engine.

---

## API Highlights

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/entities` | Upsert one entity (merged key by key; `replace: true` puts the payload in place of the stored one and drops its vector) |
| `POST` | `/api/entities/search` | Generic hybrid search |
| `GET` | `/api/entities/records` | Raw rows (domain, status, limit); `include_embedding=false` drops the vectors (module UIs) |
| `POST` | `/api/module/maintenance/reconcile` | Run generic maintenance reconcile (standard contract) |
| `POST` | `/api/maintenance/reconcile` | Compatibility alias for maintenance reconcile |
| `POST` | `/api/module/maintenance/undo` | Put back what a reconcile deleted (rows kept per `task_id` in one `archive_trash` entity, never scanned by cleanup); 404 = nothing to undo |
| `GET` | `/api/memory/active` | Active preferences (without `domain`: never `user_controls`, old rows up to 1.0.3) |
| `POST` | `/api/subscriptions` | Create/update subscription |
| `GET` | `/api/subscriptions/active` | List active subscriptions |
| `POST` | `/api/dispatch/logs` | Write delivery result |
| `GET`/`PUT`/`DELETE` | `/api/settings-store/values` | Setting values (Themis only) |
| `GET` | `/api/settings-store/history` | Setting change log |
| `GET`/`POST`/`PATCH` | `/api/settings-store/proposals[/{id}]` | Assistant proposals (first answer wins) |
| `PUT` | `/api/hercules-store/records` | Upsert rows (LWW; newer stored rows returned in `stale`) (Hercules only) |
| `GET` | `/api/hercules-store/records` | Rows by kind/parent/ref/ids/at range/`since_seq` |
| `GET` | `/api/hercules-store/cursor` | Current sync cursor |
| `PUT` | `/api/selfcare-store/records` | Upsert rows (LWW; newer stored rows returned in `stale`) (Hygieia only) |
| `GET` | `/api/selfcare-store/records` | Rows by kind/parent/ref/ids/at range/`since_seq` |
| `GET` | `/api/selfcare-store/cursor` | Current cursor |
| `PUT`/`GET` | `/api/wardrobe-store/records` | Wardrobe rows (same contract as hercules-store) (Wardrobe only) |
| `GET` | `/api/wardrobe-store/cursor` | Current sync cursor |
| `PUT`/`GET` | `/api/finance-store/records` · `GET /api/finance-store/cursor` | Plutus rows (same contract as hercules-store) (Plutus only) |
| `PUT`/`GET` | `/api/iris-store/records` · `GET /api/iris-store/cursor` | Iris rows (same contract) (Iris only) |
| `PUT`/`GET` | `/api/echo-store/records` · `GET /api/echo-store/cursor` | Echo rows: kept audio index and usage (same contract) (Echo only) |
| `PUT`/`GET` | `/api/signals-store/records` · `GET /api/signals-store/cursor` | reflection signals / metrics (each module its own rows) and Athena observations |
| `PUT`/`GET` | `/api/oracle-store/records` · `GET /api/oracle-store/cursor` | Oracle rows: pending questions to the user (Oracle only) |
| `PUT`/`GET` | `/api/argus-store/records` · `GET /api/argus-store/cursor` | Argus rows: notable events journal (Argus only) |
| `PUT`/`GET` | `/api/hermes-store/records` · `GET /api/hermes-store/cursor` | Hermes rows: Web Push subscriptions (Hermes only) |
| `PUT`/`GET` | `/api/chronos-store/records` · `GET /api/chronos-store/cursor` | Chronos rows: routine results for the recap, «Leave it» choices (Chronos only) |
| `POST` | `/api/blobs` | Store bytes `{owner_module, content_type, data_base64, meta}` → meta + `deduped` |
| `GET` | `/api/blobs?owner_module=` | Blob metadata of a module |
| `GET` | `/api/blobs/{id}/meta` · `/api/blobs/{id}/base64` · `/api/blobs/{id}` | Metadata · `{blob_id, mime, data_b64}` · raw bytes |
| `DELETE` | `/api/blobs/{id}` | Delete a blob |
| `POST` | `/api/llm-usage-store/rows` | `{rows: [...], retention_days}` (≤ 500 rows) → `{written, removed}` (Oracle only) |
| `GET` | `/api/llm-usage-store/summary?group=module\|session\|usecase\|model\|step\|day&days=&since=&module=&session_id=&use_case=` | Sums per group (`since` = from that moment, instead of `days`): calls, ok, errors, quota, fallbacks, tokens, cost, avg duration, largest prompt, window, first/last |
| `GET` | `/api/llm-usage-store/rows?session_id=&days=&limit=` | Latest single calls, newest first |
| `POST` | `/api/background-store/calls` | `{rows: [...], words_days, retention_days}` (≤ 200 rows) → `{written, emptied, removed}` (Oracle only) |
| `GET` | `/api/background-store/calls?since=&until=&job=&limit=` | Calls between two moments without words; with `job`, those of that job with them |
| `GET`/`POST` | `/api/mcp-access-store/accesses` | MCP accesses (Hestia-MCP only): list · create `{access_id, name, kind, scope, tools, token_hash, expires_at}` |
| `GET` | `/api/mcp-access-store/accesses/by-hash/{sha256}` | Access of a token (404 = unknown) |
| `PATCH`/`DELETE` | `/api/mcp-access-store/accesses/{id}` | Change (name, scope, tools, token_hash, expiry, `revoked`) · delete |
| `POST` | `/api/mcp-access-store/accesses/{id}/used` | One call made: last use + counters |
| `GET` | `/api/mcp-access-store/accesses/by-refresh/{sha256}` | Access of an OAuth refresh token (`reused: true` = the previous one, a replay) |
| `POST` | `/api/mcp-access-store/accesses/{id}/rotate` | New token + refresh hashes, only if `old_refresh_hash` is current (409 otherwise) |
| `GET`/`POST` | `/api/mcp-access-store/oauth/clients` | OAuth clients (no secret hash) · store a registered one |
| `GET`/`DELETE` | `/api/mcp-access-store/oauth/clients/{id}` · `POST …/check-secret` | One client · delete · `{secret_hash}` matches? → `{ok}` |
| `POST` | `/api/mcp-access-store/oauth/codes` · `/oauth/codes/consume` | Store a code · use it once (`reused` + the access it became on a replay) |
| `GET` | `/api/presence-store` | Presence signals (expired purged) + snapshot (Chronos only) |
| `PUT`/`DELETE` | `/api/presence-store/signals/{key}` | Presence signal |
| `PUT` | `/api/presence-store/snapshot` | Snapshot + optional change appended to history |
| `GET` | `/api/presence-store/history` | Presence state changes |
| `POST` | `/api/chat-queue` | Queue a chat message written while Oracle was offline `{client, session_id, text, target?, client_ref?, meta?}` → item + `position` |
| `GET` | `/api/chat-queue` · `/counts` | Items oldest first (`client`, `state` default `queued`) · waiting per client |
| `POST` | `/api/chat-queue/{id}/claim` · `/done` | Compare-and-set `queued → answering` (409 = someone else; a claim older than `stale_seconds` 600 is free again) · `{ok, detail}`: answered, or back to queued (failed after 5 attempts) |
| `GET` | `/health` | Archive health |

| `GET` | `/api/backup/status` | Backup panel state: `job {kind, step}`, `last_backup`, `last_verify`, `last_restore`, `problem`, `passphrase_set`, `drive {connected, scope_ok}`, `undo_available`, `settings` (`?fresh=true` re-checks Drive). Answers also during the rollback swap |
| `GET` | `/api/backup/list` | History = the Drive folder `.hestia/backup` (`items` with `verify`/`verified_at`/`monthly`) + `pending` (local copies waiting for Drive) + `error` |
| `POST` | `/api/backup/run` · `/verify` `{file_id?}` | Start a backup · a verification (newest when no id); answer at once (`started`), 409 `busy` while another job runs. Agenda jobs `archive.backup` (daily 03:30) and `archive.backup_verify` (1st of the month 04:00) |
| `POST` | `/api/backup/restore` `{file_id | local, confirm: true}` · `/undo` `{confirm: true}` | Rollback to a backup · swap back with the database kept from before the rollback (404 `nothing_to_undo`) |
| `POST` | `/api/backup/drive/connect` | Google authorization link from Hecate (panel «Link Google Drive») |

---

## Backup on Google Drive (docs/work/2026-10-20-backup-drive)

- **What:** every night (agenda rule «Backup», editable) the whole `hestia_memory` database: `pg_dump -Fc` and the
  row count of every table taken from **one snapshot**, wrapped with a JSON manifest and encrypted with
  `hestia_common.crypto` (scrypt + AES-256-GCM, passphrase `HESTIA_BACKUP_PASSPHRASE` from the root `.env`), uploaded
  in 2 MB chunks through Hub to Hecate's Drive API (`.hestia/backup/hestia-backup-AAAA-MM-GG-HHMMSS.enc`, scope
  `drive.file`: Hestia sees only its own files). No passphrase → no backup and a notice. **Lost passphrase = the
  backups cannot be opened.**
- **Drive unreachable / not authorized:** the encrypted copy waits in the volume `hestia_archive_backups`
  (`/code/backups/pending`, at most 3) and goes up first at the next run; a notice with «Link Google again».
- **Retention** (Themis, group «Backup»): `archive.backup.keep_daily` (3) newest + the first backup of each of the last
  `archive.backup.keep_monthly` (3) months; the rest goes to the Drive trash. The newest is never removed.
- **Verification** (agenda «Backup check», monthly, or «Check now»): download, sha256, decrypt, restore into the
  scratch database `hestia_restore_check`, compare the counts with the manifest, drop it, write `verify`/`verified_at`
  into the file's appProperties. Failure → notice.
- **Rollback** (Impostazioni → Sistema → Archive → Backup → «Restore»): restore into `hestia_memory_restore`, run the
  schema migrations (`app/schema.py`, an old backup gains today's tables/columns), compare counts; only then the
  **swap**: the maintenance gate answers 503 for a few seconds (except `/health` and `/api/backup/status`), Archive
  closes its connections, `hestia_memory` → `hestia_memory_prev`, `hestia_memory_restore` → `hestia_memory`. A new
  **data epoch** (`/code/backups/epoch`) is returned by every module store (`epoch` in `GET …-store/records|cursor`):
  Hercules, Hygieia, Wardrobe and Plutus drop their mirror when it changes and reload, so no stale row is written back.
  «Undo restore» (`/undo`) exchanges `hestia_memory` and `hestia_memory_prev` (again = redo); the next rollback
  replaces `_prev`.
- **State** (job, last results, problem) lives in `/code/backups/state.json`, not in the database (a rollback replaces it);
  the history is the Drive folder itself.
- **Image:** `postgresql-client-15/16/17` from the PGDG repository (`ARG PG_CLIENTS`); the client matching the server major
  is used (`/usr/lib/postgresql/<major>/bin`), else the closest newer.
- **Panel:** Archive ships a plugin bundle (`ui/` → `archive.js`) with one `settings_panel` (`archive-backup-panel`), shown by
  the WebUI under Archive's settings. Texts name no module.
- **Not in the backup:** `.env`, Hecate's Google token (`Hestia-Hecate/data`), other volumes, Forge worktrees.
- **New PC:** install, set `HESTIA_BACKUP_PASSPHRASE`, start, connect Google once, open the Backup panel, «Restore».
- **Terminal** (no WebUI yet, or a file downloaded by hand): `python tools/hestia_backup.py list | status | restore <name>
  | restore --file <path.enc> | undo | decrypt <path.enc>`. It runs `python -m app.backup.cli` in `hestia_archive`, which
  calls this same API (gate and epoch as in the panel) and asks to type `RESTORE`; `--file` copies the file to
  `/code/backups/import/` and restores it with `{local: <name>}`; `decrypt` writes the plain `pg_dump` next to the file.
- Logs: `event=backup_step kind=… step=…`, `backup_done`, `backup_failed`, `backup_verify ok=…`, `backup_restore ok=…`,
  `[🔄] backup_problem code=…`, `[🔄] backup_upload_retry`.
- Tests: `tests/test_backup_service.py` (fake Postgres + Drive), `tests/test_crypto.py`, `tests/test_backup_pg_live.py`
  (marker `integration`, real Postgres: `ARCHIVE_TEST_PG_URL=postgresql://…` + `pg_dump` installed).

---

## Constraints

- No domain-specific ranking/business rules.
- No notification dispatch decisions.
- No module-specific parsing.


## Documentation Synchronization (Required)

1. Any behavior, command, or contract change must update this service document in the same change set.
2. If API routes, methods, schemas, or Hub-routed command contracts change, update Hestia-Swagger/swagger.yml in the same change.
3. Ensure command metadata exposed to Hub discovery is complete and accurate (service, method, path, arguments/templates) so Oracle and clients can execute deterministically.
4. Keep canonical payloads rich at source; client-facing detail level is controlled by client rendering policy (minimal/compact/rich), not by deleting upstream semantics.

## Recent fixes / contract notes

- `GET /api/memory/active` now honours `memory_class` and `limit` (were ignored: skill lifecycle saw user preferences).
- `PATCH /api/memory/{id}`: every field optional (`is_active`, `weight`, `extra_data` merge).
- `POST /api/memory/search/similar`: pgvector values are numpy arrays — they were skipped, so results were always empty.
  Response no longer echoes the embedding.
- `POST /api/memory/search/similar` ranks inside Postgres (pgvector `<=>`, `ORDER BY … LIMIT`): only the top rows leave
  the DB, `_similarity = 1 - cosine distance`. Non-numeric embedding → 400; wrong size or zero vector → `[]`
  (`[🔄] event=memory_search_dim_mismatch`). Exact search, no HNSW index on purpose (filters + approximate index can
  drop matches) → `docs/work/2026-11-06-memory-search-in-db`.
- **One memory, several embedding models** (2026-11-18, `app/vectors.py`): `entities`, `user_preferences`,
  `document_records`, `document_chunks` keep `embedding_model` (the model that made the vector, `provider/model`).
  `POST /api/memory/search/similar`, `/api/documents/search` and `/api/entities/search` take `query_vectors`
  (`[{model, vector}]`) + `untagged_model`: each row is compared with the query of its own model in one SQL `CASE`;
  rows of a model the query was not embedded with are left out, rows without a model use `untagged_model`'s vector.
  `query_vector` / `embedding` alone keep the old behaviour.
- **Vectors made again** (2026-12-24, dossier `docs/work/2026-12-24-memory-by-meaning`): `PUT /api/memory/vectors`
  (`{items: [{id, embedding, embedding_model, domains?}]}`, `updated_at` untouched), `GET /api/documents/vectors/stale?model=&kind=chunk|document&after=&limit=`
  and `PUT /api/documents/vectors` (`{kind, items}`): Oracle replaces the vectors of another memory model.
  `GET /api/memory/active` leaves the vectors out unless `include_embedding=true`; `search/similar` ranks up to 5000 rows and
  says each row's `embedding_model`.
- `POST /api/entities/search`: numeric filters (`filters_gt/lt`) evaluated over a wider window (was LIMIT 100 before
  filtering) and parsed leniently (`"350.000 €"`); unparsable values exclude the row instead of failing the search.
- `calendar_items.meta` (JSONB, auto-migrated with `ALTER TABLE … ADD COLUMN IF NOT EXISTS`) holds assistant-agenda
  metadata (type, owner, action, skips, rules). Upserts without `meta` keep the stored value.
- `GET /api/calendar/items` (2026-11-27): `exclude_statuses` (comma list) and `external_ids` (comma list) filters,
  limit up to 5000 — the agenda reads its live rules without the finished one-offs pushing them past the limit.
- New `GET /api/chat/sessions?since=` → `{sessions: [...]}` distinct session ids (Athena consolidator).
- 2026-10-29 (Cindy 26, dossier `docs/work/2026-10-24-whole-cindy-brainstorm` W7): table `chat_session_meta`
  (`session_id` PK, `title`, `tags` JSONB `[{name, color}]`, `pinned`, `client`, `updated_at`; created by
  `create_all`). `GET /api/chat/sessions/list?q=&tag=&since=&until=&pinned=&limit=&offset=` → `{items: [{session_id,
  title (own or first user message; for a file sent, the words with it or its name), first_at, last_at, messages, tags, pinned}], total}`, pinned first then newest;
  `q` searches titles and message text. `PUT /api/chat/sessions/{id}/meta` `{title?, tags? | add_tags? | remove_tags?,
  pinned?, client?}` → meta + `before` (for undo); tag names lower-cased, max 6, colours gray red orange yellow green
  teal blue purple pink. `GET /api/chat/sessions/tags` → tags in use with counts.
- Session summaries for Athena skills are stored as entities with `domain=session_summary`.
- Startup waits for Postgres (`ARCHIVE_DB_WAIT_SECONDS`, 0 = forever) and re-registers on Hub every
  `HUB_KEEPALIVE_SECONDS` (Hub restarts no longer drop Archive).
- 2026-10-20: `/api/signals-store` (reflection signals, metrics, Athena observations) on the generic module store.
- 2026-10-19: generic `module_store` router → `/api/finance-store` (Plutus) and `/api/iris-store` (Iris); raw mail
  records delivered by Iris land in `/api/archive` under the subscriber's domain (`reference_id = mail:<domain>:<gmail id>`).
- 2026-10-20: backup to Google Drive, verification and rollback (section above); schema bootstrap moved to `app/schema.py`;
  module store answers carry `epoch`; Archive registers a plugin bundle (settings panel «Backup»).

## Telegram menus
Tool titles are plain Italian without emoji; each tool says where it goes on Telegram with `telegram_group` (area) and `telegram={section, primary, summary, label}` (docs/work/2026-10-23-telegram-from-scratch §5.7, checked by `tools/governance/check_telegram.py`). Here: sistema › interno: 1; memoria › Note e preferenze: 1; notifiche › Avvisi automatici: 4; notifiche › Promemoria e allerte: 4; sistema › Avanzate: 1 (area › section: tools).

## Wave 5 additions (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 5)
- Seven generic module stores (same rows, LWW and cursor as the others): `/api/images-store` (Apollo, `images_records`),
  `/api/appearance-store` (Aphrodite, `appearance_records`), `/api/home-store` (Lares, `home_records`),
  `/api/people-store` (Hera, `people_records`), `/api/food-store` (Demeter, `food_records`), `/api/office-store`
  (Calliope, `office_records`), `/api/deadlines-store` (Kairos, `deadlines_records`). Tables are created at start like
  the other module stores. Blobs gain the owners `apollo` (images) and `calliope` (documents).
- 2026-10-30: `/api/mood-store` (Psyche, `mood_records`, kind `mood` with `ref_id` = date; dossier
  `docs/work/2026-10-30-mood-diary`).
- Wave 6: `/api/metis-store` (Metis usage log: kind `tap` = one tap of a client, kind `idea` = the assistant's
  «Now» ideas per client; `metis_records`).
- 2026-10-30 (training dataset, dossier `docs/work/2026-10-30-training-dataset`): `/api/dataset-store`
  (`dataset_records`, owner Metis): kinds `trace` (one chat turn: prompt, tool calls, answer; `parent_id` = session),
  `toolset` (tool schemas by hash), `signal` (`ref_id` = trace). Big rows: Metis reads them with filters, never as a
  mirror. Every module store gains `GET /count?kind=&at_from=` → `{count}` (live rows). Chat meta gains
  `training_off` (additive column; `GET /api/chat/sessions/{id}/meta` reads one, the PUT and the list carry it).

## Delete a conversation, model and time of a message (dossier `docs/work/2026-11-13-sidebar-and-chat`)

- `DELETE /api/chat/sessions/{id}` → `{status, session_id, deleted_messages}`: the whole conversation, messages and
  what the owner set on it (title, tags, pin). `DELETE /api/chat/history/{id}` clears the messages only.
- `chat_history.model` (additive column): the model that wrote an answer. `POST /api/chat/history` accepts `model` and,
  for a message saved later than it was written, its own `timestamp`; the history rows return `model`.
- `chat_history.compacted` (additive column, dossier `docs/work/2026-12-23-full-review`): the message is already in a
  summary. `POST /api/chat/history/{id}/compact {ids, texts}` marks those messages and adds the summary (role `system`,
  time of the last one) in one transaction; 409 when some are already summarised or gone, nothing changes.
  `GET /api/chat/history/{id}` = what the model reads (summary in place of those messages); `full=true` = the
  conversation as it was written, without summaries (reopened chat, Athena). Nothing is ever deleted.
- `chat_history.steps` (additive JSONB column, dossier `docs/work/2026-11-27-chat-turn-survives`): the reasoning
  frames (`thinking` / `agent`) shown while an answer was written; `POST /api/chat/history` accepts it, the history
  rows return it, so a reopened chat shows the reasoning again.

## Wave 3 additions (dossier `docs/work/2026-10-24-whole-cindy-brainstorm`, wave 3)
- `/api/athena-store` (table `athena_records`): Athena's learning log (kind `learning`) and memory review proposals
  (kind `memory_proposal`), generic module-store rows.
- `GET /api/memory/{pref_id}`: one memory (Athena's undo checks it is unchanged).
- `GET /api/blobs/usage`: `{database_bytes, blob_bytes, blob_count, blobs_by_module}` for Argus growth alerts.
- Backup tools `backup_status`, `backup_list`, `backup_run` (Telegram «Data and backups»). Restore is deliberately no tool:
  only the owner restores (Telegram «Restore a backup», WebUI Backup panel).


**2026-11-14 (backend English, dossier `docs/work/2026-11-14-english-backend`)**: the command manifest (descriptions, `response_prompt`) is English; people texts of those commands are in the shared catalog. What people read about the tools comes from `hestia_common/locales/<lang>/tools.json`.

**2026-11-14 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the module follows the personal setting «Language» (`settings.follow_personal()`), so the fixed texts it shows go out in the owner's language through `hestia_common.i18n.t`.

**2026-11-15 (owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the notices, errors and cards this module shows go through `hestia_common.i18n.t` and follow «Language».

**2026-11-15 (WebUI page in the owner's language, dossier `docs/work/2026-11-14-english-backend`)**: the texts of this module's WebUI page and widgets go through `tr` of `@hestia/webui-sdk` and follow «Language»; source texts in English, Italian in `Hestia-Shared/hestia_common/locales/it/messages.json`.

**2026-11-16 (no Italian in the code, dossier `docs/work/2026-11-14-english-backend` v2.0)**: every text is English in the code; Italian lives only in `Hestia-Shared/hestia_common/locales/it/messages.json`. Labels declared at registration (manifest, capabilities, agenda rules, settings) are plain English, translated at the edge.

**2026-11-17** (dossier `docs/work/2026-11-17-client-names`): texts and page descriptions that spoke of «Hestia» as the assistant use the chosen name (`{assistant}`).

## Module agent (Oracle operating mode «agents», 2026-11-17)
The Hub registration declares `when_to_use`, `manual` and `title`: in Oracle's operating mode `agents` they are this module's agent (job area, rules, label in the clients), which works only with this module's tools. Dossier `docs/work/2026-11-06-modules-as-agents`.

### Usage store mounted (2026-11-28)

`/api/llm-usage-store` (Oracle's model usage) was imported but never mounted: usage rows were dropped and the Usage tab failed. Mounted; `test_every_imported_router_is_mounted` guards it. Dossier `docs/work/2026-11-28-real-test-webui-fixes`.

**2026-12-22 (dossier `docs/work/2026-12-22-connections-review`)**: without the passphrase the backup page and the notice point to the guided setup, step Backup (`/setup?step=backup`), never to `.env`.

### Daily use (2026-12-22, dossier `docs/work/2026-12-22-daily-use-acceptance`)
The backup page never shows Google's own error text: it says Drive is not linked and how to link it.

### Every button (2026-12-22, dossier `docs/work/2026-12-22-every-button`)

Linking Drive without the Google credentials answers with one sentence (what is missing and where to write it), not with the raw answer of the
other module.

**A burst never stops the archive** (`database.OneSeatEach`): at most `SEATS` (40) requests are served together, the others wait at the door without
holding anything, and the pool has more connections than seats. Before, 250 calls arriving together (a page with many widgets, tests, a restart
of the modules) held all the connections and all the threads against each other: 30–60 s with every module «not available». `/health` never waits.

**2026-12-22 (dossier `docs/work/2026-12-22-pages-redesign` §3.3)**: `GET /api/calendar/items` takes `exclude_source` (the owner's calendar = every source but `hestia`).

**2026-12-24** (dossier `docs/work/2026-12-23-three-review-rounds`): `GET /api/chat-queue?state=queued` also returns what a drain took more than `stale_seconds` ago and never finished, and only one of two drains wins it. `DELETE /api/documents/prune` works (it was read as the id of a document). Search: rows without the value go last in both directions, «85 m2» is 85. An impossible row is 422 or 409, not 500. The usage per day follows the local day. A calendar time without a zone is no longer seen as moved at every sync. `GET /api/calendar/items?ongoing=true` also returns what began before `from_time` and is not over. One write at a time per module store (an advisory lock), so a mirror never misses a row. Backup: a copy cut half way is never uploaded; the rows are compared before the migration of an old copy; Google not answering does not mark a good copy as bad. The port answers to programs and to pages of home only (`web_origin`): a script of another site gets 403. the standalone compose of the module builds again (from the repository: the shared code lives outside its folder). Uses of an AI access are counted by the database; a usage row with a name too long is cut, not refused. `GET /api/subscriptions/active` has `state` (`on` by default, `off`, `all`); the tool `notifications_active` lists the alerts turned off too. The backup from a terminal leaves no copy of the file inside the container, and the opened one is readable by its user only.

**2026-12-24** (dossier `docs/work/2026-12-24-nothing-lost`): the domain `user_controls` holds only rows written up to 1.0.3, that nothing reads: still out of every list of memories.

### Tools within reach (2026-12-24, dossier `docs/work/2026-12-24-oracle-real-ai`)

Archive declares `capabilities.mcp_endpoint`: backups, automatic alerts and feedback can be asked in the chat (area `archive`).

**2026-12-24** (dossier `docs/work/2026-12-23-github-notices`): an unexpected error is answered with `hestia_common.errors.why`; its whole text is only in the log.

**Port** (2026-12-24): published on `127.0.0.1` only. It answers to Hestia's containers and to the computer where it runs, never to the home network (`docs/ARCHITECTURE.md`, «Ports»).

**2026-12-25** (dossier `docs/work/2026-12-24-real-test-fixes`): the button of «Backup waiting» also names the card (`connection: "hecate.google"`): the site opens it and begins the sign-in, Telegram runs the command.

**2026-12-25** (dossier `docs/work/2026-12-25-from-zero-and-power-cut`): `POST /api/backup/safety` (agenda `archive.safety_copy`, every 8 minutes) copies the database into `backups/safety/` when rows changed (`backup/safety.py`, last 3). At start `rescue.json`, left by Hephaestus after making a ruined database again, puts the newest copy that opens back in and tells the owner its hour; the old files stay in `backups/damaged-db/`.

**2026-12-31** (dossier `docs/work/2026-12-31-all-listing-data`): `POST /api/entities` takes a new `location` like any other field; before, the first position of a house was kept for ever.

**2026-12-31** (same dossier, v2.0): `POST /api/archive/{domain}/read-again?reader=N` puts back among the unevaluated the records whose `ai_evaluation.reader` is below N (or missing); the old evaluation stays on them.

**2026-12-31** (dossier `docs/work/2026-12-31-faults-of-1-2-0`): errors say their cause in words (`hestia_common.failures`), never «try again in a minute»; a restore not started says why. The backup page uses the shared sizes of the SDK (`bytes`).

**2027-01-01** (dossier `docs/work/2027-01-01-models-and-voice`): `GET /api/llm-usage-store/summary?group=day_part` groups the use by day, client (empty = work the assistant does on her own) and `cost_kind`: what Oracle needs to say what the same use would have cost elsewhere.
