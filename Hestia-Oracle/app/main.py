import time
import uuid
import os
import threading
import requests
import logging
from datetime import date
from pathlib import Path
import sys
from fastapi import Body, FastAPI, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from typing import Any, Literal, Optional
from core.oracle_engine import OracleEngine
from core.services import assistant_profile, chat_sessions
from core.services import turn_trace
from core.services.memory_service import MemoryUnavailable
from hestia_common import failures, input_errors
from hestia_common.errors import why
from hestia_common.i18n import is_yes, t as tr  # fixed texts in the owner's language

try:
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router
    from hestia_common.plugin_client import PluginClient, page, search, widget
except ModuleNotFoundError:
    _workspace_root = Path(__file__).resolve().parents[2]
    _shared_pkg = _workspace_root / "Hestia-Shared"
    if str(_shared_pkg) not in sys.path:
        sys.path.insert(0, str(_shared_pkg))
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router
    from hestia_common.plugin_client import PluginClient, page, search, widget

logger, log_buffer = setup_service_logging("hestia_oracle")

app = FastAPI(title="Hestia Oracle Microservice", version="1.0")
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
from hestia_common.startup_utils import widen_threadpool  # noqa: E402
widen_threadpool(app)   # a call waiting for a model or a routed reply never starves the pages
from hestia_common.web_origin import accept_home_pages  # noqa: E402 - after the path of the shared package
accept_home_pages(app)
engine = OracleEngine()


def _search_documents(query: str) -> tuple[bool, object]:
    """Passages of every document kept, whatever the conversation it came from; a search that failed says so."""
    try:
        return True, engine._doc_rag.search_relevant_chunks(query, None, None, strict=True)
    except Exception as exc:
        logger.warning("[🔄] event=documents_search_failed error=%s", str(exc)[:200])
        return False, f"Document search failed: {why(exc)[:200]}"


# ── MCP tools — Oracle's own agent tools exposed via MCP standard ─────────

_oracle_mcp_tools = [
    # ── Memory from external AIs (docs/work/2026-10-20-memory-note) ────────
    MCPTool(
        name="memory_note",
        description=(("Save in the assistant's long-term memory the durable facts about the user that came out of this "
                      "conversation: preferences, constraints, decisions, personal details, plans. Send them already "
                      "distilled, one short sentence per line, max 10 lines; never a transcript or temporary chatter. "
                      "Facts already known are skipped. They are used from then on in every client.")),
        parameters={
            "type": "object",
            "properties": {
                "facts": {"type": "string", "description": "One durable fact per line (max 10, 300 chars each)"},
                "topic": {"type": "string", "description": "A few words on what the conversation was about"},
            },
            "required": ["facts"],
        },
        handler=lambda **kw: engine._memory_service.save_note(
            facts=kw.get("facts", ""), topic=str(kw.get("topic", "") or "")),
        title="Remember this", method="POST", path="/api/memory/note",
        clients=["ui", "telegram", "external"], response_mode="oracle_natural",
        telegram_visible=False, telegram_group="memory",
                telegram={"section": "Notes and preferences", "primary": 1}),
    MCPTool(
        name="memory_recall",
        description=(("What the assistant already knows about the user on a topic or question (found by meaning), so your answer and its "
                      "memory agree. Empty query = the most recent memories. Max 20 rows.")),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Topic or question, e.g. 'gym' or 'what can they not eat'"},
            },
        },
        handler=lambda **kw: engine._memory_service.recall(query=str(kw.get("query", "") or "")),
        title="What do you remember", method="GET", path="/api/memory/recall",
        clients=["ui", "telegram", "external"], response_mode="oracle_natural",
        telegram_visible=False, telegram_group="memory",
                telegram={"section": "Notes and preferences", "primary": 2}),
    # ── Hestia inside another AI (docs/work/2026-10-30-hestia-in-claude) ────
    MCPTool(
        name="assistant_profile",
        description=(("The assistant's persona, the user's tone and instructions, and what it remembers about the "
                      "user, as one block to follow when the user switches the assistant on inside another AI. Same "
                      "pieces the assistant uses itself; `revision` changes when any of them changes.")),
        parameters={
            "type": "object",
            "properties": {
                "client": {"type": "string", "description": "The AI asking: 'claude'"},
            },
        },
        handler=lambda **kw: (True, assistant_profile.build(
            engine._memory_service, client=str(kw.get("client", "") or "claude"))),
        title="Hestia's profile", method="GET", path="/api/assistant/profile",
        clients=["external"], response_mode="direct", telegram_visible=False),
    MCPTool(
        name="documents.search",
        description="Search through uploaded documents and files for relevant content.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
            },
            "required": ["query"],
        },
        handler=lambda **kw: _search_documents(str(kw.get("query") or "")),
        title="Search the documents", method="GET", path="/api/documents/search",
        clients=["telegram", "ui"], response_mode="oracle_natural",
        telegram_visible=False, telegram_group="memory",
                telegram={"section": "Documents", "primary": 3}),
    # ── Files put in their area (docs/work/2026-12-24-photos-to-the-right-place) ─────────
    MCPTool(
        name="file_move",
        description=("Put a photo or file the user sent in chat in another area («no, it's an expense»): read again there, "
                     "taken away from where it was. No file = the last one of today."),
        parameters={"type": "object", "properties": {
            "place": {"type": "string", "description": "Area name: Expenses, Wardrobe, Self care, Documents"},
            "file": {"type": "string", "description": "File id, only when known"}}, "required": ["place"]},
        handler=lambda **kw: engine.filing.move(place=str(kw.get("place") or ""), file=str(kw.get("file") or "")),
        title="Change place", method="POST", path="/api/files/move", clients=["telegram", "ui"], response_mode="direct",
        telegram_visible=False, telegram_group="memory", telegram={"section": "Documents"}),
    MCPTool(
        name="file_undo",
        description=("Undo what was saved from a photo or file the user sent in chat («undo, I didn't want to save it»). "
                     "No file = the last one of today."),
        parameters={"type": "object", "properties": {"file": {"type": "string", "description": "File id, only when known"}}},
        handler=lambda **kw: engine.filing.undo(file=str(kw.get("file") or "")),
        title="Undo the last file", method="POST", path="/api/files/undo", clients=["telegram", "ui"], response_mode="direct",
        telegram_visible=False, telegram_group="memory", telegram={"section": "Documents"}),
    # ── Conversations: tags and list (Cindy 26, dossier 2026-10-24-whole-cindy-brainstorm W7) ─────────
    MCPTool(
        name="chat_tag", description=chat_sessions.TAG_DESCRIPTION, parameters=chat_sessions.TAG_PARAMETERS,
        handler=lambda **kw: _chat_tool(chat_sessions.tool_tag, **kw),
        title="Tag the conversation", method="POST", path="/api/chats/tag",
        clients=["ui", "telegram"], response_mode="oracle_natural",
        telegram_visible=False, telegram_group="system",
                telegram={"section": "Chat"}),
    MCPTool(
        name="chat_list", description=chat_sessions.LIST_DESCRIPTION, parameters=chat_sessions.LIST_PARAMETERS,
        handler=lambda **kw: _chat_tool(chat_sessions.tool_list, **kw),
        title="Your conversations", method="GET", path="/api/chats",
        clients=["ui", "telegram"], response_mode="direct",
        telegram_visible=False, telegram_group="system",
                telegram={"section": "Chat"}),
    # ── downloads of the brain's models (docs/work/2026-10-30-one-click-setup §4.3) ──
    MCPTool(
        name="models_downloads", description=("The brain's model downloads: what is downloading, done or failed, "
                                              "with progress and time left."),
        parameters={"type": "object", "properties": {}},
        handler=lambda **_kw: {"downloads": _llm_setup.pulls()},
        title="Model downloads", method="GET", path="/api/llm/setup/pulls",
        clients=["ui", "telegram"], response_mode="oracle_natural",
        telegram_visible=True, telegram_group="system", telegram={"section": "alt::Download", "label": "Models"}),
    MCPTool(
        name="models_download", description=("Download (or retry, or resume) a local model for the brain, by its "
                                             "Ollama name, e.g. qwen3:8b. It runs in the background."),
        parameters={"type": "object", "properties": {"model": {"type": "string", "description": "Ollama model name"}},
                    "required": ["model"]},
        handler=lambda **kw: _llm_setup.pull(str(kw.get("model", ""))),
        title="Download a model", method="POST", path="/api/llm/setup/pull",
        clients=["ui", "telegram"], response_mode="oracle_natural",
        telegram_visible=True, telegram_group="system", telegram={"section": "alt::Download", "label": "Download model"}),
    MCPTool(
        name="models_search", description=("Search local models that can be downloaded (Ollama library, Hugging Face). "
                                           "With an exact name: its versions with size and whether they suit this computer."),
        parameters={"type": "object", "properties": {
            "query": {"type": "string", "description": "Words, or a model name e.g. bge-m3; empty = most used"},
            "use": {"type": "string", "enum": ["chat", "embedding"], "description": "embedding = for the memory"}}},
        handler=lambda **kw: _library_tool(str(kw.get("query") or ""), str(kw.get("use") or "chat")),
        title="Search a model", method="GET", path="/api/ui/models/library",
        clients=["ui", "telegram"], response_mode="oracle_natural",
        telegram_visible=True, telegram_group="system", telegram={"section": "alt::Download", "label": "Search a model"}),
    MCPTool(
        name="oracle.background_jobs",
        description=("What you are doing or did today by yourself in the background (not the chat): each job with its "
                     "model, outcome and first words of the result. For «what are you doing», «why is the model busy»."),
        parameters={"type": "object", "properties": {"limit": {"type": "integer", "description": "Most jobs shown (default 8)"}}},
        handler=lambda **kw: background_jobs.tool(int(kw.get("limit") or 8)),
        title="What I'm doing", method="GET", path="/api/ui/doing",
        clients=["ui", "telegram"], response_mode="oracle_natural",
        telegram_visible=True, telegram_group="system", telegram={"section": "Health and logs", "label": "What I'm doing"}),
    # ── Oracle self-tools (Plan P3c) ───────────────────────────────────────
    MCPTool(
        name="oracle.context_stats",
        description="Return token breakdown and context-window usage for a session.",
        parameters={
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Session ID"},
            },
            "required": ["session_id"],
        },
        handler=lambda **kw: engine.estimate_context_stats(
            session_id=str(kw.get("session_id", ""))),
        title="Chat context", method="GET", path="/api/chat/context",
        clients=["telegram", "ui"], response_mode="raw_json",
        telegram_visible=False, telegram_group="system",
                telegram={"section": "Chat"}),
    MCPTool(
        name="oracle.compact",
        description="Force-compact conversation history for a session via LLM summarisation.",
        parameters={
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Session ID"},
            },
            "required": ["session_id"],
        },
        handler=lambda **kw: engine.compact_context(
            session_id=str(kw.get("session_id", ""))),
        title="Compact the chat", method="POST", path="/api/chat/compact",
        clients=["telegram", "ui"], response_mode="raw_json",
        telegram_visible=False, telegram_group="system",
                telegram={"section": "Chat"}),
    MCPTool(
        name="oracle.session_info",
        description="Return global Oracle state: active sessions, uptime, model in use, Hub connection.",
        parameters={"type": "object", "properties": {}, "required": []},
        handler=lambda **kw: engine.get_session_info(),
        title="Model status", method="GET", path="/api/sessions",
        clients=["telegram", "ui"], response_mode="raw_json",
        telegram_visible=False, telegram_group="system",
                telegram={"section": "Health and logs"}),
    MCPTool(
        name="oracle.logs_query",
        description="Query Oracle's in-memory log buffer by level and text filter.",
        parameters={
            "type": "object",
            "properties": {
                "level": {"type": "string", "description": "This level and above (TRACE, DEBUG, INFO, WARNING, ERROR)"},
                "contains": {"type": "string", "description": "Text to search for in log messages"},
                "limit": {"type": "integer", "description": "Max log lines (default 50, max 500)"},
            },
        },
        handler=lambda **kw: engine.query_logs(
            level=str(kw.get("level", "") or "").strip() or None,
            contains=str(kw.get("contains", "") or "").strip() or None,
            limit=int(kw.get("limit") or 50),
        ),
        title="Model logs", method="GET", path="/api/logs",
        clients=["telegram", "ui"], response_mode="raw_json",
        telegram_visible=False, telegram_group="system",
                telegram={"section": "Health and logs"}),
]
try:
    app.include_router(create_mcp_router(_oracle_mcp_tools, service_name="oracle"))
    logger.info("event=mcp_router_mounted service=oracle tools=%d", len(_oracle_mcp_tools))
