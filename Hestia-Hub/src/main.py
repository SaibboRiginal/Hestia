"""Hestia Hub — FastAPI application entry-point.

Single responsibility: wire the HTTP layer (routes, lifespan) to the service
modules.  All business logic lives in the ``modules/`` package.
"""
import json
import logging
import os
from pathlib import Path
import sys
import time
from typing import Any

import requests
from fastapi import FastAPI, HTTPException, Request
from pydantic import ValidationError

try:
    from hestia_common.logging_utils import (
        create_log_control_router,
        log_event,
        redact_sensitive_text,
        setup_service_logging,
    )
except ModuleNotFoundError:
    _workspace_root = Path(__file__).resolve().parents[2]
    _shared_pkg = _workspace_root / "Hestia-Shared"
    if str(_shared_pkg) not in sys.path:
        sys.path.insert(0, str(_shared_pkg))
    from hestia_common.logging_utils import (
        create_log_control_router,
        log_event,
        redact_sensitive_text,
        setup_service_logging,
    )

from .modules.discovery import (
    _mcp_commands_cache_invalidate,
    discover_catalog,
    discover_commands,
    discover_module_tools,
    silent_services,
    ui_manifest_cache_invalidate,
)
from .modules.events import RegistryEvents
from .modules import inside
from .modules.nodes import NODE_HEADER, NodeError, Nodes
from .modules.registry import NODE_FRESH_SECONDS, ServiceRegistry
from .modules import relay
from .modules.door import LanDoor
from .modules.router import may_fail_over, proxy_request, target_url
from .modules.snapshot import RegistrySnapshot
from .modules.schemas import (
    ALLOWED_TOPOLOGY_DIMENSIONS,
    ALLOWED_TAGS,
    DeregisterServiceRequest,
    RegisterServiceRequest,
    RouteRequest,
)

from hestia_common import input_errors
from hestia_common.errors import why  # noqa: E402 - after the path of the shared package
from hestia_common.i18n import t as tr  # noqa: E402
from hestia_common.web_origin import accept_home_pages  # noqa: E402

logger, log_buffer = setup_service_logging("hestia_hub")

# ── Singletons ────────────────────────────────────────────────────────────────

app = FastAPI(title="Hestia Hub", version="1.0.0")
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
from hestia_common.startup_utils import widen_threadpool  # noqa: E402
widen_threadpool(app)   # a call waiting for a model or a routed reply never starves the pages
accept_home_pages(app)
registry = ServiceRegistry()
events = RegistryEvents(
    notify_timeout=float(os.getenv("HUB_NOTIFY_TIMEOUT", "2")),
)
_health_timeout = float(os.getenv("HUB_HEALTHCHECK_TIMEOUT", "3"))
snapshot = RegistrySnapshot()
nodes = Nodes()

# Satellite (docs/work/2026-10-30-one-click-setup §4.0): HUB_UPSTREAM_URL set → this Hub only relays to the central.
_relay = relay.config()
if _relay:
    app.add_middleware(relay.RelayMiddleware, cfg=_relay)
    log_event(logger, logging.INFO, "hub_relay_mode", service="hub", upstream=_relay["upstream"],
              address=_relay["address"], token_set=bool(_relay["token"]))
app.add_middleware(LanDoor, check=nodes.check, header=NODE_HEADER, key=relay.host_key(_relay["token"]) if _relay else "")


def _restore_registry() -> None:
    """Hub restart: reload the last routing table so routes work before services re-register."""
    loaded = snapshot.load()
    if not loaded["services"] and not loaded["revision"]:
        return
    restored = registry.restore(loaded["services"])
    events.restore(loaded["revision"])
    events.bump(registry.all_services(), reason="restore")
    saved_at = loaded.get("saved_at")
    log_event(logger, logging.INFO, "hub_registry_restored", service="hub",
              services=len({s["name"] for s in registry.all_services()}), instances=restored,
              dropped=loaded["dropped"], revision=events.revision,
              age_seconds=round(time.time() - float(saved_at), 1) if saved_at else None)


def _save_registry(*, force: bool) -> None:
    snapshot.save(registry.all_services(), events.revision, force=force)


_restore_registry()


@app.on_event("shutdown")
def _save_registry_on_shutdown() -> None:
    _save_registry(force=True)

