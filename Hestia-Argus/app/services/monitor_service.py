"""Monitor service — background polling loop.

Each cycle (every ``argus.poll.interval`` seconds, central setting):
  1. Queries Hub for the current service registry.
  2. Polls each service's /health endpoint.
  3. Fetches only NEW log lines from each container (incremental cursor).
  4. Dispatches deduplicated alerts via Hermes for:
       - Health issues (down / degraded)
       - Log events at WARNING / ERROR / CRITICAL level
  5. Sends recovery notifications when a previously-alerted service comes back.
  6. Checks Hecate provider auth status and emits service.action_required
     events for any broken provider (Google / Outlook).
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from datetime import datetime, timezone

from core import argus_settings as cfg
from core import docker_client, forge_proposer, health_poller, hub_client
from services import oracle_watch, health_history, immune, performance
from hestia_common.areas import module_label
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

try:
    from hestia_common.agenda_client import AgendaClient, template as agenda_template
except ModuleNotFoundError:  # local run without the shared package on sys.path
    AgendaClient = None  # type: ignore[assignment]
    agenda_template = None  # type: ignore[assignment]
try:
    from hestia_common.presence_client import PresenceClient
    _presence = PresenceClient("argus", hub_client.HUB_API_URL)
except ModuleNotFoundError:  # local run without the shared package on sys.path
    _presence = None
from schemas.reports import LogEvent
from schemas.reports import ServiceAlert
from worker.alert_worker import send_alert, send_recovery

logger = logging.getLogger(f"hestia_argus.{__name__}")

# Services currently known to be unhealthy — used to detect recovery.
# Value is the last known bad status string.
_unhealthy: dict[str, str] = {}
_unhealthy_lock = threading.Lock()
_seen_log_fingerprints: set[str] = set()
_seen_log_order: deque[str] = deque()
_seen_log_lock = threading.Lock()
_log_services: set[str] = set()
_started_at = 0.0            # set by start(); lines written before it were already seen by the previous run


def _event_time(event: LogEvent) -> float | None:
    try:
        at = datetime.fromisoformat(str(event.timestamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).timestamp()

# ── Repair follow-up in the assistant agenda ────────────────────────────────
# A service that stays down is not forgotten: Argus plans "argus.repair.<svc>"
# rechecks in Hestia's agenda (fired by Chronos → POST /api/argus/recheck/<svc>)
# with exponential backoff; each recheck re-requests the Hephaestus repair.
# The user sees them and can move/cancel. Recovery closes the entry.
_repair_attempts: dict[str, int] = {}
_agenda = AgendaClient("argus", hub_client.HUB_API_URL) if AgendaClient else None


def _repair_key(service: str) -> str:
    return f"argus.repair.{service}"


def _plan_recheck(service: str, status: str, error: str | None) -> None:
    if _agenda is None:
        return
    attempt = _repair_attempts.get(service, 0) + 1
    _repair_attempts[service] = attempt
    first = cfg.get_int(cfg.REPAIR_RECHECK, 1)
    cap = max(first, cfg.get_int(cfg.REPAIR_RECHECK_MAX, 1))
    minutes = min(cap, first * 2 ** (attempt - 1))
    when = datetime.now(timezone.utc).timestamp() + minutes * 60
    _agenda.plan(
        _repair_key(service), tr("Recheck «{0}» ({1}), attempt {2}", tr(module_label(service)), health_history.status_text(status), attempt),
        datetime.fromtimestamp(when, tz=timezone.utc),
        action={"service": "argus", "path": f"/api/argus/recheck/{service}", "method": "POST",
                "body": {"trigger": "agenda"}, "timeout_seconds": 30},
        description=tr("«{0}» {1}: I check again and, if needed, ask for the repair again.",
                       tr(module_label(service)), health_history.status_text(status)),
        params={"service": service, "attempt": attempt})
    health_history.note_action(service, "recheck_planned", tr("Recheck planned in {0} min (attempt {1})", minutes, attempt))


def _close_repair(service: str) -> None:
    if _repair_attempts.pop(service, None) is not None and _agenda is not None:
        _agenda.done(_repair_key(service))


def recheck(service: str) -> dict:
    """Agenda follow-up for an unhealthy service: still down → repair again + next recheck."""
    target = next((s for s in hub_client.discover_services() if s.get("name") == service), None)
    if target is None:
        report_status, error = "down", "not registered on Hub"
    else:
        report = health_poller.poll_service(target)
        report_status, error = report.status, report.error
    health_history.record(service, report_status, error)
    health_history.note_action(service, "recheck", tr("Rechecked: {0}", health_history.status_text(report_status)), ok=report_status == "up")
    if report_status == "up":
        health_history.note_recovered(service)
        _close_repair(service)
        with _unhealthy_lock:
            was = _unhealthy.pop(service, None)
        if service == oracle_watch.ORACLE:
            oracle_watch.observe("up")
        elif was:
            send_recovery(service)
        return {"status": "ok", "service": service, "health": "up", "message": tr("{0} answers ✓", tr(module_label(service)))}
    health_history.note_unhealthy(service, report_status, error)
    if service == oracle_watch.ORACLE:
        oracle_watch.observe(report_status if target is not None else None, error)
    ok, response = (False, {"skipped": "auto_remediate_disabled"})
    if cfg.remediate_on():
        ok, response = hub_client.request_hephaestus_remediation(
            source="argus.recheck", service=service, issue=f"service_{report_status}",
            severity="critical" if report_status == "down" else "warning",
            requested_action="auto_health_recovery", environment=cfg.get_str(cfg.REMEDIATE_ENVIRONMENT),
            dry_run=False, auto_approve=cfg.remediate_alone(),
            metadata={"status": report_status, "error": error, "recheck_attempt": _repair_attempts.get(service, 0)})
        health_history.note_action(service, "remediation", tr("Repair asked again"), ok=ok)
    _plan_recheck(service, report_status, error)
    logger.info("[🔄] event=argus_recheck_still_unhealthy service=%s status=%s remediation_ok=%s next_attempt=%d",
                service, report_status, ok, _repair_attempts.get(service, 0))
    return {"status": "ok", "service": service, "health": report_status,
            "message": f"{tr(module_label(service))}: {health_history.status_text(report_status)}" + (tr(" · repair requested") if ok else ""),
            "remediation_requested": ok, "remediation": response,
            "next_attempt": _repair_attempts.get(service, 0)}


_degraded_reported: dict[str, float] = {"count": -1.0, "at": 0.0}


def _report_degraded() -> None:
    """Fact for the assistant presence ("Tired" with N modules in error): sent when the count
    changes, refreshed every 10 min; expires after 30 min if Argus stops reporting."""
    if _presence is None:
        return
    with _unhealthy_lock:
        count = len(_unhealthy)
    now = time.monotonic()
    if count == _degraded_reported["count"] and now - _degraded_reported["at"] < 600:
        return
    _degraded_reported.update(count=float(count), at=now)
    _presence.signal("health.degraded_services", count, meta={"module": "argus"}, ttl_seconds=1800)


def _is_new_log_event(event: LogEvent) -> bool:
    # Timestamp included: each occurrence is seen exactly once (repeat counting for
    # Forge proposals), while the Hub re-serving the same row is still deduped.
    # Alert spam is prevented separately by the alert_worker cooldown.
    fingerprint = f"{event.timestamp}|{event.service}|{event.level}|{event.message}"
    with _seen_log_lock:
        if fingerprint in _seen_log_fingerprints:
            return False
        _seen_log_fingerprints.add(fingerprint)
        _seen_log_order.append(fingerprint)
        # At least two cycles of what the Hub serves again (every module, its last lines): with a smaller memory old
        # lines were forgotten and counted as new.
        cache_size = max(cfg.get_int(cfg.SEEN_CACHE_SIZE, 500),
                         2 * len(_log_services) * cfg.get_int(cfg.HUB_LOG_LIMIT, 1))
        while len(_seen_log_order) > cache_size:
            dropped = _seen_log_order.popleft()
            _seen_log_fingerprints.discard(dropped)
    return True


def _collect_new_log_events(service_name: str) -> list[LogEvent]:
    if cfg.get_str(cfg.LOG_SOURCE) == "docker":
        container_name = f"hestia_{service_name}"
        return docker_client.poll_container_logs(container_name, service_name)
    events = hub_client.fetch_service_log_events(
        service_name,
        level="WARNING",
        limit=cfg.get_int(cfg.HUB_LOG_LIMIT, 1),
    )
    _log_services.add(service_name)
    return [event for event in events if _is_new_log_event(event) and (_event_time(event) or time.time()) >= _started_at]


def _monitor_loop() -> None:
    # Brief startup pause so other services can initialise first.
    time.sleep(15)
    while True:
        try:
            _run_once()
        except Exception as exc:
            logger.error(
                "event=error_monitor_loop Error in monitor loop: %s", exc, exc_info=True)
        time.sleep(cfg.get_int(cfg.POLL_INTERVAL, 10))


def _performance_alert(service: str, metric: str, message: str) -> None:
    send_alert(ServiceAlert(service=service, kind="performance", level="WARNING", message=message, metric=metric))


def _run_once() -> None:
    t0 = time.perf_counter()
    logger.info("event=monitor_cycle_start")
    services = hub_client.discover_services()
    health = health_poller.poll_all(services)
    health_history.record_cycle(health, ms=int((time.perf_counter() - t0) * 1000))
    # Performance sample every N cycles, in its own thread (Docker stats can be slow).
    performance.maybe_sample(health, hub_api_url=hub_client.HUB_API_URL, route=hub_client.route,
                             alert=_performance_alert)

    # Linked accounts (Google/Outlook) are checked by the module that owns them, with one setting (2026-12-14
    # settings cleanup: the second check here sent the same notice twice).

    # --- Oracle watch: its own notice replaces the generic one below ---
    oracle = health.get(oracle_watch.ORACLE)
    if oracle is not None or services:  # empty registry = Hub down: say nothing about Oracle
        oracle_watch.observe(oracle.status if oracle else None, oracle.error if oracle else "not registered on Hub",
                             models=str((oracle.details or {}).get("models") or "") if oracle else None)

    # --- Health alerts & recovery ---
    for name, report in health.items():
        with _unhealthy_lock:
            was_unhealthy = name in _unhealthy
        # Immune system: a module that stays down is restarted (Hephaestus), 1 to N times (v3 B).
        immune.observe(name, report.status == "up")

        if report.status != "up":
            with _unhealthy_lock:
                _unhealthy[name] = report.status
            if health_history.note_unhealthy(name, report.status, report.error):
                health_history.note_action(name, "alert", tr("I told you") if name != oracle_watch.ORACLE
                                           else tr("«Unavailable» state after the wait"))
            if name != oracle_watch.ORACLE:
                send_alert(
                    ServiceAlert(
                        service=name,
                        kind="health",
                        level="CRITICAL" if report.status == "down" else "WARNING",
                        message=(
                            f"Service '{name}' is {report.status}. "
                            f"Error: {report.error or 'unknown'}"
                        ),
                    )
                )
            if cfg.remediate_on() and not was_unhealthy:
                dry_run = False
                ok, response = hub_client.request_hephaestus_remediation(
                    source="argus.monitor",
                    service=name,
                    issue=f"service_{report.status}",
                    severity="critical" if report.status == "down" else "warning",
                    requested_action="auto_health_recovery",
                    environment=cfg.get_str(cfg.REMEDIATE_ENVIRONMENT),
                    dry_run=dry_run,
                    auto_approve=cfg.remediate_alone(),
                    metadata={
                        "status": report.status,
                        "error": report.error,
                        "from_monitor_loop": True,
                    },
                )
                health_history.note_action(
                    name, "remediation",
                    tr("Repair requested") + (tr(" (test, dry-run)") if dry_run else ""), ok=ok)
                logger.info(
                    "event=argus_autoremediate_requested service=%s ok=%s dry_run=%s response=%s",
                    name,
                    ok,
                    dry_run,
                    str(response)[:250],
                )
                _plan_recheck(name, report.status, report.error)
        elif was_unhealthy:
            with _unhealthy_lock:
                _unhealthy.pop(name, None)
            _close_repair(name)
            health_history.note_recovered(name)
            if name != oracle_watch.ORACLE:
                send_recovery(name)
        elif health_history.is_open(name):
            # An incident reloaded from the journal after an Argus restart: the service is fine now.
            health_history.note_recovered(name)

    if health:       # an empty registry is the Hub down, not everything gone
        with _unhealthy_lock:
            gone = set(_unhealthy) - set(health)
            for name in gone:
                _unhealthy.pop(name, None)
        for name in gone:
            _close_repair(name)
            if name != oracle_watch.ORACLE:
                health_history.forget(name)

    _report_degraded()

    # --- Incremental log polling + log alerts ---
    for svc in services:
        name = svc.get("name", "unknown")
        new_events = _collect_new_log_events(name)

        for event in new_events:
            at = _event_time(event)
            due = forge_proposer.observe(event.service, event.level, event.message, at)
            if due:   # off the loop: the proposal asks the model for a title the owner can read
                threading.Thread(target=forge_proposer.propose, args=(hub_client.HUB_API_URL, event.service, due),
                                 name="argus-forge-proposal", daemon=True).start()
            if event.level == "WARNING" and forge_proposer.in_startup(at):
                continue        # everything is starting: recovery paths are normal, and each notice costs a model call
            send_alert(
                ServiceAlert(
                    service=event.service,
                    kind="log",
                    level=event.level,
                    message=event.message,
                )
            )

    logger.info(
        "event=monitor_cycle_done ms=%d services_polled=%d",
        int((time.perf_counter() - t0) * 1000),
        len(services),
    )


def _load_pauses() -> None:
    """The pauses between fix proposals live in Archive, which starts together with Argus."""
    for wait in (5, 10, 20, 40, 60, 60, 60):
        time.sleep(wait)
        if forge_proposer.load_pauses(hub_client.route):
            return
    logger.warning("[🔄] event=argus_forge_pauses_not_loaded fallback=memory")


def start() -> None:
    """Launch the monitoring loop in a daemon background thread."""
    global _started_at
    _started_at = time.time()
    forge_proposer.mark_started(_started_at)
    threading.Thread(target=_load_pauses, daemon=True, name="argus-forge-pauses").start()
    # Journal of notable events (incidents) from Archive, kept up to date there (v3 F).
    threading.Thread(target=health_history.start_journal, args=(hub_client.route,), daemon=True,
                     name="argus-journal-load").start()
    if _agenda is not None and agenda_template is not None:
        _agenda.register_async([], templates=[agenda_template(
            "recheck", tr("Recheck a service"), service="argus", path="/api/argus/recheck/{service}",
            type="task", types=["task", "job"], icon="refresh",
            fields={"service": {"type": "string", "label": tr("Service"), "in": "path", "description": tr("Service name (e.g. hecate)")}},
            required=["service"], title=tr("Recheck {service}"),
            description=tr("At the chosen time I check that it works and repair it if needed."))])
    thread = threading.Thread(
        target=_monitor_loop,
        daemon=True,
        name="argus-monitor-loop",
    )
    thread.start()
    logger.info(
        "event=argus_monitor_loop_started interval_s=%s", cfg.get_int(cfg.POLL_INTERVAL, 10))