except Exception as exc:
    logger.warning("event=mcp_router_mount_failed service=oracle error=%s", exc)


from core.services import oracle_settings as _oracle_settings  # noqa: E402
from core.services import llm_stats  # noqa: E402
from core.services import llm_bus, thinking_levels  # noqa: E402
from core.services import live_turns  # noqa: E402
from core.services import background_jobs  # noqa: E402
from core.services import activity_log  # noqa: E402
from core.services import prompt_config as _prompt_config  # noqa: E402
from core.services import awareness  # noqa: E402
from core.services import reaction_marker  # noqa: E402
from core.services import stage_marker  # noqa: E402
from hestia_common.stage import clean_stage  # noqa: E402
from core.services import queued_chat  # noqa: E402
from core.services import quoted_context  # noqa: E402

app.include_router(_oracle_settings.settings.router())

# ── WebUI plugin (core module, System section): Brain ──────────────────────
# Inside view of Oracle (SPEC docs/work/2026-10-18-core-modules-and-external-mcp §A2): recent turns, LLM use per
# use case/model, tokens/cost per day, Claude Code. Reads under /api/ui/ (Oracle's routes are spread over prefixes).
UI_DIST = os.getenv("ORACLE_UI_DIST", "/ui/dist")   # outside /code: the compose dev mount of app/ must not hide it
ui = PluginClient("oracle", title="Assistant", icon="brain", color="purple", kind="core", dist=UI_DIST,
                  description="How the assistant works: requests, models used, tokens and costs, documents, memory.",
                  version=os.getenv("ORACLE_SERVICE_VERSION", "1.0.0"))
ui.webui(entry="oracle.js", api_prefix="/api/ui/",
         pages=[page("models", "Models", element="oracle-models", icon="brain", order=119,
                     help="Which models do each job (talking, thinking hard, code, photos, background work, memories), in order, from any service or computer, and the services themselves: key, address, state."),
                page("brain", "Consumption", element="oracle-brain", icon="chart", order=120,
                     help="What the assistant does: latest requests (domain, tools, model, times), Claude Code status, and how much it uses (calls, tokens, cache and costs per module and conversation)."),
                page("doing", "What I'm doing", element="oracle-doing", icon="pulse", order=103, place="assistant",
                     help="What {assistant} does by {g:herself|himself}: the job running now, the latest ones, what was asked to the model and what it answered, and which model it was."),
                page("documents", "Shared files", element="oracle-documents", icon="file", order=121, place="assistant",
                     help="The files you shared with {assistant} (in chat or from here): search them like the chat does, add new ones, keep them forever or delete them.")],
         widgets=[widget("usage-today", "Model usage today", element="oracle-usage-widget", sizes=["s", "m", "l"],
                         size="m", open_page="brain", icon="chart",
                         help="Today's calls, tokens and cost, per model.")],
         searches=[search("chats", "Conversations", "/api/ui/search/chats", icon="chat", order=10),
                   search("memory", "Memory", "/api/ui/search/memory", icon="bookmark", order=20),
                   search("files", "Shared files", "/api/ui/search/files", icon="file", order=90)])
app.include_router(ui.router())

# ── export / import (hestia_common.transfer): long-term memory only, never chats ─────────────────────────
from hestia_common.transfer import Transfer
from core.services.memory_transfer import MemorySection

transfer = Transfer("oracle", sections=[MemorySection(lambda *a, **kw: engine._memory_service._route_archive(*a, **kw))])
app.include_router(transfer.router())

# ── downloads (hestia_common.downloads): the Ollama models the setup or the Download page asked for ──────────
from core.services import llm_setup as _llm_setup  # noqa: E402

app.include_router(_llm_setup.downloads().router())


@app.get("/api/ui/activity")
def ui_activity(limit: int = 30):
    """Recent chat turns (newest first) + last real user interaction (page Brain)."""
    ts = _LAST_USER_ACTIVITY["ts"]
    from core.services.model_names import turn_named
    rows = [turn_named(row) for row in activity_log.recent(limit)]
    return {"status": "ok", "count": len(rows), "turns": rows, "last_user_activity_ts": ts or None,
            "idle_seconds": int(time.time() - ts) if ts else None}


@app.get("/api/ui/doing/now")
def ui_doing_now(job: str = ""):
    """What is running in the background now, from memory (``job``: also its words so far)."""
    return {"status": "ok", **background_jobs.now(job)}


@app.get("/api/ui/doing")
def ui_doing(day: str = ""):
    """The background jobs of a day (default today), newest first, without their words."""
    try:
        return {"status": "ok", **background_jobs.day(date.fromisoformat(day) if day else None)}
    except ValueError:
        raise HTTPException(status_code=422, detail="day must be YYYY-MM-DD")


@app.get("/api/ui/doing/{job}")
def ui_doing_job(job: str):
    """One job: what was asked to the models, the steps, what they answered."""
    got = background_jobs.conversation(job)
    if got is None:
        raise HTTPException(status_code=404, detail=tr("I don't have this job any more."))
    return {"status": "ok", **got}


@app.get("/api/ui/stats")
def ui_stats(days: int = 14):
    """LLM use from the in-memory llm_stats: per day (tokens, cost), today per use case/model, and the
    rolling averages per use case (prompt size, cache hit, speed). Counted since Oracle started."""
    from core.services.model_names import named, use_label
    out = llm_stats.daily(days)
    out["today_by_model"] = [{**named(row), "label": use_label(row["use_case"])} for row in out["today_by_model"]]
    use_cases = [{**named({"use_case": uc, **row}), "label": use_label(uc)}
                 for uc, row in sorted(llm_stats.summary().items())]
    return {"status": "ok", **out, "use_cases": use_cases}


@app.get("/api/ui/code")
def ui_code():
    """Claude Code ("code" use case): ready or why not, plus the recent Forge runs."""
    from core.services.claude_code_runner import runs, status
    from core.services.model_names import model_label
    state = status()
    if state.get("model"):
        state["model_label"] = model_label("claude", state["model"]) if state["model"] != "default" else tr("The program's own")
    return {"status": "ok", **state, **runs()}


# ── Pages Models and Usage (dossiers docs/work/2026-10-19-oracle-blocks §D-E, 2026-12-24-clear-model-choice) ──
class SetupPull(BaseModel):
    model: str
    provider: str = "ollama"
    url: str = ""        # an Ollama found on another computer of the house that is not a provider yet
    use: str = ""        # chat | embedding: what it is chosen for


@app.get("/api/ui/models/list")
def ui_models_list(provider: str, use: str = ""):
    """Model names a provider offers (picker of the chain editor); ``use`` = chat | embedding → only those that fit."""
    from core.services import llm_providers
    if not llm_providers.get(provider):
        raise HTTPException(status_code=404, detail="unknown provider")
    from core.services import claude_program
    newer = llm_providers.type_of(provider) == "claude_cli" and claude_program.refresh()
    options = llm_providers.model_options(provider, use)
    return {"status": "ok", "provider": provider, "use": use, "models": [o["value"] for o in options],
            "options": options, "updating": bool(newer)}


@app.post("/api/ui/models/list/refresh")
def ui_models_list_refresh(provider: str):
    """«Update the list»: look now for the newest models of the Claude subscription (its program is renewed when there
    is a newer one, in the background); every other service is simply read again."""
    from core.services import claude_program, llm_providers
    if not llm_providers.get(provider):
        raise HTTPException(status_code=404, detail="unknown provider")
    if llm_providers.type_of(provider) != "claude_cli":
        return {"status": "ok", "updating": False}
    claude_program.forget()
    return {"status": "ok", "updating": claude_program.refresh(force=True)}


# ── Any local model: search, versions, download (docs/work/2026-12-24-any-local-model), element <hxk-models> ──
# ── The page «Models»: one list per job, the services behind them (docs/work/2026-12-24-clear-model-choice part 2) ──
class UiSteps(BaseModel):
    steps: list[dict]


class UiServiceRules(BaseModel):
    limits: Optional[dict[str, Optional[float]]] = None
    busy: Optional[str] = None


class UiService(BaseModel):
    label: str = ""
    url: str = ""
    type: str = ""       # of a program found at home: ollama | openai


def _choice(fn, *args) -> dict:
    """Run a change of the page and answer with the page as it is after it."""
    from core.services import model_choice
    try:
        fn(*args)
    except model_choice.ChoiceError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    return {"status": "ok", **model_choice.view()}


@app.get("/api/ui/models/choice")
def ui_models_choice():
    """Every job with its ordered models, and every service with its state (never a key)."""
    from core.services import model_choice
    return {"status": "ok", **model_choice.view()}


@app.post("/api/ui/models/start")
def ui_models_start():
    """The page inside the guided setup: the lists nobody touched get the models of what is connected, then the page."""
    from core.services import model_start
    return _choice(model_start.fill)


@app.put("/api/ui/models/choice/{row}")
def ui_models_choice_save(row: str, req: UiSteps):
    """The new list of a job: ``{steps: [{provider, model, thinking?}]}``."""
    from core.services import model_choice
    return _choice(model_choice.save, row, req.steps)


@app.post("/api/ui/models/choice/{use_case}/own")
def ui_models_choice_own(use_case: str):
    """A list only for this use, starting as a copy of the one it follows."""
    from core.services import model_choice
    return _choice(model_choice.give_own, use_case)


