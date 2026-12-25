"""Hub client — register Argus with Hub and discover monitored services."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

import requests

from core import argus_settings as cfg
from core.ui_plugin import ui

from schemas.reports import LogEvent
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger(f"hestia_argus.{__name__}")

HUB_API_URL = os.getenv(
    "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
ARGUS_SERVICE_BASE_URL = os.getenv(
    "ARGUS_SERVICE_BASE_URL", "http://hestia_argus:19008"
).rstrip("/")

_no_logs: set[str] = set()      # services whose log did not answer at the last cycle


def register(*, quiet_success: bool = False) -> bool:
    """Register Argus with the Hub service registry. Returns True on success."""
    payload = {
        "name": "argus",
        "base_url": ARGUS_SERVICE_BASE_URL,
        "health_endpoint": "/health",
        "service_type": "core",
        "service_version": "1.0.0",
        "tags": ["core", "monitoring"],
        # One tag per dimension (Hub rejects duplicates: Argus used to be refused
        # on every registration and was never reachable through Hub).
        "topology_tags": ["layer:foundation", "domain:observability", "status:stable"],
        "capabilities": {
            "when_to_use": "health of the assistant: services up or down, incidents, logs, performance",
            "manual": "system_status first; system_incidents, system_log, system_performance, system_analysis for "
                      "details. Answer from live tools, never from memory.",
            "title": "System health",
            # Owns the "system" tool domain without being layer:domain.
            "owns_tool_domains": ["system"],
            "argus_status": {
                "description": "Live health snapshot of all Hestia services",
                "endpoint": f"{ARGUS_SERVICE_BASE_URL}/api/argus/status",
                "method": "GET",
            },
            "argus_logs": {
                "description": "Recent filtered log events from a service container",
                "endpoint": f"{ARGUS_SERVICE_BASE_URL}/api/argus/logs",
                "method": "GET",
                "parameters": {
                    "service": "Optional service name filter",
                    "level": "Minimum log level (WARNING/ERROR/CRITICAL)",
                    "since": "Time window e.g. 30m, 1h",
                },
            },
            "argus_analyze": {
                "description": "Full system analysis combining health and logs",
                "endpoint": f"{ARGUS_SERVICE_BASE_URL}/api/argus/analyze",
                "method": "POST",
            },
            "argus_remediate": {
                "description": "Create a remediation intent for Hephaestus via Hub-routed contract",
                "endpoint": f"{ARGUS_SERVICE_BASE_URL}/api/argus/remediate",
                "method": "POST",
            },
            "mcp_endpoint": f"{ARGUS_SERVICE_BASE_URL.rstrip('/')}/mcp",
            "module_tool_domains": ["system"],
            # WebUI plugin (Health page, System status widget): manifest URL + version for the Hub catalog.
            **ui.capabilities(ARGUS_SERVICE_BASE_URL),
            # LLM use cases (hestia_common.oracle_usecases shape): chain/mode chosen in Oracle → Models.
            "llm_usecases": [{"id": "argus.analysis", "label": "System health · alarm analysis", "chain": "fast",
                              "help": "Tells and analyses the health alarms of the services.",
                              "thinking": "auto", "mode": "follow"}],
        },
    }
    try:
        resp = requests.post(
            f"{HUB_API_URL}/registry/register", json=payload, timeout=10
        )
        resp.raise_for_status()
        if quiet_success:
            logger.debug(
                "event=argus_registered_with_hub_successfully Argus registered with Hub successfully")
        else:
            logger.info(
                "event=argus_registered_with_hub_successfully Argus registered with Hub successfully")
        return True
    except Exception as exc:
        logger.warning(
            "event=hub_registration_failed Hub registration failed: %s", exc)
        return False


def _newest(services: list[dict]) -> list[dict]:
    """One address per module, the last that registered (as Hub does). A module that moved leaves its old address in the
    registry: checked last, it made a module that answers look down, and Oracle «Not available» for good."""
    last: dict[str, dict] = {}
    for svc in services:
        name = str(svc.get("name") or "")
        if name not in last or float(svc.get("updated_at") or 0) >= float(last[name].get("updated_at") or 0):
            last[name] = svc
    return list(last.values())


def discover_services() -> list[dict]:
    """Query Hub registry and return the list of registered services."""
    try:
        resp = requests.get(f"{HUB_API_URL}/registry/services", timeout=10)
        resp.raise_for_status()
        return _newest(resp.json().get("services", []))
    except Exception as exc:
        logger.warning(
            "event=could_fetch_service_registry_from Could not fetch service registry from Hub: %s", exc)
        return []


def fetch_service_log_events(
    service_name: str,
    *,
    level: str = "WARNING",
    limit: int = 200,
    contains: str | None = None,
    timeout_seconds: float = 8.0,
) -> list[LogEvent]:
    """Fetch service logs via Hub monitor endpoint and normalize into LogEvent rows."""
    params: dict[str, object] = {
        "mode": "raw",
        "limit": max(1, min(limit, 2000)),
        "level": level,
        "timeout_seconds": timeout_seconds,
    }
    if contains:
        params["contains"] = contains

    try:
        response = requests.get(
            f"{HUB_API_URL}/monitor/logs/{service_name}",
            params=params,
            timeout=max(2.0, timeout_seconds + 2.0),
        )
        response.raise_for_status()
        payload = (response.json() or {}).get("payload") or {}
        rows = payload.get("logs") or []
        if not isinstance(rows, list):
            return []

        events: list[LogEvent] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            events.append(
                LogEvent(
                    timestamp=str(
                        row.get("ts") or datetime.now(timezone.utc).isoformat()),
                    service=service_name,
                    container=f"hestia_{service_name}",
                    level=str(row.get("level") or "INFO").upper(),
                    message=str(row.get("formatted") or row.get(
                        "message") or "").strip(),
                )
            )
        _no_logs.discard(service_name)
        return events
    except Exception as exc:
        # Said once, not at every cycle: a computer that is off filled the log it was meant to watch.
        level_now = logging.DEBUG if service_name in _no_logs else logging.WARNING
        _no_logs.add(service_name)
        logger.log(
            level_now,
            "event=could_fetch_logs_hub_monitor Could not fetch logs via Hub monitor | service=%s error=%s",
            service_name,
            exc,
        )
        return []


def request_hephaestus_remediation(
    *,
    source: str,
    service: str,
    issue: str,
    severity: str = "warning",
    requested_action: str = "runbook_autoselect",
    environment: str = "dev",
    dry_run: bool = True,
    auto_approve: bool = False,
    metadata: dict[str, object] | None = None,
) -> tuple[bool, dict]:
    body = {
        "source": source,
        "service": service,
        "issue": issue,
        "severity": severity,
        "requested_action": requested_action,
        "environment": environment,
        "dry_run": bool(dry_run),
        "auto_approve": bool(auto_approve),
        "metadata": metadata or {},
    }
    envelope = {
        "method": "POST",
        "headers": {},
        "query": {},
        "body": body,
        "timeout_seconds": float(cfg.get_int(cfg.REMEDIATE_TIMEOUT, 1)),
    }
    try:
        response = requests.post(
            f"{HUB_API_URL}/route/hephaestus/api/hephaestus/remediate",
            json=envelope,
            timeout=max(5.0, float(envelope["timeout_seconds"]) + 2.0),
        )
        if response.status_code != 200:
            return False, {
                "status": "error",
                "error": f"hub_route_status_{response.status_code}",
                "detail": response.text[:300],
            }
        routed = response.json() if response.content else {}
        status_code = int((routed or {}).get("status_code", 500))
        payload = (routed or {}).get("payload") if isinstance((routed or {}).get("payload"), dict) else {
            "raw": (routed or {}).get("payload")
        }
        if status_code >= 400:
            return False, {
                "status": "error",
                "error": f"hephaestus_status_{status_code}",
                "payload": payload,
            }
        return True, payload
    except Exception as exc:
        logger.warning(
            "event=argus_hephaestus_remediation_failed Hephaestus remediation request failed: %s", exc)
        return False, {
            "status": "error",
            "error": str(exc),
        }


def route(service: str, path: str, method: str = "GET", body: object = None, query: dict | None = None,
          timeout: float = 10) -> tuple[bool, object]:
    """Any Hub route (``/route/<service>/<path>``): ``(ok, payload)``; never raises."""
    try:
        resp = requests.post(f"{HUB_API_URL}/route/{service}/{path.lstrip('/')}",
                             json={"method": method, "headers": {}, "query": query or {}, "body": body,
                                   "timeout_seconds": timeout}, timeout=timeout + 4)
        if resp.status_code != 200:
            return False, resp.text[:300]
        routed = resp.json() or {}
        return int(routed.get("status_code", 500)) < 400, routed.get("payload")
    except Exception as exc:
        logger.warning("[🔄] event=argus_hub_route_failed service=%s path=%s error=%s", service, path, exc)
        return False, str(exc)
