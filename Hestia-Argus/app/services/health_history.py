"""Health history + incidents — what the *Health* page shows (SPEC 2026-10-18-core-modules-and-external-mcp §A2).

- **History**: per service, one sample per minute (worst status seen in that minute), last 24 h. In memory only:
  an Argus restart starts it again.
- **Incidents** = the journal of notable events (oracle-offline v3 F): a service that stops being "up" opens an
  incident; every step Argus takes (alert to Hermes, automatic restart through Hephaestus, repair request,
  recheck planned in the agenda, manual recheck, giving up) is appended as an action; recovery closes it. Each
  change is also written to Archive (``/api/argus-store``, kind ``incident``; Argus owns no DB) and reloaded at
  start, so the journal survives restarts. It sends nothing by itself: Hermes notices point to it.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from typing import Any
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger(f"hestia_argus.{__name__}")

MINUTES_KEPT = 24 * 60
CLOSED_KEPT = 200
ACTIONS_KEPT = 40
_RANK = {"up": 0, "degraded": 1, "down": 2}
_CODE = {0: "u", 1: "w", 2: "d"}      # strip codes: up · warning (degraded) · down; "-" = no data

_lock = threading.Lock()
_minutes: dict[str, deque] = {}                 # service → deque[[minute_epoch, rank]]
_last: dict[str, dict[str, Any]] = {}           # service → {status, error, checked_at}
_cycle: dict[str, Any] = {"at": None, "ms": None, "count": 0}
_open: dict[str, dict[str, Any]] = {}           # service → incident
_closed: deque = deque(maxlen=CLOSED_KEPT)
_seq = {"n": 0}


_STORE = "api/argus-store/records"
_store_writer = None   # callable(row) — set by start_journal(); None = memory only (tests, local run)


def _persist(inc: dict | None) -> None:
    """Write one incident to the journal in Archive (background, best effort)."""
    if inc is None or _store_writer is None:
        return
    from datetime import datetime, timezone
    snap = {k: (list(map(dict, v)) if k == "actions" else v) for k, v in inc.items()}
    row = {"kind": "incident", "id": snap["id"], "ref_id": snap["service"],
           "at": datetime.fromtimestamp(snap["opened_at"], tz=timezone.utc).isoformat(), "data": snap,
           "updated_at": datetime.now(timezone.utc).isoformat(), "deleted": False}
    _store_writer(row)


def start_journal(route, *, attempts: int = 8, wait: float = 5.0) -> int:
    """Reload the journal from Archive and keep writing to it. ``route`` = ``hub_client.route``. Returns rows.

    One writer thread: the changes of an incident arrive in the order they happened (a thread each let an older state
    land last, and a closed incident came back open). Archive starts together with Argus: it is asked again for a few
    minutes before giving up."""
    global _store_writer
    rows_to_write: queue.Queue = queue.Queue()

    def writer() -> None:
        while True:
            row = rows_to_write.get()
            for pause in (2.0, 10.0, 0.0):
                ok, res = route("archive", _STORE, "PUT", {"rows": [row]}, timeout=8)
                if ok or not pause:
                    break
                time.sleep(pause)
            if not ok:
                logger.warning("[🔄] event=argus_journal_write_failed id=%s error=%s", row["id"], str(res)[:200])

    threading.Thread(target=writer, daemon=True, name="argus-journal").start()
    _store_writer = rows_to_write.put
    for n in range(max(1, attempts)):
        ok, res = route("archive", _STORE, "GET", query={"kind": "incident", "order": "-at", "limit": CLOSED_KEPT + 50})
        if ok:
            break
        if n + 1 < attempts:
            time.sleep(min(60.0, wait * 2 ** n))
    rows = (res or {}).get("rows") if ok and isinstance(res, dict) else []
    loaded = 0
    stale: list[dict] = []
    with _lock:
        for r in reversed(rows or []):           # oldest first: appendleft keeps the newest on top
            inc = dict(r.get("data") or {})
            if not inc.get("id") or not inc.get("service"):
                continue
            inc.setdefault("actions", [])
            if inc.get("closed_at"):
                _closed.appendleft(inc)
            elif inc["service"] not in _open:
                _open[inc["service"]] = inc
            elif _open[inc["service"]]["id"] != inc["id"]:      # two open for one service: only the newer goes on
                known = _open[inc["service"]]
                older, newer = sorted((known, inc), key=lambda i: i["opened_at"])
                _open[inc["service"]] = newer
                older["closed_at"] = newer["opened_at"]
                _closed.appendleft(older)
                stale.append(older)
            loaded += 1
        ordered = sorted(_closed, key=lambda i: i["closed_at"], reverse=True)
        _closed.clear()
        _closed.extend(ordered)
    for inc in stale:
        _persist(inc)
    logger.info("event=argus_journal_loaded rows=%d", loaded)
    return loaded


def is_open(service: str) -> bool:
    with _lock:
        return service in _open


def reset() -> None:
    """Tests only."""
    global _store_writer
    _store_writer = None
    with _lock:
        _minutes.clear(); _last.clear(); _open.clear(); _closed.clear()
        _cycle.update(at=None, ms=None, count=0)


# ── recording ───────────────────────────────────────────────────────────────

def record(service: str, status: str, error: str | None = None, at: float | None = None) -> None:
    """One health sample (monitor cycle or manual recheck)."""
    at = time.time() if at is None else at
    rank = _RANK.get(status, 2)
    minute = int(at // 60) * 60
    with _lock:
        ring = _minutes.setdefault(service, deque(maxlen=MINUTES_KEPT))
        if ring and ring[-1][0] == minute:
            ring[-1][1] = max(ring[-1][1], rank)
        else:
            ring.append([minute, rank])
        _last[service] = {"status": status, "error": error, "checked_at": at}


def record_cycle(health: dict[str, Any], ms: int | None = None, at: float | None = None) -> None:
    """All HealthReports of one monitor cycle."""
    at = time.time() if at is None else at
    for name, report in health.items():
        record(name, getattr(report, "status", "down"), getattr(report, "error", None), at)
    with _lock:
        _cycle.update(at=at, ms=ms, count=int(_cycle["count"]) + 1)


def status_text(status: str) -> str:
    """A health state as people say it (the raw word stays in the data)."""
    return {"up": tr("it works"), "down": tr("does not answer"), "degraded": tr("works badly")}.get(str(status), str(status))


def note_unhealthy(service: str, status: str, error: str | None = None) -> bool:
    """Open an incident (True) or follow a status change of the open one (False)."""
    now = time.time()
    with _lock:
        inc = _open.get(service)
        if inc is None:
            _seq["n"] += 1
            _open[service] = {"id": f"{service}-{int(now)}-{_seq['n']}", "service": service, "status": status,
                              "error": error, "opened_at": now, "closed_at": None,
                              "actions": [{"at": now, "kind": "detected", "ok": None,
                                           "text": tr("Detected: {0}", status_text(status)) + (f" — {error}" if error else "")}]}
            opened = True
            changed = _open[service]
        else:
            changed = None
            if inc["status"] != status:
                inc["actions"].append({"at": now, "kind": "status", "ok": None, "text": tr("Now {0}", status_text(status))})
                del inc["actions"][:-ACTIONS_KEPT]
                changed = inc
            inc["status"], inc["error"] = status, error
            opened = False
    _persist(changed)
    if opened:
        logger.info("event=argus_incident_opened service=%s status=%s", service, status)
    return opened


def note_action(service: str, kind: str, text: str, ok: bool | None = None) -> None:
    """What Argus did about an open incident (ignored when nothing is open)."""
    with _lock:
        inc = _open.get(service)
        if inc is None:
            return
        inc["actions"].append({"at": time.time(), "kind": kind, "ok": ok, "text": text})
        del inc["actions"][:-ACTIONS_KEPT]
    _persist(inc)


def note_recovered(service: str) -> None:
    now = time.time()
    with _lock:
        inc = _open.pop(service, None)
        if inc is None:
            return
        inc["actions"].append({"at": now, "kind": "recovered", "ok": True, "text": tr("Back online")})
        inc["closed_at"], inc["status"] = now, "up"
        _closed.appendleft(inc)
    _persist(inc)
    logger.info("event=argus_incident_closed service=%s duration_s=%d", service, int(now - inc["opened_at"]))


def forget(service: str) -> None:
    """A service that left the registry (a computer unlinked): it is not down, it is gone."""
    with _lock:
        _last.pop(service, None)
        _minutes.pop(service, None)
    note_action(service, "status", tr("No longer part of the system"))
    note_recovered(service)


# ── reading ─────────────────────────────────────────────────────────────────

def _copy(inc: dict) -> dict:
    out = dict(inc)
    out["actions"] = [dict(a) for a in inc["actions"]]
    out["duration_seconds"] = round((inc["closed_at"] or time.time()) - inc["opened_at"], 1)
    return out


def incidents(limit: int = 20) -> dict:
    limit = max(0, min(int(limit), CLOSED_KEPT))
    with _lock:
        open_ = sorted((_copy(i) for i in _open.values()), key=lambda i: i["opened_at"], reverse=True)
        recent = [_copy(i) for i in list(_closed)[:limit]]
    return {"open": open_, "recent": recent, "open_count": len(open_)}


def history(minutes: int = 360, buckets: int = 60, now: float | None = None) -> dict:
    """Per service: last status + a strip of ``buckets`` codes (worst status per bucket) over ``minutes``."""
    minutes = max(5, min(int(minutes), MINUTES_KEPT))
    buckets = max(1, min(int(buckets), minutes))
    now = time.time() if now is None else now
    start = now - minutes * 60
    width = minutes * 60 / buckets
    out: dict[str, dict] = {}
    with _lock:
        for name in sorted(set(_minutes) | set(_last)):
            worst = [-1] * buckets
            up = total = 0
            for minute, rank in _minutes.get(name, ()):
                if minute + 60 <= start:
                    continue
                i = min(buckets - 1, max(0, int((minute - start) // width)))
                worst[i] = max(worst[i], rank)
                total += 1
                up += rank == 0
            last = _last.get(name, {})
            out[name] = {"status": last.get("status"), "error": last.get("error"),
                         "checked_at": last.get("checked_at"),
                         "strip": "".join(_CODE.get(r, "-") for r in worst),
                         "uptime_pct": round(100 * up / total, 1) if total else None,
                         "incident_open": name in _open}
        cycle = dict(_cycle)
    return {"minutes": minutes, "buckets": buckets, "bucket_seconds": round(width, 1), "from": start, "to": now,
            "last_cycle_at": cycle["at"], "last_cycle_ms": cycle["ms"], "services": out}


def overview() -> dict:
    """Cheap snapshot from the last monitor cycle (widget *System status*, no network)."""
    with _lock:
        last = {k: dict(v) for k, v in _last.items()}
        cycle = dict(_cycle)
        open_count = len(_open)
    bad = sorted(n for n, v in last.items() if v.get("status") != "up")
    return {"last_cycle_at": cycle["at"], "last_cycle_ms": cycle["ms"], "cycles": cycle["count"],
            "total": len(last), "healthy": len(last) - len(bad), "unhealthy": len(bad),
            "unhealthy_services": [{"service": n, "status": last[n].get("status"), "error": last[n].get("error")}
                                   for n in bad],
            "open_incidents": open_count}


def recheck_targets() -> list[dict]:
    """Quick-action chips: one per service that is not up (open incident or last sample bad)."""
    with _lock:
        names = {n for n, v in _last.items() if v.get("status") != "up"} | set(_open)
        last = {n: dict(_last.get(n, {})) for n in names}
    from hestia_common.areas import module_label
    # people read «Recheck Self care · not answering», never a module name or a raw error
    words = {"down": tr("does not answer"), "degraded": tr("answers slowly"), "unknown": tr("unknown state")}
    return [{"id": n, "label": tr("Recheck {0}", tr(module_label(n))), "icon": "refresh", "state": "late",
             "hint": words.get(str(last[n].get("status") or "down"), tr("does not answer"))} for n in sorted(names)]