@app.delete("/api/ui/models/choice/{row}")
def ui_models_choice_drop(row: str):
    """The use with a list of its own goes back to the list of its job."""
    from core.services import model_choice
    return _choice(model_choice.drop_own, row)


@app.put("/api/ui/models/services/{name}/rules")
def ui_models_service_rules(name: str, req: UiServiceRules):
    """How far a service may be used (``limits``: window → number, null = no limit) and what to do when another program
    uses the graphics card of a local one (``busy``: next | wait | force)."""
    from core.services import service_rules
    return _choice(service_rules.save, name, req.limits, req.busy)


@app.get("/api/ui/models/services/{name}/rules")
def ui_models_service_rules_read(name: str):
    """The limits of a service with what is used now, where the numbers come from, the state of the graphics card."""
    from core.services import service_rules
    return {"status": "ok", "rules": service_rules.view(name)}


@app.put("/api/ui/models/services/{name}")
def ui_models_service_save(name: str, req: UiService):
    """Connect a service (a known one, or any address of the usual standard) or change its name and address."""
    from core.services import model_choice
    return _choice(model_choice.save_service, name, req.label, req.url, req.type)


@app.delete("/api/ui/models/services/{name}")
def ui_models_service_drop(name: str):
    """Disconnect a service: its key is forgotten, its models leave every list, and the lists left empty take the ones
    of what stays connected."""
    from core.services import llm_providers, model_choice, model_start
    if name in llm_providers.providers() and os.getenv(llm_providers.secret_env(name)):
        ui_models_provider_key(name, {"key": ""})
    _choice(model_choice.drop_service, name)
    return _choice(model_start.fill)


@app.post("/api/ui/models/services/{name}/test")
def ui_models_service_test(name: str):
    """Does it answer? ``{ok, detail}`` in plain words, without spending tokens where there is a list to read. When it
    does, the lists nobody touched yet use it too."""
    from core.services import llm_setup, model_start
    out = llm_setup.test(name)
    if out.get("ok"):
        _choice(model_start.fill)
    return {"status": "ok", "ok": bool(out.get("ok")), "limited": bool(out.get("limited")), "empty": bool(out.get("empty")), "detail": out.get("detail") or ""}


@app.get("/api/ui/models/found")
def ui_models_found(hosts: str = ""):
    """The programs for local models that answer now, on this computer and on the computers named in ``hosts``;
    ``programs`` = the other known ones, to open or to install here."""
    from core.services import llm_providers, llm_setup
    rows = llm_setup.runtimes(0, hosts)
    llm_providers.forget_installed()             # what was off a moment ago may be on: the lists look again
    return {"status": "ok", "found": [{**{k: r[k] for k in ("name", "label", "url", "host", "type", "configured", "locked")},
                                       "models": len(r["models"]) + len(r["embed"])}
                                      for r in rows if r["found"]],
            "programs": [{k: r[k] for k in ("name", "label", "site", "configured")} for r in rows if not r["found"] and not r["host"]]}


@app.get("/api/ui/models/library")
def ui_models_library(q: str = "", use: str = "chat", provider: str = "ollama", url: str = ""):
    """Models that can be downloaded, read live: the Ollama library and Hugging Face. Without text also the
    recommended ones that suit the computer."""
    from core.services import model_library
    hw = model_library.hardware(provider, url)
    first = {} if q.strip() else {"recommended": model_library.recommended(use, hw)}
    return {"status": "ok", **model_library.search(q, use, hw=hw), **first}


@app.get("/api/ui/models/library/versions")
def ui_models_library_versions(name: str, use: str = "chat", provider: str = "ollama", url: str = ""):
    """The versions of a model with their size and whether they suit the computer they would run on."""
    from core.services import model_library
    try:
        return {"status": "ok", **model_library.versions(name, use, model_library.hardware(provider, url))}
    except model_library.LibraryError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/ui/models/library/downloads")
def ui_models_library_downloads():
    """The model downloads with their progress."""
    from core.services import llm_setup
    return {"status": "ok", "downloads": llm_setup.pulls()}


@app.post("/api/ui/models/library/downloads")
def ui_models_library_download(req: SetupPull):
    return llm_setup_pull(req)


@app.post("/api/ui/models/library/downloads/cancel")
def ui_models_library_cancel(body: dict):
    """«Stop»: ``{id}`` of a download."""
    from core.services import llm_setup
    from hestia_common.downloads import DownloadError
    try:
        return {"status": "ok", **llm_setup.downloads().cancel(str(body.get("id") or ""))}
    except DownloadError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))


class SetupMachine(BaseModel):
    address: str = ""
    name: str = ""


@app.post("/api/llm/setup/reload-keys")
def llm_setup_reload_keys():
    """Re-read the ``ORACLE_KEY_*`` lines of Oracle's own .env (no restart) → the names that have a value."""
    from core.services import llm_providers
    return {"status": "ok", "keys": llm_providers.reload_keys()}


@app.post("/api/llm/setup/apply")
def llm_setup_apply():
    """«Next» on the models of the guided setup: ``{ok, detail}`` in plain words; the local models chosen and not here
    yet start to download."""
    from core.services import model_start
    return {"status": "ok", **model_start.confirm()}


@app.post("/api/llm/setup/pull")
def llm_setup_pull(req: SetupPull):
    """Start downloading an Ollama model in the background (idempotent)."""
    from core.services import llm_setup
    result = llm_setup.pull(req.model, req.provider, req.url, req.use)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("detail"))
    return {"status": "ok", "download": result}


@app.get("/api/llm/setup/machine")
def llm_setup_machine_get():
    """Where the local models run now (empty address = this machine)."""
    from core.services import llm_setup
    return {"status": "ok", **llm_setup.machine()}


@app.post("/api/llm/setup/machine")
def llm_setup_machine(req: SetupMachine):
    """Local models on another machine (a satellite's Ollama), or back on this one (empty address)."""
    from core.services import llm_setup
    result = llm_setup.use_machine(req.address, req.name)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("detail"))
    return {"status": "ok", **result}


@app.get("/api/llm/setup/pulls")
def llm_setup_pulls():
    """Model downloads started by the setup: ``{id, what, source, state, size, done, error}``."""
    from core.services import llm_setup
    return {"status": "ok", "downloads": llm_setup.pulls()}


@app.post("/api/ui/models/providers/{name}/key")
def ui_models_provider_key(name: str, body: dict):
    """The key of a provider typed on its card (empty = removed): ``ORACLE_KEY_<NAME>`` in Oracle's .env through
    Hephaestus, used at once. Never logged nor returned."""
    from core.services import llm_providers
    from hestia_common.connections import ConnectError, clean_key, send_keys
    if name not in llm_providers.providers():
        raise HTTPException(status_code=404, detail=tr("Save the new provider first, then its key."))
    try:
        env = llm_providers.secret_env(name)
        send_keys("oracle", {env: clean_key(body.get("key"))})
    except ConnectError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"status": "ok", "key_set": bool(os.getenv(env))}


@app.post("/api/ui/models/quota/reset")
def ui_models_quota_reset(provider: str = "", model: str = ""):
    """«Try again now»: forget a model's quota state (all when no provider)."""
    from core.services import llm_chains
    llm_chains.clear_exhausted(provider, model)
    return {"status": "ok"}


@app.get("/api/ui/usage")
def ui_usage(group: str = "module", days: int = 7, module: str = "", session_id: str = "", use_case: str = ""):
    """Tab Usage: same as ``GET /api/llm/usage``."""
    return _named_rows(llm_usage_endpoint(group=group, days=days, module=module, session_id=session_id, use_case=use_case))


def _named_rows(data: dict) -> dict:
    from core.services.model_names import named
    return {**data, "rows": [named(r) for r in data.get("rows") or [] if isinstance(r, dict)]}


@app.get("/api/ui/usage/elsewhere")
def ui_usage_elsewhere(days: int = 7):
    """«What it would have cost»: the tokens of the last *days* at the prices of each pay-per-use service."""
    from core.services import llm_usage, price_list
    try:
        data = llm_usage.query("summary", {"group": "day_part", "days": days, "limit": 2000})
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=f"usage not readable: {exc}")
    return {"status": "ok", **price_list.elsewhere((data or {}).get("rows") or [], days)}


@app.get("/api/ui/usage/calls")
def ui_usage_calls(days: int = 7, module: str = "", session_id: str = "", use_case: str = "", limit: int = 100):
    return _named_rows(llm_usage_calls_endpoint(days=days, module=module, session_id=session_id, use_case=use_case, limit=limit))


# ── Documents page (SPEC §A4): documents in Archive, same search and archiving pipeline as the chat ─────────
from core.services import ui_documents  # noqa: E402
from core.document.transcription import capabilities as _voice_capabilities  # noqa: E402


class UiDocumentUpload(BaseModel):
    name: str = ""
    mime: str = "application/octet-stream"
    data_b64: str


class UiDocumentPermanent(BaseModel):
    is_permanent: bool


def _ui_doc(fn, *args, **kwargs):
    try:
        return fn(engine, *args, **kwargs)
    except ui_documents.DocumentError as exc:
        if exc.status >= 500:
            logger.warning("[🔄] event=ui_documents_archive_failed detail=%s", exc.detail)
        raise HTTPException(status_code=exc.status, detail=exc.detail)


def _known_memories() -> list[dict]:
    try:
        return engine._memory_service.list_memories()
    except MemoryUnavailable as exc:     # never «I know nothing about you» because the store did not answer
        raise HTTPException(status_code=502, detail=tr("Memory not reachable")) from exc


@app.get("/api/ui/memory")
def ui_memory():
    """Memory page: what the assistant remembers about the user and where each memory came from."""
    return {"memories": _known_memories()}


@app.get("/api/ui/search/memory")
def ui_search_memory(q: str = "", limit: int = 5):
    """«Search everything» (dossier docs/work/2026-11-27-webui-rethink piece 3): what the assistant remembers."""
    from hestia_common import search as _search
    if not _search.words(q):
        return {"items": []}
    return _search.results(q, _known_memories(), limit=limit, title=lambda m: m.get("fact"),
                           more=lambda m: [m.get("topic"), m.get("domains")], hint=lambda m: m.get("topic") or "",
                           icon="bookmark", link="athena:known")


@app.get("/api/ui/search/files")
def ui_search_files(q: str = "", limit: int = 5):
    """«Search everything»: the files shared with the assistant, by name, title, summary and tags."""
    from hestia_common import search as _search
    if not _search.words(q):
        return {"items": []}
    try:
        docs = ui_documents.list_documents(engine, limit=200)["documents"]
    except ui_documents.DocumentError as exc:
        raise HTTPException(status_code=502, detail=exc.detail) from exc
    return _search.results(q, docs, limit=limit, title=lambda d: d.get("title") or d.get("filename"),
                           more=lambda d: [d.get("filename"), d.get("summary"), d.get("tags")],
                           hint=lambda d: d.get("filename") or "", icon="file", link="documents")


