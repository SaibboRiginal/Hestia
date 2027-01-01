import os
import logging

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request

from .core.service_contract import HestiaServiceBase, ServiceDescriptor
from . import graphics, recipes as site_recipes
from .fetcher import fetch_html, run_in_edge
from .opened import router as opened_router
from .search import read_page, search
from .schemas import FetchHtmlRequest, FetchHtmlResponse, ReadPageRequest

from hestia_common import input_errors
from hestia_common.logging_utils import create_log_control_router, setup_service_logging
from hestia_common.mcp_helpers import MCPTool, create_mcp_router
from hestia_common.settings_client import SettingsClient


class FetchService(HestiaServiceBase):
    def build_capabilities(self) -> dict:
        return {
            "when_to_use": "the web: search the internet, read a page, recipes from a link",
            "manual": "web_search for searches (it also reads the first pages), fetch_url to read one page; answer from "
                      "what the pages say, with their links, never invent it. A search that is «unavailable» or "
                      "«empty» is told to the owner as it is.",
            "title": "Web",
            "health_check": "/health",
            "mcp_endpoint": f"{SERVICE_BASE_URL.rstrip('/')}/mcp",
            "module_tool_domains": ["web"],
            "fetch_html_endpoint": "/api/fetch/html",
        }


load_dotenv()
# On this computer the names of the Docker network do not exist: every client of hestia_common finds the Hub here.
os.environ.setdefault("HUB_API_URL", "http://localhost:19001/api")

SERVICE_NAME = os.getenv("SERVICE_NAME", "atlas")
SERVICE_BASE_URL = os.getenv(
    "SERVICE_BASE_URL", "http://host.docker.internal:19030")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
SERVICE_TYPE = os.getenv("SERVICE_TYPE", "integration")
SERVICE_TAGS = [
    tag.strip().lower()
    for tag in os.getenv("SERVICE_TAGS", "integration").split(",")
    if tag.strip()
]
SERVICE_TOPOLOGY_TAGS = [
    tag.strip().lower()
    for tag in os.getenv(
        "SERVICE_TOPOLOGY_TAGS",
        "layer:gateway,domain:browser,status:stable",
    ).split(",")
    if tag.strip()
]

service = FetchService(
    ServiceDescriptor(
        name=SERVICE_NAME,
        base_url=SERVICE_BASE_URL,
        service_type=SERVICE_TYPE,
        service_version=SERVICE_VERSION,
        tags=SERVICE_TAGS,
        topology_tags=SERVICE_TOPOLOGY_TAGS,
    )
)

logger, log_buffer = setup_service_logging("hestia_atlas")
READ_CHARS = 12000

app = FastAPI(title="Hestia Atlas", version=SERVICE_VERSION)
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
settings = SettingsClient("atlas").follow_personal()   # the owner's language, time zone…
app.include_router(settings.router())


@app.on_event("startup")
def register_on_hub_startup():
    settings.start()
    _register_once()
    # Keepalive: Hub keeps its registry in memory, a Hub restart would drop Atlas.
    import threading
    import time as _time

    def _keepalive():
        while True:
            _time.sleep(max(5.0, float(os.getenv("HUB_KEEPALIVE_SECONDS", "60"))))
            _register_once(quiet=True)

    threading.Thread(target=_keepalive, daemon=True, name="hub-keepalive").start()


def _register_once(quiet: bool = False) -> None:
    try:
        service.register_to_hub(timeout_seconds=4)
        if not quiet:
            logger.info("event=registered_hub_name_base_url Registered on Hub | name=%s base_url=%s",
                        SERVICE_NAME, SERVICE_BASE_URL)
    except Exception as error:
        logger.warning(
            "event=hub_registration_failed_non_fatal Hub registration failed (non-fatal): %s", error)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "service_type": service.descriptor.service_type,
        "tags": service.descriptor.tags,
    }


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    rows = log_buffer.query(limit=limit, level=level, contains=contains)
    return {
        "service": "hestia_atlas",
        "count": len(rows),
        "logs": rows,
    }

