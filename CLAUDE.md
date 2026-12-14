# CLAUDE.md — read first (Claude Code, Forge, any AI working on Hestia)

Hestia = personal AI assistant made of FastAPI microservices (+ an Angular/.NET WebUI) in Docker.
It **develops itself**: the user asks a change (Telegram/WebUI) → Hephaestus **Forge** runs a coding
engine (Claude Code inside Oracle, or a local/cloud model) in a git worktree → tests → user approves →
merge → container restart → health check → auto-rollback on failure.

Detailed knowledge (architecture, every module, gotchas, history): **`docs/AI-GUIDE.md`**.
Marko's product rules (dated decisions + new-feature checklist): **`docs/MARKO-RULES.md`**.
UI work: **`Hestia-WebUI/frontend/DESIGN-SYSTEM.md`**. Texts and languages: **`docs/LANGUAGES.md`**.

## Work protocol — MANDATORY for every task (human or AI)

1. `docs/work/<YYYY-MM-DD>-<slug>[-<taskid6>]/` (Forge gives you the name as `WORKDOC`).
   If it exists, **read `PROGRESS.md` first and continue from there**.
2. `SPEC.md` — header table **Version** (1.0; minor = refinement, major = scope/design change) ·
   **Source** (where the request came from: user via external chat · user via Telegram/WebUI → Forge task
   `<id>` · Hestia AI proactive) · **Status**. Then goal, scope, acceptance criteria, design decisions.
   Written **before** coding. Template with the new-feature checklist: `docs/work/SPEC-TEMPLATE.md`.
3. `PROGRESS.md` — checklist `- [ ]` / `- [x]`; update after every step. If you stop midway it must
   say exactly what is left, so the next run (or another model) can resume.
4. `CHANGELOG.md` in the same folder — every change of the spec: `vX.Y — date — change — reason — source`.
5. Root `CHANGELOG.md` — one line per finished task under the date, ending with the source tag
   `[ext-chat]` · `[forge:<task>]` · `[ai]`.
6. Docs follow code: behaviour change → `Hestia-<Name>/hestia-<name>.md`; endpoint change →
   `Hestia-Swagger/swagger.yml`; env change → `.env.example` + compose comments; global rule → `docs/ARCHITECTURE.md`.
7. Before pushing: commit, then `python tools/governance/precheck.py` (the CI governance gates in seconds:
   missing docs, flow map, Hub tags, icons, Telegram). Push only when it says 0 failed.

## Non-negotiable rules

- **Hub is the only door**: service→service HTTP = `POST {HUB_API_URL}/route/<svc>/<path>` with
  envelope `{method, headers, query, body, timeout_seconds}` → `{status_code, payload}`. No direct URLs.
  (Single exception: Telegram → WebUI admin API, guarded.)
- **Oracle is the LLM core**: nobody else calls model providers. Use `/api/llm/generate` (plain),
  `/api/llm/chat` (OpenAI-compatible, profiles `local`/`cloud`), `/api/llm/code` (Claude Code).
- **Echo is the voice core**: nobody else calls speech engines (STT/TTS). Use `hestia_common.voice_client`
  (`/api/voice/transcribe`, `/speak`, streams `listen`/`say`) with a `use_case` declared in `voice_usecases`.
- **Archive is the only DB owner**. Hecate owns external providers (Google/Microsoft OAuth, Gmail).
- Core services stay generic; domain logic lives in domain modules (Scout = real estate).
- Settings = **Themis**: a tunable is declared with `hestia_common.settings_client`, never a new env var
  (env = secrets + infrastructure only). The assistant only proposes changes; the user confirms via Hermes.
- Scheduling = **assistant agenda** (Chronos): register rules with `hestia_common.agenda_client`,
  never hardcode hours/loops. User edits win; paused/cancelled = user decision (no fallback).
- Never touch `.env`, tokens, `data/` folders; never commit secrets. Mail = Gmail via OAuth token only (no IMAP).
- Logs: `event=<snake_case> key=value`; recovery/fallback paths prefixed `[🔄]`. No task is abandoned.
- Texts: ALL code is English, stored values and ids too. A text a person reads is English wrapped in `tr`, with its
  translation in `hestia_common/locales/<lang>/messages.json`; the owner's words are parsed from `words.json` of every
  language; labels declared at import/registration are plain English (translated at the edge), never `tr`. No
  Italian in the code, ever. Every module follows «Language» (`docs/LANGUAGES.md`, gates `check_i18n.py` and
  `check_english.py` in `tools/governance/`).
- Prompts for local models: "caveman" style (short, dense) — every token is paid each turn; except the owner-facing
  system prompt (persona, style, tool rules), written in full and never compacted (2026-12-14). Hidden text is English;
  the answer follows the owner's language. A text for the owner = `/api/llm/generate` with `voice: true` (Oracle adds
  who speaks); never write «Sei Hestia…» in a module. Answer format belongs to the client, not to Oracle.

## Repo map

```
Hestia-<Name>/            one service: app/ (code), tests/ (pytest), hestia-<name>.md, Dockerfile
Hestia-Shared/hestia_common  shared libs (logging, MCP tools, agenda client, startup)
Hestia-WebUI/             .NET 9 backend (app/) + Angular frontend (frontend/)
Hestia-Swagger/swagger.yml   API contract of every service
docker-compose.global.yml whole stack;  up-all.bat [--build] starts it
docs/                     AI-GUIDE.md, work/ (task dossiers)
```

## Run tests (inside the Hephaestus/Oracle containers all deps are installed)

```
python -m pytest -q -m "unit or api or format" Hestia-<Name>/tests
```
Whole stack without Marko's PC (Claude cloud / Codespaces): `python tools/cloud_test.py all` (TESTING.md).
Markers: unit, api, format (fast, no network) · llm_live / integration (need Ollama). Fix until green;
add a regression test for every bug fixed.

## What NOT to do

- Don't add a new service-to-service URL, a new LLM client, or a DB connection outside Archive.
- Don't write timers/loops for periodic work → agenda job/window.
- Don't change public endpoints without updating swagger + callers (Telegram, WebUI, MCP).
- Don't commit/push yourself when running inside Forge (Forge commits the worktree).