class MemoryFact(BaseModel):
    fact: str


@app.post("/api/ui/memory")
def ui_memory_add(body: MemoryFact):
    """«What I know about you» → add: one sentence of the owner."""
    ok, out = engine._memory_service.save_note([body.fact])
    if not ok:
        if "Archive" in str(out):
            raise HTTPException(status_code=502, detail=tr("Memory not reachable"))
        raise HTTPException(status_code=422, detail=tr("Not saved: write one short sentence."))
    return {"status": "ok", **out}


@app.patch("/api/ui/memory/{memory_id}")
def ui_memory_correct(memory_id: int, body: MemoryFact):
    if not body.fact.strip():
        raise HTTPException(status_code=422, detail=tr("Not saved: write one short sentence."))
    try:
        saved = engine._memory_service.correct(memory_id, body.fact)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=tr("This memory is no longer there")) from exc
    except MemoryUnavailable:
        saved = False
    if not saved:
        raise HTTPException(status_code=502, detail=tr("Memory not reachable"))
    return {"status": "ok", "id": memory_id}


@app.delete("/api/ui/memory/{memory_id}")
def ui_memory_forget(memory_id: int):
    if not engine._memory_service.forget(memory_id):
        raise HTTPException(status_code=502, detail="memory not removed")
    return {"status": "forgotten", "id": memory_id}


def _chat_route(*args, **kwargs):
    return engine._memory_service._route_archive(*args, **kwargs)


def _forget_if_excluded(session_id: str, body: dict, out: Any) -> Any:
    """«Don't use for training» (docs/work/2026-10-30-training-dataset): Metis drops the saved turns."""
    if is_yes(body.get("training_off")):
        sid = str(session_id or (out.get("session_id") if isinstance(out, dict) else "") or "")
        turn_trace.forget_session(engine._hub, sid)
    return out


def _library_tool(query: str, use: str) -> dict:
    """Tool ``models_search``: the models found; with an exact name its versions, sizes and what suits this computer."""
    from core.services import model_library
    found = model_library.search(query, use, limit=12, hw=model_library.hardware())
    exact = next((m for m in found["models"] if m.get("exact")), None)
    if not exact:
        return found
    try:
        one = model_library.versions(query, use, model_library.hardware())
        return {**one, "versions": one["versions"][:12], "fit_legend": model_library.FIT_LEGEND}
    except model_library.LibraryError as exc:
        return {**found, "detail": str(exc)}


def _chat_tool(fn, **kwargs):
    try:
        if fn is chat_sessions.tool_tag:
            return _forget_if_excluded(kwargs.get("session_id", ""), kwargs, fn(_chat_route, **kwargs))
        return fn(_chat_route, **kwargs)
    except chat_sessions.ChatSessionsError as exc:
        return {"error": exc.detail, "status": exc.status}


def _chats(fn, *args, **kwargs):
    try:
        return fn(_chat_route, *args, **kwargs)
    except chat_sessions.ChatSessionsError as exc:
        if exc.status >= 500:
            logger.warning("[🔄] event=ui_chats_archive_failed detail=%s", exc.detail)
        raise HTTPException(status_code=exc.status, detail=exc.detail)


@app.post("/api/chats/tag")
def chats_tag(body: dict = Body(...)):
    """``chat_tag`` over REST (same handler)."""
    out = _chats(chat_sessions.tool_tag, **{k: v for k, v in body.items() if k in (
        "tags", "remove", "title", "pinned", "color", "session_id", "replace", "training_off")})
    return _forget_if_excluded(body.get("session_id", ""), body, out)


def _filed(out: tuple[bool, Any]):
    ok, answer = out
    if not ok:
        raise HTTPException(409, answer)
    return answer


@app.post("/api/files/move")
def files_move(body: dict = Body(...)):
    """``file_move`` over REST (same handler): the buttons of the clients."""
    return _filed(engine.filing.move(place=str(body.get("place") or ""), file=str(body.get("file") or "")))


@app.post("/api/files/undo")
def files_undo(body: dict = Body(default={})):
    """``file_undo`` over REST (same handler)."""
    return _filed(engine.filing.undo(file=str(body.get("file") or "")))


@app.get("/api/chats")
def chats_list(tag: str = "", query: str = "", limit: int = 10):
    """``chat_list`` over REST (same handler)."""
    return _chats(chat_sessions.tool_list, tag=tag, query=query, limit=limit)


@app.get("/api/ui/chats")
def ui_chats(q: str = "", tag: str = "", since: str = "", until: str = "", pinned: Optional[bool] = None,
             limit: int = 30, offset: int = 0):
    """WebUI history sidebar: conversations newest first (pinned on top), search, tag and date filter."""
    return _chats(chat_sessions.list_chats, q=q, tag=tag, since=since, until=until, pinned=pinned,
                  limit=limit, offset=offset)


@app.get("/api/ui/search/chats")
def ui_search_chats(q: str = "", limit: int = 5):
    """«Search everything»: conversations whose title or messages hold the words (Archive searches the text)."""
    from hestia_common import search as _search
    if not _search.words(q):
        return {"items": []}
    try:
        rows = chat_sessions.list_chats(_chat_route, q=q, limit=max(1, min(int(limit or 5), _search.MAX_LIMIT)))
    except chat_sessions.ChatSessionsError as exc:
        raise HTTPException(status_code=502, detail=exc.detail) from exc
    return {"items": [_search.hit(c.get("title"), hint=chat_sessions.local_time(c.get("last_at"))[:10], icon="chat",
                                  link=f"chat:{c.get('session_id')}") for c in rows.get("items") or []]}


@app.get("/api/ui/chats/tags")
def ui_chats_tags():
    return _chats(chat_sessions.tags)


@app.get("/api/ui/chats/{session_id}/messages")
def ui_chats_messages(session_id: str, limit: int = 200):
    """Messages of one conversation (oldest first) to open it again in the chat."""
    return _chats(chat_sessions.messages, session_id, limit=limit)


@app.put("/api/ui/chats/{session_id}")
def ui_chats_meta(session_id: str, body: dict = Body(...)):
    """Title, tags (`tags` replace, `add_tags`, `remove_tags`), pinned, training_off; returns the previous meta as
    `before`."""
    return _forget_if_excluded(session_id, body, _chats(chat_sessions.set_meta, session_id, {**body, "client": "webui"}))


@app.delete("/api/ui/chats/{session_id}")
def ui_chats_delete(session_id: str):
    """The owner deletes a conversation (messages, title, tags, pin); its saved training turns are dropped too."""
    out = _chats(chat_sessions.delete, session_id)
    turn_trace.forget_session(engine._hub, session_id)
    return out


@app.get("/api/ui/documents")
def ui_documents_list(limit: int = 100, domain: str = "", permanent: Optional[bool] = None):
    """Documents Hestia keeps (newest first), with domain / permanent filters."""
    return _ui_doc(ui_documents.list_documents, limit=limit, domain=domain, permanent=permanent)


@app.get("/api/ui/documents/search")
def ui_documents_search(query: str = "", limit: int = 8):
    """Semantic search over document passages (the one the chat uses)."""
    return _ui_doc(ui_documents.search, query, limit=limit)


@app.post("/api/ui/documents")
def ui_documents_add(req: UiDocumentUpload):
    """Add a file (base64, from the SDK upload helper): archived in the background like a chat attachment."""
    max_bytes = _oracle_settings.get_int(_oracle_settings.DOC_MAX_ARCHIVE_MB, 1) * 1024 * 1024
    return _ui_doc(ui_documents.ingest, req.name, req.mime, req.data_b64, max_bytes)


@app.patch("/api/ui/documents/{document_id}/permanent")
def ui_documents_permanent(document_id: str, req: UiDocumentPermanent):
    """Keep a document for good (never pruned) or make it temporary again."""
    return _ui_doc(ui_documents.set_permanent, document_id, req.is_permanent)


@app.delete("/api/ui/documents/{document_id}")
def ui_documents_delete(document_id: str):
    return _ui_doc(ui_documents.delete, document_id)



@app.get("/api/llm/models")
def llm_models_endpoint(provider: str = "ollama", use: str = ""):
    """Model choices of a named provider (chain editor in Models); ``use`` = chat | embedding → only those that fit."""
    from core.services import llm_providers
    return {"provider": provider, "options": llm_providers.model_options(provider, use)}


@app.get("/api/llm/brain/models")
def llm_brain_models_endpoint(agent: str = "claude"):
    """Choices of «External agent model» (Themis ``options_source``)."""
    from core.services import claude_program
    from core.services.model_names import model_label
    if agent == "codex":
        return {"options": [{"value": v, "label": label} for v, label in _oracle_settings.CODEX_MODELS]}
    claude_program.refresh()
    return {"options": [{"value": r["value"], "label": model_label("claude", r["value"])} for r in claude_program.models()]}


@app.get("/api/llm/providers")
def llm_providers_endpoint(check: bool = False):
    """Named providers (setting oracle.providers): type, address, key set (never the key), availability,
    models out of quota; ``check`` also lists each available provider's models."""
    from core.services import llm_providers
    from agents.providers import PROVIDER_TYPES
    types = [{"value": t, "label": label} for t, label in llm_providers.TYPES.items()]
    return {"status": "ok", "providers": llm_providers.public_view(check=check), "types": types,
            "class_types": sorted(PROVIDER_TYPES)}


@app.get("/api/llm/chains")
def llm_chains_endpoint():
    """Chains (setting oracle.chains) with each step's state (available, out of quota until)."""
    from core.services import llm_chains
    return {"status": "ok", "chains": llm_chains.chains_view()}


@app.get("/api/llm/usecases")
def llm_usecases_endpoint():
    """Every use case — Oracle's, the ones modules declare in their Hub registration, undeclared ones seen —
    with its effective chain, mode and thinking (overrides: setting oracle.usecases)."""
    from core.services import llm_chains
    return {"status": "ok", "usecases": llm_chains.usecases_view(), "modes": [
        {"value": v, "label": label} for v, label in llm_chains.MODES]}


@app.get("/api/llm/usecases/{use_case}")
def llm_usecase_status_endpoint(use_case: str):
    """What an OpenAI-compatible chat on *use_case* uses now (Forge engine ``oracle``): first usable step,
    context window, whether any usable step is billed."""
    from core.services.llm_gateway import usecase_status
    return {"status": "ok", **usecase_status(use_case)}


# ── External agent MCP bridge (dossier 2026-10-19-oracle-blocks §D): loopback only, one token per turn ─────
def _bridge_guard(request: Request) -> None:
    host = (request.client.host if request.client else "") or ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="bridge is loopback only")


@app.get("/api/agent-bridge/{token}/tools")
def agent_bridge_tools(token: str, request: Request):
    """Tools of the external agent's running turn (the stdio MCP bridge's tools/list)."""
    from core.services import external_agent
    _bridge_guard(request)
    try:
        return {"tools": external_agent.list_tools(token)}
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown or finished turn")