app.include_router(create_log_control_router("hestia_atlas"))
app.include_router(opened_router)

@app.post("/api/fetch/html", response_model=FetchHtmlResponse)
def fetch_html_endpoint(request: Request, req: FetchHtmlRequest):
    client = request.client.host if request.client else "unknown"
    forwarded_for = request.headers.get("x-forwarded-for", "")
    caller = forwarded_for or client
    
    logger.debug("event=fetch_request_received caller=%s url=%s strategy=%s timeout=%s wait_ms=%s",
                caller, req.url, req.strategy, req.timeout_seconds, req.wait_ms)
    
    try:
        result = fetch_html(
            url=req.url,
            timeout_seconds=req.timeout_seconds,
            wait_ms=req.wait_ms,
            strategy=req.strategy,
            cdp_endpoint=req.cdp_endpoint,
            pictures=req.pictures,
        )
        
        is_blocked = result.get("blocked", False)
        content_length = result.get("content_length", 0)
        http_status = result.get("http_status", 0)
        final_url = result.get("final_url", req.url)
        
        if is_blocked:
            logger.warning("event=fetch_blocked caller=%s url=%s final_url=%s content_length=%s",
                           caller, req.url, final_url, content_length)
        else:
            logger.debug("event=fetch_success caller=%s url=%s final_url=%s status=%s content_length=%s blocked=%s",
                        caller, req.url, final_url, http_status, content_length, is_blocked)
        
        return FetchHtmlResponse(status="ok", **result)
    except Exception as error:
        logger.warning("event=fetch_failed caller=%s url=%s error=%s",
                       caller, req.url, str(error))
        raise HTTPException(
            status_code=502,
            detail=FetchHtmlResponse(
                status="error",
                url=req.url,
                error=str(error),
            ).model_dump(),
        )


@app.get("/api/web/search")
def web_search_endpoint(q: str = Query(..., description="Search query"),
                        read: int = Query(3, ge=0, le=5, description="How many of the first pages to read")):
    """Search the web in the owner's Edge (engines of ``search.py``) and read the first pages."""
    out = search(q, run_in_edge, read=read)
    if out["status"] == "unavailable":      # an error, not «nothing found»: a routine must not take it for no news
        raise HTTPException(status_code=503, detail=out)
    return out


@app.post("/api/web/read")
def read_page_endpoint(req: ReadPageRequest):
    """The words of one page (title, address, text): what the assistant reads. The HTML is ``/api/fetch/html``."""
    url = req.url if req.url.lower().startswith(("http://", "https://")) else f"https://{req.url}"
    try:
        out = run_in_edge(lambda page: read_page(page, url, READ_CHARS, req.timeout_seconds * 1000), req.timeout_seconds)
    except Exception as exc:  # noqa: BLE001: Edge missing, or closed while reading
        logger.warning("event=read_page_failed url=%s error=%s", url, str(exc).splitlines()[:1])
        out = None
    if out is None:
        raise HTTPException(status_code=503, detail={"url": url, "error": "the browser did not start"})
    if "error" in out:
        raise HTTPException(status_code=502, detail=out)
    return out


# ── Site recipes (Cindy 12): declarative scripts in Hestia-Atlas/recipes, no model per step ──

@app.get("/api/graphics")
def graphics_endpoint(port: int = Query(0, ge=0, le=65535, description="Where the program for local models answers")):
    """Who uses this computer's graphics card now: its memory and the programs that hold it (Oracle, before a local model)."""
    return graphics.state(port)


@app.get("/api/recipes")
def list_recipes():
    """Recipes available in the repo (name, title, params, fields)."""
    return {"items": [site_recipes.describe(r) for r in site_recipes.load_all().values()]}


@app.post("/api/recipes/run")
def run_or_list_recipes(body: dict | None = None):
    """Tool ``atlas_recipe``: ``{name, params}``; without a name the recipes there are."""
    name = str((body or {}).get("name") or "").strip()
    return run_recipe(name, body or {}) if name else list_recipes()