# ── Health ────────────────────────────────────────────────────────────────────


@app.get("/health")
def health():
    return {"status": "ok", "service": "hestia_hub"}


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    rows = log_buffer.query(limit=limit, level=level, contains=contains)
    return {
        "service": "hestia_hub",
        "count": len(rows),
        "logs": rows,
    }

app.include_router(create_log_control_router("hestia_hub"))
app.include_router(inside.ui.router())   # GET /api/ui/manifest · GET /ui/webui/<file> (Hub's own WebUI plugin)

# ── Registry ──────────────────────────────────────────────────────────────────


@app.post("/api/registry/register")
def register_service(req: RegisterServiceRequest, request: Request):
    service = req.model_dump()
    token = request.headers.get(NODE_HEADER, "")
    if token:                                      # a satellite's module, relayed by its Hub
        try:
            node = nodes.admit(token, req.base_url)
        except NodeError as exc:
            log_event(logger, logging.WARNING, "hub_node_register_refused", service="hub", name=req.name,
                      reason=str(exc))
            raise HTTPException(status_code=exc.status, detail=str(exc))
        service["node"] = node["id"]
    register_status = registry.register(service)
    if register_status != "refreshed":
        events.bump(registry.all_services(), reason="register")
        _mcp_commands_cache_invalidate(req.name)
        ui_manifest_cache_invalidate(req.name)
    _save_registry(force=register_status != "refreshed")
    log_event(
        logger,
        logging.DEBUG if register_status == "refreshed" else logging.INFO,
        "service_registered",
        service="hub",
        register_status=register_status,
        name=req.name,
        base_url=relay.without_key(redact_sensitive_text(req.base_url)),
    )
    return {"status": "ok"}


@app.post("/api/registry/deregister")
def deregister_service(req: DeregisterServiceRequest):
    registry.deregister(req.name, req.base_url)
    events.bump(registry.all_services(), reason="deregister")
    _save_registry(force=True)
    _mcp_commands_cache_invalidate(req.name)
    log_event(
        logger,
        logging.INFO,
        "service_deregistered",
        service="hub",
        name=req.name,
        base_url=relay.without_key(redact_sensitive_text(req.base_url)),
    )
    return {"status": "ok"}


# ── Machines: central and satellites (docs/work/2026-10-30-one-click-setup §4.0) ─────────────
def _node_error(exc: NodeError):
    raise HTTPException(status_code=exc.status, detail=str(exc))


@app.post("/api/nodes/pair")
def nodes_pair():
    """A pairing code for a new satellite (6 digits, 10 minutes, 5 tries)."""
    return {"status": "ok", **nodes.new_code()}


@app.post("/api/nodes/join")
def nodes_join(body: dict):
    """Called by the satellite's installer: ``{code, name, address}`` → ``{node_id, token}`` (shown once)."""
    try:
        return {"status": "ok", **nodes.join(body.get("code", ""), body.get("name", ""), body.get("address", ""),
                                             str(body.get("role") or "satellite"))}
    except NodeError as exc:
        _node_error(exc)


@app.get("/api/nodes")
def nodes_list():
    """Every satellite with its modules and whether they answer (fresh heartbeat)."""
    now = time.time()
    services = registry.all_services()
    out = []
    for node in nodes.list():
        mods = [{"name": s["name"], "online": now - float(s.get("updated_at") or 0) < NODE_FRESH_SECONDS}
                for s in services if s.get("node") == node["id"]]
        out.append({**node, "modules": mods, "online": any(m["online"] for m in mods)})
    return {"status": "ok", "nodes": out}


@app.delete("/api/nodes/{node_id}")
def nodes_revoke(node_id: str):
    """«Unlink»: the token stops working and the satellite's modules leave the routing table."""
    try:
        node = nodes.revoke(node_id)
    except NodeError as exc:
        _node_error(exc)
    for svc in [s for s in registry.all_services() if s.get("node") == node_id]:
        registry.deregister(svc["name"], svc.get("base_url"))
    events.bump(registry.all_services(), reason="node_revoked")
    _save_registry(force=True)
    return {"status": "ok", "revoked": node["name"]}


@app.get("/api/registry/revision")
def get_registry_revision():
    return {
        "revision": events.revision,
        "updated_at": events.updated_at,
        "services_count": len(registry.all_services()),
    }


