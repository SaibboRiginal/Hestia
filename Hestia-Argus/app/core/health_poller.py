"""Health poller — polls /health endpoints for every registered service."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import requests

from schemas.reports import HealthReport
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger(f"hestia_argus.{__name__}")

_TIMEOUT = 5  # seconds per request


def poll_service(service: dict) -> HealthReport:
    """Poll a single service's /health endpoint and return a HealthReport."""
    name = service.get("name", "unknown")
    base_url = service.get("base_url", "").rstrip("/")
    health_url = f"{base_url}/health"
    t0 = time.perf_counter()
    report = _poll(name, health_url)
    report.ms = int((time.perf_counter() - t0) * 1000)
    return report


def _poll(name: str, health_url: str) -> HealthReport:
    try:
        resp = requests.get(health_url, timeout=_TIMEOUT)
        if resp.status_code == 200:
            try:
                details = resp.json()
            except Exception:
                details = {"raw": resp.text[:200]}
            return HealthReport(
                service=name,
                status="up",
                details=details,
                checked_at=datetime.now(timezone.utc),
            )
        else:
            return HealthReport(
                service=name,
                status="degraded",
                error=tr("HTTP {0}", resp.status_code),
                checked_at=datetime.now(timezone.utc),
            )
    except requests.exceptions.ConnectionError:
        return HealthReport(
            service=name,
            status="down",
            error="Connection refused",
            checked_at=datetime.now(timezone.utc),
        )
    except Exception as exc:
        return HealthReport(
            service=name,
            status="down",
            error=str(exc),
            checked_at=datetime.now(timezone.utc),
        )


def poll_all(services: list[dict]) -> dict[str, HealthReport]:
    """Poll all services and return a mapping of name → HealthReport."""
    results: dict[str, HealthReport] = {}
    for svc in services:
        name = svc.get("name", "unknown")
        results[name] = poll_service(svc)
    return results