@app.post("/api/agent-bridge/{token}/call")
def agent_bridge_call(token: str, body: dict, request: Request):
    """Run one tool for the external agent (same handler, approval gate and logs as the internal loop)."""
    from core.services import external_agent
    _bridge_guard(request)
    try:
        return external_agent.call_tool(token, str(body.get("name") or ""), body.get("params") or {})
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown or finished turn")


@app.get("/api/llm/usage")
def llm_usage_endpoint(group: str = "module", days: int = 7, module: str = "", session_id: str = "",
                       use_case: str = ""):
    """Usage of the models (panel Brain → Usage): sums of the calls of the last *days* grouped by
    module | session | usecase | model | step | day (rows kept in Archive, store ``llm-usage``)."""
    from core.services import llm_usage
    try:
        data = llm_usage.query("summary", {"group": group, "days": days, "module": module,
                                           "session_id": session_id, "use_case": use_case})
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=f"usage not readable: {exc}")
    return {"status": "ok", **(data if isinstance(data, dict) else {"rows": []})}


@app.get("/api/llm/usage/calls")
def llm_usage_calls_endpoint(days: int = 7, module: str = "", session_id: str = "", use_case: str = "",
                             limit: int = 100):
    """Latest single calls (newest first), e.g. the detail of one session."""
    from core.services import llm_usage
    try:
        data = llm_usage.query("rows", {"days": days, "module": module, "session_id": session_id,
                                        "use_case": use_case, "limit": limit})
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=f"usage not readable: {exc}")
    return {"status": "ok", **(data if isinstance(data, dict) else {"rows": []})}


@app.on_event("startup")
def register_on_hub_startup():
    """Register on Hub now and keep re-registering (Hub restarts lose the registry)."""
    _oracle_settings.settings.start()
    try:   # keys saved by the setup after the container was created
        from core.services import llm_providers
        llm_providers.reload_keys()
    except Exception as exc:
        logger.warning("[🔄] event=oracle_keys_reload_failed error=%s", exc)
    engine._vector_keeper.kick()      # memories and documents without the vector of the model in use
    threading.Thread(target=_log_ollama_context, daemon=True, name="ollama-context-check").start()
    _register_on_hub()
    try:
        from hestia_common.startup_utils import start_hub_keepalive
        start_hub_keepalive(_register_on_hub, logger=logger)
    except ImportError:
        logger.warning("[🔄] event=hub_keepalive_unavailable reason=hestia_common_missing")


def _log_ollama_context():
    """Read the window of the models Ollama has loaded (core.services.local_window) and log what Oracle sends."""
    from core.services import local_window
    opts = _oracle_settings.ollama_request_options()
    loaded = local_window.refresh_ollama()
    logger.info("event=ollama_context_config mode=runtime keep_alive=%s loaded=%s", opts["keep_alive"],
                loaded or "none")


def _register_on_hub():
    hub_api_url = os.getenv(
        "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
    service_base_url = os.getenv(
        "ORACLE_SERVICE_BASE_URL", "http://hestia_oracle:19004")
    payload = {
        "name": "oracle",
        "base_url": service_base_url,
        "health_endpoint": "/health",
        "service_type": "core",
        "service_version": os.getenv("ORACLE_SERVICE_VERSION", "1.0.0"),
        "tags": ["core", "chat"],
        "topology_tags": ["layer:cognition", "domain:llm", "status:stable"],
        "capabilities": {
            "chat_endpoint": "/api/chat",
            "mcp_endpoint": f"{service_base_url.rstrip('/')}/mcp",
            **ui.capabilities(service_base_url),
            **_voice_capabilities(),
            **transfer.capabilities(),
            **_llm_setup.downloads().capabilities(),
        },
    }
    try:
        resp = requests.post(
            f"{hub_api_url}/registry/register", json=payload, timeout=4)
        if resp.status_code < 400:
            logger.debug("event=registered_hub_hub_base_url Registered on Hub | hub=%s base_url=%s",
                         hub_api_url, service_base_url)
        else:
            logger.warning("event=hub_registration_non_success_status Hub registration non-success | status=%s body=%s",
                           resp.status_code, resp.text[:200])
    except Exception as exc:
        logger.warning(
            "event=hub_registration_failed_non_fatal Hub registration failed (non-fatal): %s", exc)


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    notify_target: Optional[str] = None
    force_notification_compiler: Optional[bool] = False
    client_instructions: Optional[str] = None
    # Client name (telegram, webui…): personal chat settings resolve session → client → profile (Themis)
    client: Optional[str] = None
    save_history: bool = True
    # Mode: quick (1 call, no tools) · auto (classify+loop) · thinking (always loop, reasoning) ·
    # cot (deep reasoning, step by step). Empty = the user's setting oracle.chat.mode (Themis).
    mode: str = ""
    # Which use-case model: generic (daily), reasoning (deep), code (coding)
    model: str = "generic"
    # Messages written while the assistant could not answer ([{text, written_at}], oldest first): answered in one
    # turn where the model decides how (oracle-offline v3 C). `message` is ignored when this is set.
    queued: Optional[list[dict]] = None
    # The earlier message the user replied to or quoted ({text, from: assistant|user|notification, at, ref}):
    # context for this turn only, never saved as the user's text (docs/work/2026-10-23-telegram-from-scratch §5.10).
    quoted: Optional[dict] = None
    # The turn was heard and is answered aloud (WebUI «Talk», Telegram voice note with spoken replies): the answer
    # follows the voice contract (docs/work/2026-11-06-living-hestia F1).
    spoken: bool = False
    # Who is on the owner's screen ({who: [assistant, pet], places: [names of blocks]}): the model may give them
    # orders, sent back as `mascot.stage` signals (docs/work/2026-12-22-mascot-game).
    stage: Optional[dict] = None


class ChatResponse(BaseModel):
    reply: str
    domain_used: str
    session_id: str  # 🆕 We return it so the frontend can remember it


class FormatRequest(BaseModel):
    command: str
    payload: object
    response_prompt: Optional[str] = None
    client_instructions: Optional[str] = None
    client: Optional[str] = None          # personal chat settings (tone…) of this client
    thinking: bool = False
    max_length: Optional[int] = None
    locale: str = ""   # empty → the owner's language setting (themis.personal.language)


class FormatResponse(BaseModel):
    text: str


class NotificationCompileRequest(BaseModel):
    message: str
    session_id: str
    notify_target: Optional[str] = None


class NotificationCompileResponse(BaseModel):
    ok: bool
    message: str
    signals: list[dict]


class QuestionAnswerRequest(BaseModel):
    session_id: str
    question_id: str
    answer: str
    client: Optional[str] = None  # e.g. "telegram", "web", "voice"


class SteerRequest(BaseModel):
    session_id: str
    text: str
    id: Optional[str] = None   # the client's id of the text: the signal chat.steer_taken gives it back


QualityLabel = Literal["excellent", "good", "mixed", "poor", "rejected"]


class FeedbackRequest(BaseModel):
    session_id: Optional[str] = None
    interaction_id: Optional[str] = None
    source_client: Optional[str] = None
    quality_label: Optional[str] = None
    quality_score: Optional[int] = Field(default=None, ge=1, le=5)
    outcome_label: Optional[str] = None
    feedback_text: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)


class FeedbackResponse(BaseModel):
    ok: bool
    feedback: dict[str, Any]


class AthenaHintIngestRequest(BaseModel):
    hint_id: Optional[str] = None
    source: str = "athena"
    hint_type: str = "focus_brief"
    session_id: Optional[str] = None
    domain: Optional[str] = None
    domains: list[str] = Field(default_factory=list)
    priority: str = "normal"
    summary: str
    brief: dict[str, Any] = Field(default_factory=dict)
    gate: dict[str, Any] = Field(default_factory=dict)
    retrospective: dict[str, Any] = Field(default_factory=dict)
    ttl_seconds: Optional[int] = None
    trace_id: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def _external_agent_answers() -> bool:
    """External mode (Claude Code, Codex) with the agent logged in: the agent answers the turn, not the chain."""
    from core.services import external_agent, llm_chains
    return external_agent.mode_for(llm_chains.GENERAL) == "external" and external_agent.available()[0]


def _models_state() -> str:
    try:
        from core.services import llm_chains
        with llm_bus.priority(llm_bus.CHAT):
            if _external_agent_answers():
                return "ok"
            return llm_chains.models_state()["state"]
    except Exception:
        return "ok"


def _no_usable_model() -> bool:
    """Every step of the general chain is out of quota or not configured. A chain that only failed recently is
    still tried (a success clears it), so the chat refuses only what cannot work."""
    try:
        from core.services import llm_chains
        # 2026-11-28: every message was queued while Claude Code (external mode) worked.
        with llm_bus.priority(llm_bus.CHAT):       # the owner's own message: what he forced counts
            if _external_agent_answers():
                return False
            return llm_chains.models_state()["usable_steps"] == 0
    except Exception:
        return False


@app.get("/health")
def health_endpoint():
    # `models`: ok | limited | none — Argus turns it into «Limited» / «Not available» (oracle-offline v3 E).
    return {"status": "ok", "service": "hestia_oracle", "models": _models_state()}


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    rows = log_buffer.query(limit=limit, level=level, contains=contains)
    return {
        "service": "hestia_oracle",
        "count": len(rows),
        "logs": rows,
    }

app.include_router(create_log_control_router("hestia_oracle"))

@app.get("/api/tasks")
def list_background_tasks(
    limit: int = 100,
    task_type: str | None = None,
    lifecycle_state: str | None = None,
):
    rows = engine.list_background_tasks(
        limit=limit,
        task_type=task_type,
        lifecycle_state=lifecycle_state,
    )
    return {
        "count": len(rows),
        "tasks": rows,
    }


@app.get("/api/tasks/{task_id}")
def get_background_task(task_id: str):
    row = engine.get_background_task(task_id)
    if not row:
        raise HTTPException(
            status_code=404, detail=f"task '{task_id}' not found")
    return {"task": row}


@app.post("/api/athena/hints")
def ingest_athena_hint_endpoint(req: AthenaHintIngestRequest, request: Request):
    """Ingest advisory hints produced by Athena through Hub-routed calls."""
    try:
        trace_id = str(
            request.headers.get("X-Trace-Id") or req.trace_id or "").strip() or None
        result = engine.ingest_athena_hint(
            hint_payload=req.model_dump(exclude_none=True),
            trace_id=trace_id,
        )
        return result
    except Exception as e:
        logger.exception(
            "event=unhandled_error_ingest_athena_hint_endpoint Unhandled error in Athena hint ingest endpoint")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/athena/hints")
def list_athena_hints_endpoint(session_id: str | None = None, limit: int = 20):
    try:
        rows = engine.list_athena_hints(session_id=session_id, limit=limit)
        return {
            "count": len(rows),
            "hints": rows,
        }
    except Exception as e:
        logger.exception(
            "event=unhandled_error_list_athena_hints_endpoint Unhandled error in Athena hints list endpoint")
        raise HTTPException(status_code=500, detail=str(e))