@app.get("/api/registry/wait")
def wait_registry_revision(after_revision: int = 0, timeout_seconds: float = 120.0):
    revision, updated_at, changed = events.wait_for_change(
        after_revision=after_revision,
        timeout_seconds=min(300.0, max(1.0, timeout_seconds)),
    )
    return {
        "revision": revision,
        "updated_at": updated_at,
        "changed": changed,
        "services_count": len(registry.all_services()),
    }


@app.get("/api/registry/services")
def list_services():
    return {"services": registry.all_services()}

# ── Discovery ─────────────────────────────────────────────────────────────────


@app.get("/api/discovery/module-tools")
def module_tools_discovery():
    return {"mapping": discover_module_tools(registry)}


@app.get("/api/discovery/commands")
def discovery_commands(client: str = ""):
    """Aggregate all executable commands from registered services.

    Commands are sourced from two places:

    1. **Inline commands** declared in each service's ``capabilities.commands``
       registration block.
    2. **MCP tools** fetched live from services that expose an ``mcp_endpoint``
       in their capabilities.  Results are cached for a short TTL.

    The optional ``client`` query parameter filters commands by client
    compatibility (e.g. ``?client=telegram``).
    """
    before = set(silent_services(registry))
    commands = discover_commands(registry, client_key=client)
    silent = silent_services(registry)
    if before - set(silent):        # tools that were missing arrived: a client that keeps a list must know
        events.bump(registry.all_services(), reason="tools")
    return {"commands": commands, "silent": silent}


@app.get("/api/discovery/catalog")
def discovery_catalog(client: str = "", type: str = "", module: str = ""):
    """One catalog of what modules contribute, organized by client × type.

    Types: ``tool`` (MCP, client ``*``), ``command``, ``page``, ``widget``, ``quick_action`` (+ ``bundle``
    for clients that load module UI). Filters: ``client=webui``, ``type=page,widget``, ``module=scout``.
    Contract: ``docs/work/2026-10-17-client-plugins/SPEC.md`` §4.2.
    """
    types = [t.strip().lower() for t in type.split(",") if t.strip()] or None
    catalog = discover_catalog(registry, client=client, types=types, module=module,
                               local_manifests=inside.local_manifests())
    return {"revision": events.revision, **catalog}


# ── WebUI plugin reads (Map page, Online services widget) ─────────────────────


def _service_map(probe: bool = False) -> dict:
    return inside.service_map(registry.all_services(), revision=events.revision, updated_at=events.updated_at,
                              probe=probe, health_timeout=_health_timeout)


@app.get("/api/ui/map")
def ui_map(probe: bool = False):
    """Every service (+ Hub): online by heartbeat, node, version, last heartbeat, topology, registry revision.
    ``probe=true`` also calls each health endpoint (like ``/api/status``)."""
    return _service_map(probe)


# ── Standards ─────────────────────────────────────────────────────────────────


@app.get("/api/standards/registration")
def registration_standard():
    return {
        "service_type_allowed": ["core", "module", "integration"],
        "tags_allowed": sorted(ALLOWED_TAGS),
        "topology_tags_allowed": {
            key: sorted(values)
            for key, values in ALLOWED_TOPOLOGY_DIMENSIONS.items()
        },
        "service_version_format": "major.minor.patch",
        "rules": [
            "service name: lowercase [a-z0-9_-]{2,40}",
            "base_url: must start with http:// or https://",
            "health_endpoint: must start with /",
            "capabilities keys: snake_case [a-z0-9_]",
            "tags must include service_type",
            "topology_tags entries must be '<dimension>:<value>'",
            "topology_tags dimensions are unique (one tag per dimension)",
            "optional capabilities.commands entries can expose direct user commands",
        ],
        "example": {
            "name": "example_service",
            "base_url": "http://example_service:8080",
            "health_endpoint": "/health",
            "service_type": "integration",
            "service_version": "1.0.0",
            "tags": ["integration", "messaging"],
            "topology_tags": [
                "layer:client",
                "domain:ui",
                "status:stable",
            ],
            "capabilities": {
                "health_check": "/health",
                "commands": [
                    {
                        "command": "status",
                        "description": "Service quick status",
                        "method": "GET",
                        "path": "/health",
                        "clients": ["telegram", "ui"],
                        "response_mode": "text",
                    }
                ],
            },
        },
    }

