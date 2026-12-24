import os

import requests
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request

from .core.service_contract import HestiaServiceBase, ServiceDescriptor
from . import recipes as site_recipes
from .fetcher import fetch_html, run_in_edge
from .schemas import FetchHtmlRequest, FetchHtmlResponse

from hestia_common import input_errors
from hestia_common.logging_utils import create_log_control_router, setup_service_logging
from hestia_common.mcp_helpers import MCPTool, create_mcp_router
from hestia_common.settings_client import SettingsClient


class FetchService(HestiaServiceBase):
    def build_capabilities(self) -> dict:
        return {
            "when_to_use": "the web: search the internet, read a page, recipes from a link",
            "manual": "web_search for searches, fetch_url to read a page the owner gave; quote what the page says, "
                      "never invent it.",
            "title": "Web",
            "health_check": "/health",
            "mcp_endpoint": f"{SERVICE_BASE_URL.rstrip('/')}/mcp",
            "module_tool_domains": ["web"],
            "fetch_html_endpoint": "/api/fetch/html",
            "commands": [
                {
                    "command": "fetch_page",
                    "title": "Read a web page",
                    "telegram_group": "memory",
                    "telegram": {"section": "Web", "label": "Read a page"},
                    "description": "Fetches HTML by attaching to host Edge via CDP only",
                    "method": "POST",
                    "path": "/api/fetch/html",
                    "clients": ["*"],
                    "response_mode": "raw_json",
                    "telegram_visible": False,
                },
                {
                    "command": "web_search",
                    "title": "Search the web",
                    "telegram_group": "memory",
                    "telegram": {"section": "Web"},
                    "description": "Search via DuckDuckGo Instant Answer API",
                    "method": "GET",
                    "path": "/api/web/search",
                    "clients": ["*"],
                    "response_mode": "raw_json",
                    "telegram_visible": False,
                    "arguments_schema": {
                        "q": {"type": "string", "description": "Search query", "required": True},
                    },
                },
            ],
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
def web_search_endpoint(request: Request, q: str = Query(..., description="Search query")):
    """Search via DuckDuckGo Instant Answer API (Plan 9). Free, no key required."""
    client = request.client.host if request.client else "unknown"
    forwarded_for = request.headers.get("x-forwarded-for", "")
    caller = forwarded_for or client
    
    logger.debug("event=web_search_request caller=%s query=%s", caller, q)
    
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": q, "format": "json", "no_html": "1", "skip_disambig": "1"},
            timeout=8,
        )
        resp.raise_for_status()
        data = resp.json() or {}
        results: list[dict] = []

        # Abstract (instant answer)
        abstract = str(data.get("Abstract", "") or "").strip()
        if abstract:
            results.append({"type": "abstract", "text": abstract, "url": data.get("AbstractURL", "")})

        # Related topics
        for topic in data.get("RelatedTopics", []) or []:
            if isinstance(topic, dict) and topic.get("Text"):
                results.append({
                    "type": "related",
                    "text": str(topic.get("Text", "")).strip(),
                    "url": topic.get("FirstURL", ""),
                })

        result_count = len(results)
        logger.debug("event=web_search_success caller=%s query=%s results=%s",
                    caller, q, result_count)
        return {"query": q, "results": results[:10]}
    except Exception as exc:
        logger.warning("event=web_search_failed caller=%s query=%s error=%s",
                       caller, q, str(exc))
        raise HTTPException(status_code=502, detail={"error": str(exc)})


# ── Site recipes (Cindy 12): declarative scripts in Hestia-Atlas/recipes, no model per step ──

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
        description="Fetch web page content from a URL via host browser (Edge CDP).",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL to fetch"},
                "timeout_seconds": {"type": "integer", "description": "Fetch timeout (default 15)"},
            },
            "required": ["url"],
        },
        handler=lambda **kw: _fetch_mcp_handler(
            url=str(kw.get("url", "")),
            timeout=int(kw.get("timeout_seconds", 15)),
        ),
        title="Read a web page", method="POST", path="/api/fetch/html",
        clients=["*"], response_mode="raw_json",
        telegram_visible=False, telegram_group="memory",
                telegram={"section": "Web", "label": "Read a page"}),
    MCPTool(
        name="web_search",
        description="Search the web via DuckDuckGo Instant Answer API (free, no key).",
        parameters={
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Search query"},
            },
            "required": ["q"],
        },
        handler=lambda **kw: _web_search_mcp_handler(q=str(kw.get("q", ""))),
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


def _fetch_mcp_handler(url: str, timeout: int = 15) -> tuple[bool, dict]:
    try:
        # Same defaults as the endpoint; the page is opened in the owner's browser.
        req = FetchHtmlRequest(url=url, timeout_seconds=max(3, min(120, int(timeout or 30))))
        result = fetch_html(url=req.url, timeout_seconds=req.timeout_seconds, wait_ms=req.wait_ms,
                            strategy=req.strategy, cdp_endpoint=req.cdp_endpoint)
        return (True, result)
    except Exception as exc:
        return (False, {"error": str(exc)})


def _web_search_mcp_handler(q: str) -> tuple[bool, dict]:
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": q, "format": "json", "no_html": "1", "skip_disambig": "1"},
            timeout=8,
        )
        resp.raise_for_status()
        data = resp.json() or {}
        results: list[dict] = []
        abstract = str(data.get("Abstract", "") or "").strip()
        if abstract:
            results.append({"type": "abstract", "text": abstract, "url": data.get("AbstractURL", "")})
        for topic in data.get("RelatedTopics", []) or []:
            if isinstance(topic, dict) and topic.get("Text"):
                results.append({"type": "related", "text": str(topic["Text"]).strip(), "url": topic.get("FirstURL", "")})
        return (True, {"query": q, "results": results[:10]})
    except Exception as exc:
        return (False, {"error": str(exc)})


try:
    app.include_router(create_mcp_router(_atlas_mcp_tools, service_name="atlas"))
    logger.info("event=mcp_router_mounted service=atlas tools=%d", len(_atlas_mcp_tools))
except Exception as exc:
    logger.warning("event=mcp_router_mount_failed service=atlas error=%s", exc)


if __name__ == "__main__":
    host = os.getenv("FETCH_HOST", "0.0.0.0")
    port = int(os.getenv("FETCH_PORT", "19030"))
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level=os.getenv("LOG_LEVEL", "INFO").lower(),
    )