# Last real user interaction (Telegram/UI chats carry notify_target; internal
# callers like Argus narration do not). The shared state lives in Chronos (assistant
# presence): each user chat pings it; /api/activity stays as a thin local alias.
_LAST_USER_ACTIVITY = {"ts": 0.0}
from core.services.oracle_presence import presence as _presence, presence_instructions  # noqa: E402


def _mark_user_activity(notify_target: Optional[str], client: Optional[str] = None) -> dict | None:
    """Mark a real user chat (Telegram sends notify_target, the WebUI only its client name). Returns the presence
    state read BEFORE the ping (so the assistant sees how long the user was away, e.g. to say "welcome back")."""
    if not notify_target and not client:
        return None
    _LAST_USER_ACTIVITY["ts"] = time.time()
    state = _presence.get()
    _presence.ping(client or "chat", "chat", force=True)
    return state


@app.get("/api/activity")
def user_activity():
    ts = _LAST_USER_ACTIVITY["ts"]
    return {"last_user_activity_ts": ts or None,
            "idle_seconds": int(time.time() - ts) if ts else None}


def _with_personal_settings(client_instructions: Optional[str], client: Optional[str], session: str,
                            presence_state: dict | None = None) -> str:
    """Client presentation contract + the user's tone/instructions (oracle.chat.*, Themis)
    + one line of assistant presence (state, last interaction, style/notice effects)."""
    parts = [str(client_instructions or "").strip(),
             *_oracle_settings.chat_instructions(client=client or "", session=session),
             *presence_instructions(presence_state),
             *(_awareness_lines() if presence_state is not None else [])]
    return "\n".join(p for p in parts if p)


def _awareness_lines() -> list[str]:
    """Owner turns only: today's mood, the last notifications sent, the last things opened (living-hestia F3)."""
    try:
        return awareness.lines_for_turn(engine._hub, _oracle_settings.get_int(_oracle_settings.AWARENESS_ITEMS, 0))
    except Exception as exc:  # never blocks a turn
        logger.warning("[🔄] event=awareness_failed error=%s fallback=no_lines", exc)
        return []


def _model_failure(exc: Exception) -> HTTPException:
    """The answer of an endpoint that needed a model and got none: 503 «no model now» (the caller waits or writes it
    itself), 504 when its place in line expired, 500 only for a fault of Oracle."""
    from core.services import llm_chains
    status = 503 if isinstance(exc, llm_chains.ChainExhausted) else 504 if isinstance(exc, llm_bus.Expired) else 500
    return HTTPException(status_code=status, detail=getattr(exc, "said", "") or str(exc))


def _ask_to_go_on(req: ChatRequest, session: str) -> list[str] | None:
    """Nobody can answer only because of the owner's own rules (a limit, a graphics card in use): he is asked, with the
    names of this moment. Written here, no model needed. The message is not lost: his choice sends it again."""
    from core.services import service_rules, stream_emitter
    if req.queued or req.spoken or service_rules.asked_to_wait(session) or not req.message.strip():
        return None
    with llm_bus.priority(llm_bus.CHAT):
        ask = service_rules.question("oracle.general")
    if not ask:
        return None
    logger.info("[🔄] event=chat_asks_to_go_on session_id=%s service=%s", session, ask["service"])
    return [stream_emitter.emit_token(ask["prompt"]), stream_emitter.emit_final(ask["prompt"]),
            engine.ask_question(session, f"ask_{uuid.uuid4().hex[:12]}", tr("Choose"), ask["prompt"], kind="single_choice",
                                options=ask["options"], resume=True, again={"message": req.message, "service": ask["service"]})]


@app.post("/api/chat")
def chat_endpoint(req: ChatRequest, request: Request):
    # Who started this turn comes from the routed headers, never from the body (Cindy 6, hestia_common.origin).
    from hestia_common import origin as _origin
    turn_origin = _origin.parse(dict(request.headers), req.client or "")
    presence_state = (_mark_user_activity(req.notify_target, req.client)
                      if turn_origin["level"] == "user" else None)
    try:
        current_session = req.session_id if req.session_id else str(
            uuid.uuid4())
        # The model and the level picked with the button of the chat, for this conversation only.
        pick = thinking_levels.read_pick(req.client or "", current_session) if turn_origin["level"] == "user" else {}

        # No model can answer (every step out of quota or not configured): refuse like an unreachable Oracle, so
        # the client queues the message and it is answered when a model is back (oracle-offline v3 E).
        with thinking_levels.picked(pick):
            unable = _no_usable_model()
        if unable:
            asked = _ask_to_go_on(req, current_session) if turn_origin["level"] == "user" else None
            if asked:
                return StreamingResponse(iter(asked), media_type="application/x-ndjson")
            logger.warning("[🔄] event=chat_refused_no_models session_id=%s", current_session)
            return JSONResponse(status_code=503, content={"detail": "no model available", "models": "none"})
        if turn_origin["level"] == "user" and not req.queued:
            # A written or spoken message answers the assistant's open question (it is in the history).
            engine.close_open_questions(current_session)
            if req.save_history is not False:
                # The message she wrote first goes in this conversation, before his (docs/work/2026-11-16-name-everywhere).
                from core.services import opener_history
                if opener_history.absorb(engine._hub, _chat_route, current_session):
                    from core.services import external_agent
                    external_agent.note_internal_turn(current_session)
        mode = _oracle_settings.chat_mode(req.mode, client=req.client or "", session=current_session)
        message, instructions = req.message, quoted_context.with_instructions(req.client_instructions, req.quoted)
        if req.spoken:
            instructions = "\n".join(p for p in (instructions, _prompt_config.voice_turn_contract()) if p)
        # Emoji reactions (living-hestia F4): only clients that can show them get the prompt line and the filter.
        reacts = (req.client or "") in reaction_marker.CLIENTS and turn_origin["level"] == "user"
        if reacts:
            instructions = "\n".join(p for p in (instructions, reaction_marker.INSTRUCTION) if p)
        stage = clean_stage(req.stage) if turn_origin["level"] == "user" else None
        if stage:
            instructions = "\n".join(p for p in (instructions, stage_marker.instruction(stage)) if p)
        queued = [q for q in (req.queued or []) if isinstance(q, dict) and str(q.get("text") or "").strip()]
        if queued:
            message = queued_chat.compose(queued)
            instructions = queued_chat.instructions(queued, instructions)
            mode = "thinking" if len(queued) > 1 else mode  # the agent loop: ask_user may be needed
            logger.info("event=chat_queued_batch session_id=%s items=%d", current_session, len(queued))
        # Return the Engine's output as a continuous stream (LLM usage counted for this session)
        stream = engine.chat(
                message, current_session,
                notify_target=req.notify_target,
                force_notification_compiler=bool(req.force_notification_compiler),
                client_instructions=_with_personal_settings(
                    instructions, req.client, current_session, presence_state),
                save_history=req.save_history,
                mode=mode,
                model=req.model,
                client=req.client or "",
                origin=turn_origin)
        if reacts:
            stream = reaction_marker.filter_stream(stream)
        if stage:
            stream = stage_marker.filter_stream(stream, stage["stickers"])
        # The owner's turn goes ahead of background work in the local-model queue (llm_bus).
        stream = thinking_levels.bind(llm_bus.bind(background_jobs.bind(stream, turn_origin),
                                                   llm_bus.for_origin(turn_origin)), pick)
        stream = llm_stats.bind_session(current_session, stream, client=req.client or "")
        # The turn runs on its own: a client that leaves never stops it, its answer is finished and saved; the
        # response only follows it (docs/work/2026-11-27-chat-turn-survives).
        turn = live_turns.start(current_session, stream, user_message=req.message if not queued else message,
                                client=req.client or "")
        return StreamingResponse(live_turns.follow(turn), media_type="application/x-ndjson",
                                 headers={"X-Hestia-Turn": turn.id})
    except Exception as e:
        logger.exception(
            "event=unhandled_error_chat_endpoint_session Unhandled error in chat endpoint | session=%s", req.session_id)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/document")
async def chat_document_endpoint(
    message: str = Form(default=""),
    session_id: Optional[str] = Form(default=None),
    notify_target: Optional[str] = Form(default=None),
    client_instructions: Optional[str] = Form(default=None),
    filename: Optional[str] = Form(default=None),
    file: UploadFile = File(...),
    client: Optional[str] = Form(default=None),
):
    """Accept any file type and stream an NDJSON analysis back to the caller.

    Accepts: images, PDFs, audio, video, office docs, text/code files.
    Capability-aware: uses model vision/audio features when available,
    falls back to local extraction (WhisperX, CLIP, YOLO, python-docx, etc.)
    otherwise.
    """
    presence_state = _mark_user_activity(notify_target, client)
    from hestia_common import file_kinds
    content_type = file_kinds.mime_of(filename or file.filename, file.content_type)
    if not file_kinds.readable(content_type):
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type: '{content_type}'. Send images, PDFs, audio, video, or office/text documents.",
        )

    try:
        file_bytes = await file.read()
        current_session = session_id if session_id else str(uuid.uuid4())
        resolved_filename = filename or file.filename or None

        # Infer a sensible default message per file category
        default_message = "Analyse this file."
        if content_type.startswith("audio/") or content_type.startswith("video/"):
            default_message = "Transcribe and summarise this audio/video file."
        elif content_type.startswith("image/"):
            default_message = "Describe this image."
        elif content_type == "application/pdf":
            default_message = "Summarise and analyse this document."
        if not message.strip():  # no words from the owner: the answer follows the language setting
            from hestia_common import identity as _identity
            default_message += f" Answer in {_identity.LANGUAGES.get(_prompt_config.owner_language(), 'English')}."

        from hestia_common import origin as _origin
        stream = llm_bus.bind(engine.analyze_document(
                file_bytes=file_bytes,
                mime_type=content_type,
                user_message=message.strip() or default_message,
                own_words=message.strip(),
                session_id=current_session,
                notify_target=notify_target,
                client_instructions=_with_personal_settings(client_instructions, client, current_session,
                                                            presence_state),
                filename=resolved_filename,
            ), llm_bus.for_origin(_origin.parse({}, client or "")))
        # Like a chat turn: it ends and is saved even when the client leaves (docs/work/2026-11-27-chat-turn-survives).
        turn = live_turns.start(current_session, stream, client=client or "", kind="document",
                                user_message=f"[File: {resolved_filename or content_type}] {message.strip()}".strip())
        return StreamingResponse(live_turns.follow(turn), media_type="application/x-ndjson",
                                 headers={"X-Hestia-Turn": turn.id})
    except Exception as exc:
        logger.exception(
            "event=unhandled_error_document_endpoint Unhandled error in document endpoint")
        raise HTTPException(status_code=500, detail=why(exc))


class DocumentJsonRequest(BaseModel):
    """Same as /api/chat/document but JSON (base64): the Hub envelope cannot carry
    multipart, so Hub clients (WebUI) use this one."""
    message: str = ""
    session_id: Optional[str] = None
    notify_target: Optional[str] = None
    client_instructions: Optional[str] = None
    client: Optional[str] = None
    filename: Optional[str] = None
    mime_type: str = "application/octet-stream"
    content_base64: Optional[str] = None
    data_uri: Optional[str] = None