# ── Routing ───────────────────────────────────────────────────────────────────


_ENVELOPE_KEYS = set(RouteRequest.model_fields)


async def _parse_route_request(request: Request) -> RouteRequest:
    """Accept both call styles.

    1. Envelope (canonical): POST ``{method, headers, query, body, timeout_seconds}``.
    2. Direct passthrough: any method, real query string, raw JSON body —
       e.g. ``GET /api/route/argus/api/argus/status``.  Previously a missing
       body caused 422, and a raw POST body was misread as an empty envelope
       (silently turned into a GET without body).
    """
    raw = await request.body()
    data: Any = None
    if raw:
        try:
            data = json.loads(raw)
        except ValueError:
            raise HTTPException(status_code=400, detail="Body must be JSON")
    if isinstance(data, dict) and "method" in data and set(data) <= _ENVELOPE_KEYS:
        try:
            return RouteRequest(**data)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=why(exc))
    try:
        timeout = float(request.headers.get("x-hub-timeout-seconds") or RouteRequest.model_fields["timeout_seconds"].default)
    except ValueError:
        raise HTTPException(status_code=422, detail="x-hub-timeout-seconds must be a number")
    return RouteRequest(
        method=request.method,
        headers={},
        query=dict(request.query_params),
        body=data,
        timeout_seconds=timeout,
    )