@app.post("/api/recipes/{name}/run")
def run_recipe(name: str, body: dict | None = None):
    """Run a recipe in the host Edge: ``{"params": {...}, "timeout_seconds": 30}`` → fields, or status broken."""
    body = body or {}
    status, result = site_recipes.run(name, body.get("params") or {}, run_in_edge,
                                      timeout_seconds=max(5, min(int(body.get("timeout_seconds") or 30), 120)))
    if status >= 400:
        raise HTTPException(status_code=status, detail=result)
    return result


# ── MCP tools (Plan 9) ────────────────────────────────────────────────────

_atlas_mcp_tools = [
    MCPTool(
        name="fetch_url",
        description=("Open one web page in the owner's browser and read its text (title, address, text). For a page the "
                     "owner gave, or a search result that needs more than its extract."),
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL to read"},
                "timeout_seconds": {"type": "integer", "description": "How long to wait for the page (default 15)"},
            },
            "required": ["url"],
        },
        handler=lambda **kw: _tool(lambda: read_page_endpoint(ReadPageRequest(**kw))),
        title="Read a web page", method="POST", path="/api/web/read", read_only=True,
        clients=["*"], response_mode="raw_json",
        telegram_visible=False, telegram_group="memory",
                telegram={"section": "Web", "label": "Read a page"}),
    MCPTool(
        name="web_search",
        description=("Search the web from the owner's own computer and read the first pages. Returns results (title, url, "
                     "snippet) and pages (title, url, text). Answer from the pages and give the links you used. A small "
                     "fact: read 1-2. A real research («look into...», comparing, choosing): several searches with "
                     "different words, read 5, say where sources disagree, and offer to keep it as a document. status "
                     "empty = nothing found, unavailable = the search did not work: say it, never fill in from memory."),
        parameters={
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Search query, few precise words in the language of the best sources"},
                "read": {"type": "integer", "description": "How many of the first pages to read, 0-5 (default 3)"},
            },
            "required": ["q"],
        },
        handler=lambda **kw: _tool(lambda: web_search_endpoint(str(kw.get("q", "")), int(kw.get("read", 3)))),
        title="Search the web", method="GET", path="/api/web/search",
        clients=["*"], response_mode="raw_json",
        telegram_visible=False, telegram_group="memory",
                telegram={"section": "Web", "primary": 4}),
    MCPTool(
        name="atlas_recipe",
        description=(("Use a recipe for a site (steps already written, no page exploration): recipe + parameters → "
                      "extracted fields. Without a name it lists the available recipes.")),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Recipe name (e.g. duckduckgo, page)"},
                "params": {"type": "object", "description": "Recipe parameters (e.g. {\"q\": \"...\"})"},
            },
        },
        handler=lambda **kw: _recipe_mcp_handler(str(kw.get("name") or ""), kw.get("params") or {}),
        title="Website recipes", method="POST", path="/api/recipes/run",      # the name in the body: without one it lists them
        clients=["*"], response_mode="raw_json",
        telegram_visible=False, telegram_group="memory",
                telegram={"section": "Web", "label": "Website recipes"}),
]


def _recipe_mcp_handler(name: str, params: dict) -> tuple[bool, dict]:
    if not name:
        return (True, {"items": [site_recipes.describe(r) for r in site_recipes.load_all().values()]})
    status, result = site_recipes.run(name, params if isinstance(params, dict) else {}, run_in_edge)
    return (status < 400, result)


def _tool(call):
    """Same answer on the module's own MCP door as on the REST path Hestia-MCP calls."""
    try:
        return (True, call())
    except HTTPException as exc:
        return (False, exc.detail)


try:
    app.include_router(create_mcp_router(_atlas_mcp_tools, service_name="atlas"))
    logger.info("event=mcp_router_mounted service=atlas tools=%d", len(_atlas_mcp_tools))
except Exception as exc:
    logger.warning("event=mcp_router_mount_failed service=atlas error=%s", exc)