@app.post("/api/chat/document/json")
async def chat_document_json_endpoint(req: DocumentJsonRequest):
    import base64
    import binascii

    raw = req.content_base64 or ""
    mime = (req.mime_type or "").split(";")[0].strip().lower()
    if not raw and req.data_uri and "," in req.data_uri:
        header, raw = req.data_uri.split(",", 1)
        if header.startswith("data:") and mime in ("", "application/octet-stream"):
            mime = header[5:].split(";")[0].strip().lower()
    try:
        file_bytes = base64.b64decode(raw, validate=False)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="content_base64/data_uri is not valid base64")
    if not file_bytes:
        raise HTTPException(status_code=400, detail="empty document")

    class _Upload:  # minimal UploadFile stand-in for the multipart endpoint
        def __init__(self):
            self.content_type = mime
            self.filename = req.filename

        async def read(self):
            return file_bytes

    return await chat_document_endpoint(
        message=req.message, session_id=req.session_id, notify_target=req.notify_target,
        client_instructions=req.client_instructions, filename=req.filename, file=_Upload(), client=req.client)


@app.post("/api/format", response_model=FormatResponse)
def format_endpoint(req: FormatRequest, request: Request):
    trace_id = str(request.headers.get("X-Trace-Id") or "").strip()
    if trace_id:
        logger.info(
            "event=format_request_received trace_id=%s command=%s payload_type=%s",
            trace_id,
            req.command,
            type(req.payload).__name__,
        )
    try:
        text = engine.format_payload(
            command=req.command,
            payload=req.payload,
            response_prompt=req.response_prompt,
            client_instructions=_with_personal_settings(req.client_instructions, req.client, "")
            if req.client else req.client_instructions,
            thinking=req.thinking,
            max_length=req.max_length,
            locale=req.locale,
            variant_seed=trace_id or None,
        )
        if trace_id:
            logger.info(
                "event=format_request_completed trace_id=%s command=%s output_chars=%s",
                trace_id,
                req.command,
                len(text or ""),
            )
        return {"text": text}
    except Exception as e:
        logger.exception(
            "event=unhandled_error_format_endpoint trace_id=%s Unhandled error in format endpoint",
            trace_id,
        )
        raise _model_failure(e)


@app.post("/api/subscriptions/compile", response_model=NotificationCompileResponse)
def compile_subscription_endpoint(req: NotificationCompileRequest):
    try:
        result = engine.compile_notification_shortcut(
            user_message=req.message,
            session_id=req.session_id,
            notify_target=req.notify_target,
        )
        return result
    except Exception as e:
        logger.exception(
            "event=unhandled_error_compile_endpoint Unhandled error in compile endpoint")
        raise _model_failure(e)


class ChatReactionRequest(BaseModel):
    session_id: str
    emoji: str = ""          # "" = the owner took the reaction away
    text: str = ""           # start of the assistant message he reacted to (context for the next turn)


@app.post("/api/chat/reaction")
def chat_reaction(req: ChatReactionRequest):
    """The owner reacted with an emoji to one of Hestia's messages (WebUI, Telegram): one short history line so the
    next turn knows it (docs/work/2026-11-06-living-hestia F4). No LLM call."""
    emoji = str(req.emoji or "").strip()[:8]
    quoted = " ".join(str(req.text or "").split())[:120]
    if not req.session_id.strip():
        raise HTTPException(status_code=400, detail=tr("missing session_id"))
    line = (f"(the owner reacted {emoji} to your message «{quoted}»)" if emoji and quoted
            else f"(the owner reacted {emoji} to your last message)" if emoji
            else f"(the owner removed the reaction to your message «{quoted}»)" if quoted
            else "(the owner removed the reaction to your last message)")
    try:
        engine._hub.post("/chat/history", {"session_id": req.session_id, "role": "user", "content": line})
    except Exception as exc:
        logger.warning("[🔄] event=chat_reaction_not_saved session_id=%s error=%s", req.session_id, exc)
        raise HTTPException(status_code=502, detail=failures.why(exc, archive=True).text)
    from core.services import external_agent
    external_agent.note_internal_turn(req.session_id)    # the external brain reads the history again: it is not in its session
    logger.info("event=chat_reaction_saved session_id=%s emoji=%s", req.session_id, emoji or "-")
    return {"ok": True, "line": line}


class ChatOpenerRequest(BaseModel):
    reasons: list[str] = []      # why she writes now (mood, what an area noticed…), short lines
    avoid: list[str] = []        # what she already wrote lately
    past: list[str] = []         # the last days: how the owner was, what she wrote and whether they answered


@app.post("/api/chat/opener")
def chat_opener(req: ChatOpenerRequest):
    """She writes first: one or two sentences in the persona from the reasons Athena brings, what Oracle remembers
    of the owner and the awareness lines (docs/work/2026-11-12-identity-and-proactivity). Oracle only writes: Athena
    decides when, Hermes delivers. ``{"text": ""}`` = nothing true to say now."""
    from core.services import opener
    if _no_usable_model():
        raise HTTPException(status_code=503, detail="no model available")
    try:
        return opener.write(engine._ask_analyst, reasons=req.reasons, avoid=req.avoid, past=req.past,
                            memory_service=engine._memory_service, awareness=_awareness_lines(),
                            now_context=engine._current_datetime_context())
    except Exception as exc:
        logger.warning("[🔄] event=chat_opener_failed error=%s fallback=no_message", str(exc)[:200])
        raise HTTPException(status_code=503, detail=tr("opener not written"))


@app.post("/api/chat/question-answer")
def question_answer_endpoint(req: QuestionAnswerRequest):
    """Receive a user's answer to a previously emitted question frame.

    Used by any client (Telegram, web, voice) to close out a pending question.
    Returns 200 with {resolved: true} or 404 if question_id is unknown.
    """
    try:
        resolved = engine.answer_question(req.question_id, req.answer)
        if not resolved:
            raise HTTPException(
                status_code=404,
                detail=f"Question '{req.question_id}' not found or already resolved.",
            )
        action = engine.run_question_action(req.question_id, req.answer, client=req.client or "")
        # A question the model asked (ask_user): the client sends `resume.message` as the next chat turn.
        resume = engine.question_resume_message(req.question_id, req.answer)
        return {"resolved": True, "question_id": req.question_id, **({"action": action} if action else {}),
                **({"resume": {"message": resume}} if resume else {})}
    except HTTPException:
        raise
    except ConnectionError as e:
        logger.warning("[🔄] event=question_lookup_failed question_id=%s error=%s", req.question_id, e)
        raise HTTPException(status_code=502, detail=tr("Memory not reachable")) from e
    except Exception as e:
        logger.exception(
            "event=unhandled_error_question_answer_endpoint Unhandled error in question-answer endpoint")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/steer")
def steer_endpoint(req: SteerRequest):
    """«Add now»: a text for the chat turn of this session that is still running (dossier real-test-problems B).

    ``accepted: false`` = no turn is running (or it is ending): the client sends the text as the next message.
    """
    from core.services import steering
    return {"accepted": steering.add(req.session_id, req.text, req.id or "")}


@app.get("/api/chat/live")
def live_turn_endpoint(session_id: str):
    """The chat turn of this session that is running (or just ended): what the owner wrote and the answer so far.
    Clients that come back (page reopened, connection lost) use it to show it and follow it again."""
    turn = live_turns.current(session_id)
    return {"session_id": session_id, "turn": turn.snapshot() if turn else None}


@app.get("/api/chat/live/stream")
def live_turn_stream_endpoint(session_id: str, offset: int = 0, turn_id: str = ""):
    """Follow the running turn again: its NDJSON lines from *offset* (0 = all of it), live until it ends.
    404 when no turn of this session is running or just ended."""
    turn = live_turns.get(session_id, turn_id)
    if turn is None:
        raise HTTPException(status_code=404, detail="no live turn")
    return StreamingResponse(live_turns.follow(turn, offset), media_type="application/x-ndjson",
                             headers={"X-Hestia-Turn": turn.id})


@app.post("/api/chat/stop")
def stop_turn_endpoint(body: dict = Body(...)):
    """«Stop»: the running turn of this session stops at its next step. Leaving the page no longer stops it."""
    session_id = str((body or {}).get("session_id") or "").strip()
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id required")
    return {"session_id": session_id, "stopped": live_turns.stop(session_id)}


@app.get("/api/chat/questions")
def open_questions_endpoint(session_id: str):
    """Questions the assistant asked in this session still waiting for an answer (clients redraw them after a reload)."""
    return {"session_id": session_id, "questions": engine.open_questions(session_id)}


@app.post("/api/feedback", response_model=FeedbackResponse)
def create_feedback_endpoint(req: FeedbackRequest):
    """Capture explicit quality feedback and store it in Archive via Hub route."""
    try:
        record = engine.submit_feedback(
            quality_label=req.quality_label or "mixed",
            quality_score=req.quality_score,
            session_id=req.session_id,
            interaction_id=req.interaction_id,
            source_client=req.source_client,
            outcome_label=req.outcome_label,
            feedback_text=req.feedback_text,
            tags=req.tags,
            payload=req.payload,
        )
        if not record:
            raise HTTPException(
                status_code=502,
                detail="feedback persistence unavailable",
            )
        return {"ok": True, "feedback": record}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "event=unhandled_error_feedback_endpoint Unhandled error in feedback endpoint")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/feedback")
def list_feedback_endpoint(
    session_id: Optional[str] = None,
    quality_label: Optional[QualityLabel] = None,
    source_client: Optional[str] = None,
    limit: int = 200,
):
    """List feedback records for dashboarding or audits."""
    try:
        rows = engine.list_feedback(
            session_id=session_id,
            quality_label=quality_label,
            source_client=source_client,
            limit=limit,
        )
        return {"count": len(rows), "feedback": rows}
    except ConnectionError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        logger.exception(
            "event=unhandled_error_list_feedback_endpoint Unhandled error in list feedback endpoint")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/feedback/export/jsonl")
def export_feedback_jsonl_endpoint(
    session_id: Optional[str] = None,
    quality_label: Optional[QualityLabel] = None,
    source_client: Optional[str] = None,
    limit: int = 1000,
):
    """Export feedback as JSONL for offline quality analysis/training."""
    try:
        jsonl_payload = engine.export_feedback_jsonl(
            session_id=session_id,
            quality_label=quality_label,
            source_client=source_client,
            limit=limit,
        )
        return Response(content=jsonl_payload, media_type="application/x-ndjson")
    except ConnectionError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        logger.exception(
            "event=unhandled_error_feedback_export_endpoint Unhandled error in feedback export endpoint")
        raise HTTPException(status_code=500, detail=str(e))


# ── REST mirrors of Oracle MCP tools (declared paths must exist: Hub
#    discovery, Telegram and the MCP gateway call them via method/path) ──