@app.api_route("/api/route/{service_name}/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def route_request(service_name: str, path: str, request: Request):
    req = await _parse_route_request(request)
    # proxy_request is blocking (requests): run the fan-out in a worker thread.
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(_route_sync, service_name, path, req)


def _route_sync(service_name: str, path: str, req: RouteRequest):
    # ── Resolve targets: unicast | multicast (a,b) | broadcast (*) ─────────
    if service_name == "*":
        # Deduplicate by name (multiple instances → keep first)
        seen: set[str] = set()
        target_names: list[str] = []
        for svc in registry.all_services():
            name = svc.get("name", "")
            if name and name not in seen:
                seen.add(name)
                target_names.append(name)
        if not target_names:
            raise HTTPException(status_code=404, detail="No services registered")
    elif "," in service_name:
        target_names = [n.strip() for n in service_name.split(",") if n.strip()]
        if not target_names:
            raise HTTPException(status_code=400, detail="Empty service list")
    else:
        target_names = [service_name]

    # ── Hub itself (its WebUI plugin: bundle + /api/ui reads) — Hub never registers with itself ──
    if target_names == ["hub"] and not registry.get("hub"):
        status_code, payload = inside.local_route(path, req.method, req.query, _service_map)
        log_event(logger, logging.DEBUG, "hub_local_route", service="hub", path=path, status_code=status_code)
        return {"status_code": status_code, "service": "hub", "target": "local", "payload": payload}

    # ── Stream mode — forward NDJSON/SSE directly (no envelope) ───────────
    if req.stream and len(target_names) == 1:
        from fastapi.responses import StreamingResponse
        candidates = registry.get(target_names[0])
        if not candidates:
            raise HTTPException(status_code=404, detail=f"Service not registered: {target_names[0]}")
        import requests as req_lib
        upstream = None
        last_error = ""
        # Failover across instances (freshest first), like the unicast path.
        for svc in candidates:
            url = target_url(svc["base_url"], path)
            try:
                resp = req_lib.request(
                    method=req.method.upper(),
                    url=url,
                    params=req.query,
                    json=req.body,
                    headers=req.headers,
                    timeout=max(1.0, req.timeout_seconds),
                    stream=True,
                )
            except req_lib.RequestException as exc:
                last_error = f"{url}: {exc}"
                logger.warning("[🔄] event=hub_stream_upstream_unreachable target=%s error=%s", url, exc)
                if not may_fail_over(req.method, exc):
                    break          # the instance may have started the work: never run a write twice
                continue
            if resp.status_code >= 400:
                detail = resp.text[:500]
                resp.close()
                # Target answered: propagate its status (no failover for app errors).
                raise HTTPException(status_code=resp.status_code, detail=detail or "upstream error")
            upstream = resp
            break
        if upstream is None:
            raise HTTPException(status_code=502, detail=f"Stream upstream unavailable: {last_error}")

        # iter_lines() strips \n — we must add it back so the client can
        # parse NDJSON line-by-line with ReadLineAsync / readline().
        def _ndjson_lines():
            try:
                for line in upstream.iter_lines():
                    if line:
                        yield line + b"\n"
            except req_lib.RequestException as exc:
                logger.warning("[🔄] event=hub_stream_interrupted error=%s", exc)
                yield (json.dumps({"type": "error", "message": "stream interrupted",
                                   "content": tr("I couldn't finish the answer")}, ensure_ascii=False) + "\n").encode()
            finally:
                upstream.close()   # also runs when the client disconnects (generator closed)

        return StreamingResponse(_ndjson_lines(), media_type="application/x-ndjson")

    # ── Fan out ────────────────────────────────────────────────────────────
    per_target_timeout = max(2.0, req.timeout_seconds / max(1, len(target_names)))
    results: list[dict[str, Any]] = []

    for name in target_names:
        candidates = registry.get(name)
        if not candidates:
            results.append({
                "service": name,
                "status": "unavailable",
                "status_code": None,
                "payload": {"detail": f"Service not registered: {name}", "problem": "off"},
            })
            continue

        last_error = None
        responded = False
        for service in candidates:
            try:
                status_code, payload = proxy_request(
                    base_url=service["base_url"],
                    path=path,
                    method=req.method,
                    query=req.query,
                    body=req.body,
                    headers=req.headers,
                    timeout_seconds=per_target_timeout,
                )
                results.append({
                    "service": name,
                    "status": "ok" if status_code < 400 else "error",
                    "status_code": status_code,
                    "target": relay.without_key(service["base_url"]),
                    "payload": payload,
                })
                responded = True
                break
            except requests.RequestException as error:
                last_error = error
                if not may_fail_over(req.method, error):
                    logger.warning("[🔄] event=hub_no_failover_for_write service=%s method=%s error=%s",
                                   name, req.method, str(error)[:200])
                    break          # the instance may have done the work already: never run a write twice
                continue

        if not responded:
            results.append({
                "service": name,
                "status": "unavailable",
                "status_code": None,
                "payload": {
                    "detail": "No available instance responded",
                    "problem": "slow" if isinstance(last_error, requests.Timeout) and not isinstance(last_error, requests.ConnectTimeout) else "off",
                    "error": str(last_error) if last_error else "unknown",
                },
            })

    # ── Return ─────────────────────────────────────────────────────────────
    if len(target_names) == 1:
        # Backward-compatible unicast: return the same envelope as before
        result = results[0]
        if result["status"] == "unavailable":
            raise HTTPException(status_code=503, detail=result["payload"])
        return {
            "status_code": result["status_code"],
            "service": service_name,
            "target": result.get("target", ""),
            "payload": result["payload"],
        }

    # Multicast / broadcast: return aggregated envelope
    return {
        "service": "*" if service_name == "*" else service_name,
        "count": len(results),
        "ok": sum(1 for r in results if r["status"] == "ok"),
        "results": results,
    }


@app.get("/api/domains")
def get_domains():
    """Aggregate all unique module_tool_domains from registered services."""
    all_services = registry.all_services()
    domains: set[str] = set()
    for svc in all_services:
        caps = svc.get("capabilities") or {}
        svc_domains = caps.get("module_tool_domains") or []
        if isinstance(svc_domains, list):
            domains.update(str(d).strip().lower() for d in svc_domains if str(d).strip())
    result = sorted(domains) if domains else ["general"]
    return result


@app.get("/api/schemas")
def get_schemas():
    """Return domain schemas aggregated from registered service capabilities."""
    all_services = registry.all_services()
    schemas: dict[str, dict] = {}
    for svc in all_services:
        caps = svc.get("capabilities") or {}
        svc_schemas = caps.get("domain_schemas")
        if isinstance(svc_schemas, dict):
            for domain, schema in svc_schemas.items():
                if isinstance(schema, dict):
                    schemas.setdefault(str(domain).strip().lower(), {}).update(schema)
    return schemas


@app.get("/api/monitor/logs/{service_name}")
def monitor_logs(
    service_name: str,
    limit: int = 200,
    level: str | None = None,
    contains: str | None = None,
    mode: str = "raw",
    response_prompt: str | None = None,
    include_raw: bool = False,
    timeout_seconds: float = 8.0,
):
    candidates = registry.get(service_name)
    if not candidates:
        raise HTTPException(
            status_code=404,
            detail=f"Service not registered: {service_name}",
        )

    query: dict[str, object] = {"limit": max(1, min(limit, 2000))}
    if level:
        query["level"] = level
    if contains:
        query["contains"] = contains

    last_error = None
    for service in candidates:
        try:
            status_code, payload = proxy_request(
                base_url=service["base_url"],
                path="api/logs",
                method="GET",
                query=query,
                body=None,
                headers={},
                timeout_seconds=timeout_seconds,
            )
            if status_code < 400:
                raw_response = {
                    "status_code": status_code,
                    "service": service_name,
                    "target": relay.without_key(redact_sensitive_text(str(service["base_url"]))),
                    "payload": payload,
                }

                mode_normalized = (mode or "raw").strip().lower()
                if mode_normalized == "raw":
                    return raw_response

                rows = []
                if isinstance(payload, dict):
                    rows = payload.get("logs") or []
                if not isinstance(rows, list):
                    rows = []

                lines = [
                    str(row.get("formatted") or row.get("message") or "")
                    for row in rows
                    if isinstance(row, dict)
                ]
                text = "\n".join(line for line in lines if line)

                if mode_normalized in {"text", "transcribe"}:
                    return {
                        "status_code": status_code,
                        "service": service_name,
                        "target": relay.without_key(redact_sensitive_text(str(service["base_url"]))),
                        "mode": "text",
                        "text": text,
                        "line_count": len(lines),
                        **({"payload": payload} if include_raw else {}),
                    }

                if mode_normalized in {"ai", "analyze", "summary"}:
                    oracle_candidates = registry.get("oracle")
                    if oracle_candidates:
                        oracle_base = str(
                            oracle_candidates[0].get("base_url", "")
                        ).rstrip("/")
                        if oracle_base:
                            try:
                                oracle_response = requests.post(
                                    f"{oracle_base}/api/format",
                                    json={
                                        "command": "monitor.logs",
                                        "payload": {
                                            "service": service_name,
                                            "line_count": len(lines),
                                            "logs": rows,
                                        },
                                        "response_prompt": response_prompt
                                        or "Analyze these service logs and summarize key issues, warnings, and actions.",
                                        "max_length": 1800,
                                    },
                                    timeout=max(2.0, timeout_seconds),
                                )
                                if oracle_response.status_code < 400:
                                    ai_text = str(
                                        (oracle_response.json()
                                         or {}).get("text", "")
                                    ).strip()
                                    if ai_text:
                                        return {
                                            "status_code": status_code,
                                            "service": service_name,
                                            "target": relay.without_key(redact_sensitive_text(str(service["base_url"]))),
                                            "mode": "ai",
                                            "text": ai_text,
                                            "line_count": len(lines),
                                            **({"payload": payload} if include_raw else {}),
                                        }
                            except requests.RequestException:
                                pass

                    return {
                        "status_code": status_code,
                        "service": service_name,
                        "target": relay.without_key(redact_sensitive_text(str(service["base_url"]))),
                        "mode": "text_fallback",
                        "text": text,
                        "line_count": len(lines),
                        **({"payload": payload} if include_raw else {}),
                    }

                return {
                    "status_code": 400,
                    "service": service_name,
                    "detail": "Unsupported mode. Use raw | text | transcribe | ai | analyze | summary",
                }
            last_error = f"status={status_code}"
        except requests.RequestException as error:
            last_error = str(error)
            continue

    raise HTTPException(
        status_code=503,
        detail={
            "service": service_name,
            "message": "No available instance returned logs",
            "error": redact_sensitive_text(last_error or "unknown"),
        },
    )

# ── Status ────────────────────────────────────────────────────────────────────


@app.get("/api/status")
def status():
    services = []
    for service in registry.all_services():
        endpoint = f"{service['base_url'].rstrip('/')}{service.get('health_endpoint', '/health')}"
        item = dict(service)
        try:
            response = requests.get(endpoint, timeout=_health_timeout)
            item["health"] = "healthy" if response.status_code < 400 else "degraded"
            item["health_status_code"] = response.status_code
        except requests.RequestException:
            item["health"] = "unavailable"
            item["health_status_code"] = None
        services.append(item)

    return {"services": services}