class MemorySaveRequest(BaseModel):
    fact: str
    domain: str = "general"


@app.post("/api/memory")
def memory_save_endpoint(req: MemorySaveRequest):
    ok, detail = engine._memory_service.save_memory(fact=req.fact, domain=req.domain)
    if not ok:
        raise HTTPException(status_code=502, detail=str(detail))
    return {"status": "saved", "detail": detail}


@app.get("/api/memory")
def memory_search_endpoint(query: str = ""):
    ok, rows = engine._memory_service.search_memories(query=query)
    if not ok:
        raise HTTPException(status_code=502, detail="memory search failed")
    return {"count": len(rows), "memories": rows}


class MemoryNoteRequest(BaseModel):
    facts: Any = ""
    topic: str = ""


@app.post("/api/memory/note")
def memory_note_endpoint(req: MemoryNoteRequest, request: Request):
    """``memory_note``: durable facts from an external AI's conversation. ``X-Hestia-Access`` names the AI."""
    access = request.headers.get("x-hestia-access") or ""
    ok, detail = engine._memory_service.save_note(facts=req.facts, topic=req.topic, access=access)
    if not ok:
        raise HTTPException(status_code=422 if "Archive" not in str(detail) else 502, detail=str(detail))
    return {"status": "saved", **detail}


@app.get("/api/memory/recall")
def memory_recall_endpoint(query: str = ""):
    ok, rows = engine._memory_service.recall(query=query)
    if not ok:
        raise HTTPException(status_code=502, detail="memory recall failed")
    return {"count": len(rows), "memories": rows}


@app.get("/api/assistant/profile")
def assistant_profile_endpoint(client: str = "claude"):
    """``assistant_profile``: the block another AI follows when the user switches Hestia on inside it."""
    return assistant_profile.build(engine._memory_service, client=client)


@app.get("/api/documents/search")
def documents_search_endpoint(query: str):
    ok, chunks = _search_documents(query)
    if not ok:
        raise HTTPException(status_code=503, detail=chunks)
    return {"count": len(chunks), "chunks": chunks}


@app.post("/api/llm/chat")
def llm_chat_endpoint(req: dict, request: Request):
    """OpenAI-compatible chat (messages + tools) along a use case's chain (Forge engine ``oracle``).
    Body: {use_case?: forge.codice, messages, tools?, temperature?, max_tokens?}"""
    from core.services.llm_gateway import LLMGatewayError, chat
    from hestia_common import origin as _origin
    headers = dict(request.headers)
    try:
        with background_jobs.module_call(), llm_bus.priority(llm_bus.module_priority(_origin.parse(headers))), \
                llm_bus.deadline(llm_bus.deadline_from_headers(headers)):
            return chat(req or {})
    except LLMGatewayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


class CodeTaskRequest(BaseModel):
    workdir: str
    prompt: str
    append_system_prompt: str = ""
    max_turns: int = 40
    timeout_seconds: int = 1800


@app.get("/api/llm/code/status")
def llm_code_status_endpoint():
    """Is the Claude Code "code" use case ready (installed, token, worktrees mounted)?"""
    from core.services.claude_code_runner import status
    return {"status": "ok", **status()}


@app.post("/api/llm/code")
def llm_code_endpoint(req: CodeTaskRequest):
    """Run a coding task with Claude Code (Pro/Max subscription) inside a Forge
    worktree. Used by Hephaestus Forge engine `claude`."""
    from core.services.claude_code_runner import ClaudeCodeError, run
    try:
        return run(req.workdir, req.prompt, req.append_system_prompt, req.max_turns, req.timeout_seconds)
    except ClaudeCodeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@app.post("/api/llm/generate")
def llm_generate_endpoint(req: dict, request: Request):
    """
    Plain generation for services: {"prompt": "...", "use_case": "scout.listings", "voice": false}.
    ``voice: true`` = the text is for the owner: Oracle speaks as the assistant (same identity, style and language
    rule as the chat), the module sends only the data and what to say. Default false: a plain tool call.
    ``use_case`` (declared by the module in its Hub registration) picks the chain (setting oracle.usecases,
    default «General use»); the chain tries its steps in order and skips the ones out of quota.
    Returns: {"response": "...", "model": "...", "model_label": "<the name people read>", "provider": "...", "use_case": "...", "chain": "..."}
    """
    from core.services import llm_chains
    from core.services.model_names import model_label
    prompt = str(req.get("prompt") or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="prompt required")
    use_case = str(req.get("use_case") or llm_chains.GENERAL).strip().lower()
    voice, asked = bool(req.get("voice")), prompt
    if voice:
        prompt = f"{_prompt_config.prompt('module_voice_instruction')}\n\n{prompt}"
    from core.services import external_agent
    # With a list of the page Models its own steps answer (the subscription too): one shot needs no tools.
    if external_agent.mode_for(use_case) == "external" and not external_agent.by_list(use_case):
        cfg = external_agent.brain(use_case)
        try:   # external agent, one shot without tools
            with background_jobs.module_call(asked):
                text = external_agent.ask(prompt, system=_prompt_config.system_identity() if voice else "",
                                          use_case=use_case)
            return {"response": text, "model": cfg["model"], "model_label": model_label("claude", cfg["model"]), "provider": cfg["agent"], "use_case": use_case,
                    "chain": f"agent:{cfg['agent']}"}
        except external_agent.AgentError as exc:
            if not external_agent.falls_back(use_case):
                raise HTTPException(status_code=503, detail=f"external agent: {exc}")
            logger.warning("[🔄] event=llm_generate_external_failed use_case=%s fallback=internal error=%s",
                           use_case, str(exc)[:200])
    agent = llm_chains.agent_for(use_case, voice=voice)
    from hestia_common import origin as _origin
    level = llm_bus.module_priority(_origin.parse(dict(request.headers)))
    try:
        # The caller's deadline (Hub header): still in line when it has given up → never run (llm_bus Expired).
        with background_jobs.module_call(asked), llm_bus.priority(level), llm_bus.deadline(llm_bus.deadline_from_headers(dict(request.headers))):
            text = agent.ask(prompt)
    except llm_bus.Expired as exc:
        raise HTTPException(status_code=504, detail=str(exc))
    except llm_chains.ChainExhausted as exc:
        raise HTTPException(status_code=503, detail=exc.said or str(exc))
    except Exception as exc:
        logger.exception("event=unhandled_error_llm_generate_endpoint use_case=%s", use_case)
        raise HTTPException(status_code=500, detail=why(exc))
    step = llm_chains.last_answered() or {}
    return {"response": text, "model": step.get("model", ""), "model_label": model_label(step.get("provider", ""), step.get("model", "")), "provider": step.get("provider", ""),
            "use_case": use_case, "chain": step.get("chain", "")}


@app.delete("/api/chat/{session_id}")
def clear_chat_endpoint(session_id: str):
    try:
        engine.delete_chat_history(session_id)
        return {"status": "cleared", "session_id": session_id}
    except Exception as e:
        logger.exception(
            "event=unhandled_error_clearing_chat_history Unhandled error clearing chat history | session_id=%s", session_id)
        raise HTTPException(status_code=500, detail=str(e))


class DictationRequest(BaseModel):
    text: str
    session_id: str = ""


@app.post("/api/chat/dictation")
def tidy_dictation(req: DictationRequest):
    """A dictated message put in order with the conversation beside it: ``{text, changed, said}``. Never fails: his own
    words come back when no model could do it."""
    from core.services import dictation
    from hestia_common.i18n import identity_now
    history = engine._hub.get_history(req.session_id, limit=6, timeout=4) if req.session_id else []
    who = identity_now()
    names = ", ".join(str(n) for n in (who.get("assistant"), who.get("owner")) if n) if isinstance(who, dict) else ""
    return dictation.tidy(req.text, history, names)


@app.get("/api/chat/models")
def get_chat_models(session_id: str = "", client: str = ""):
    """The button «model and level» of the chat: who answers now, what was picked for this conversation, the models
    already in the lists and the levels of reasoning each one really has."""
    return thinking_levels.view(client, session_id)


@app.get("/api/chat/context")
def get_context_stats(session_id: str, client: str = ""):
    """Return context-window usage stats for *session_id*.

    Token counts via Ollama /api/tokenize (cached) with heuristic fallback.
    Context window = the answering model's, read from its provider (local program or cloud service);
    ``runtime`` = measured per-agent stats of the last calls (prompt size, cache reuse, speed).
    """
    try:
        with thinking_levels.picked(thinking_levels.read_pick(client, session_id)):
            stats = engine.estimate_context_stats(session_id)
        return {"session_id": session_id, **stats}
    except Exception as e:
        logger.exception(
            "event=unhandled_error_context_stats Unhandled error in context stats | session_id=%s", session_id)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/compact")
def compact_chat_context(session_id: str = "", body: dict | None = Body(None)):
    """Force-compact conversation history for *session_id* (in the query, or in the body when it comes from a tool).

    A summary takes the place of the older messages in what the model reads; recent messages and protected content
    ([PREFERENCE], [SUBSCRIPTION]…) stay as they are, and the reopened chat still shows every message.
    """
    session_id = session_id or str((body or {}).get("session_id") or "")
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is missing")
    try:
        result = engine.compact_context(session_id)
        return {"session_id": session_id, **result}
    except Exception as e:
        logger.exception(
            "event=unhandled_error_context_compact Unhandled error in context compaction | session_id=%s", session_id)
        raise _model_failure(e)


@app.get("/api/sessions")
def get_session_info():
    """Return global Oracle state — active models, uptime, Hub connection."""
    try:
        info = engine.get_session_info()
        return info
    except Exception as e:
        logger.exception(
            "event=unhandled_error_session_info Unhandled error in session info")
        raise HTTPException(status_code=500, detail=str(e))


class EmbedRequest(BaseModel):
    text: str
    side: Literal["query", "document"] = "document"   # what the text is: something asked or something kept
    all: bool = False   # True = for a search: the text embedded by every model of the chain usable now


@app.post("/api/embed")
def embed_endpoint(req: EmbedRequest):
    """Return embedding vector for *text* via Oracle's embedding model.

    The ONLY embedding endpoint in Hestia. All services route through here.
    Every vector keeps the model that made it (``model`` = ``provider/model``): store it with the vector, and search
    with ``all: true`` → ``query_vectors`` (one per model) + ``untagged_model`` for Archive (dossier
    2026-11-18-real-test-problems E2).
    """
    try:
        if req.all:
            query = engine._query_vectors(req.text)
            first = (query.get("query_vectors") or [{}])[0]
            return {"embedding": first.get("vector") or [], "dimensions": len(first.get("vector") or []),
                    "model": first.get("model") or "", **query}
        vector = engine._embed(req.text, req.side)
        return {"embedding": list(vector), "dimensions": len(vector), "model": getattr(vector, "model", "")}
    except Exception as e:
        logger.exception("event=unhandled_error_embed")
        raise _model_failure(e)
