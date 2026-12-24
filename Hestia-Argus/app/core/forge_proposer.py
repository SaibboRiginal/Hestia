"""Turn recurring errors — and recurring fallbacks — into Forge fix proposals.

Argus observes; Hephaestus/Forge executes.  When the same error signature from
one service shows up ``argus.forge.threshold`` times inside the
``argus.forge.window`` (central settings), Argus hands the fix to Forge (via Hub).  Forge's permission mode
(ask | auto | full_auto) decides whether it codes right away or waits for the user.  One proposal per signature per
cooldown (kept in Archive: a restart does not forget it), so the user is never spammed.

A start is not a fault: when the computer is switched on every module uses its recovery path for a moment, because the
others are not ready yet. Events of the first ``STARTUP_GRACE`` seconds are not counted, and a fallback is proposed only
when it goes on for ``FALLBACK_SPAN`` seconds: three lines in the same minute are one hiccup.

A recurring **fallback** counts too (dossier docs/work/2026-11-18-real-test-problems F): a ``[🔄]`` line (the code took its
recovery path) is a WARNING, but when it keeps coming the main path stopped working — usually something outside
changed (a provider's answer, an API, a model). Nothing is declared in advance: «it breaks? it gets fixed».

The task gets a ``title`` written for the owner (in his language, without module names or code; one short model call,
a plain sentence when the model does not answer) and an ``origin`` (what, where, how often, when, a redacted sample)
that the Development page shows as «Where it comes from».
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from datetime import datetime, timezone

import requests

from core import argus_settings as cfg
from hestia_common.redact import redact

logger = logging.getLogger("hestia_argus.forge_proposer")

_STORE = "api/argus-store/records"
_LEVELS = {"ERROR", "CRITICAL"}
FALLBACK_MARK = "[🔄]"
_VOLATILE = re.compile(r"0x[0-9a-f]+|\b[0-9a-f]{8,}\b|\d+(\.\d+)?|'[^']*'|\"[^\"]*\"", re.IGNORECASE)

STARTUP_GRACE = 300.0        # after Argus starts (it starts with everything else): recovery paths are normal here
FALLBACK_SPAN = 600.0        # a backup path is «recurring» when its first and last line are at least this far apart

_EVENT = re.compile(r"\bevent=([a-z0-9_]+)")

_hits: dict[str, list[float]] = {}
_proposed_at: dict[str, float] = {}
_samples: dict[str, str] = {}
_first_seen: dict[str, float] = {}
_kinds: dict[str, str] = {}
_started_at = 0.0            # 0 = not started (tests, one manual cycle): no grace
_pause_writer = None         # callable(area, at) set by load_pauses(); None = memory only
_lock = threading.Lock()


def mark_started(at: float | None = None) -> None:
    global _started_at
    _started_at = time.time() if at is None else at


def in_startup(at: float | None = None) -> bool:
    """Whether an event of that moment belongs to the start of the system (or to before it)."""
    return bool(_started_at) and (time.time() if at is None else at) < _started_at + STARTUP_GRACE


def _pause_row(area: str, at: float) -> dict:
    iso = datetime.fromtimestamp(at, timezone.utc).isoformat()
    return {"kind": "forge_pause", "id": hashlib.sha1(area.encode()).hexdigest()[:32], "at": iso,
            "data": {"area": area, "at": at}, "updated_at": datetime.now(timezone.utc).isoformat(), "deleted": False}


def load_pauses(route) -> bool:
    """Read the pauses between proposals from Archive and keep them written there. ``route`` = ``hub_client.route``.
    False = Archive did not answer (the caller tries again)."""
    global _pause_writer
    since = datetime.fromtimestamp(time.time() - max(60, cfg.get_int(cfg.FORGE_COOLDOWN, 0)), timezone.utc).isoformat()
    ok, res = route("archive", _STORE, "GET", query={"kind": "forge_pause", "at_from": since})
    if not ok or not isinstance(res, dict):
        return False
    with _lock:
        for row in res.get("rows") or []:
            data = row.get("data") or {}
            if data.get("area"):
                _proposed_at[data["area"]] = max(_proposed_at.get(data["area"], 0.0), float(data.get("at") or 0))

    def write(rows: list[dict]) -> None:
        done, error = route("archive", _STORE, "PUT", {"rows": rows})
        if not done:
            logger.warning("[🔄] event=argus_forge_pause_not_saved error=%s fallback=memory", str(error)[:200])
    _pause_writer = write
    return True


def _save_pauses(areas: list[str], at: float) -> None:
    if _pause_writer is not None and areas:
        _pause_writer([_pause_row(a, at) for a in areas])


def signature(service: str, message: str) -> str:
    """Stable fingerprint: numbers, ids and quoted values stripped."""
    lines = [ln.strip() for ln in str(message or "").splitlines() if ln.strip()]
    # Prefer the exception line of a traceback (last line), else the first line.
    key_line = lines[-1] if any("Traceback" in ln for ln in lines) else (lines[0] if lines else "")
    norm = _VOLATILE.sub("#", key_line)[:300]
    return hashlib.sha1(f"{service}|{norm}".encode()).hexdigest()[:16]


def kind_of(level: str, message: str) -> str:
    """``error`` (ERROR/CRITICAL), ``fallback`` (a recovery path ``[🔄]`` at any level), else "" (not watched)."""
    if str(level).upper() in _LEVELS:
        return "error"
    return "fallback" if FALLBACK_MARK in str(message or "") else ""


def observe(service: str, level: str, message: str, at: float | None = None) -> str | None:
    """Record an error or fallback event that happened ``at`` (epoch, default now).  Returns the signature when a
    proposal is due."""
    kind = kind_of(level, message)
    if not cfg.get_bool(cfg.FORGE_ENABLED) or not kind or service in {"hephaestus", "argus"}:
        return None
    now = time.time() if at is None else at
    if in_startup(now):
        return None
    sig = signature(service, message)
    window = cfg.get_int(cfg.FORGE_WINDOW, 1)
    threshold = cfg.get_int(cfg.FORGE_THRESHOLD, 1)
    cooldown = cfg.get_int(cfg.FORGE_COOLDOWN, 0)
    with _lock:
        hits = [t for t in _hits.get(sig, []) if now - t < window] + [now]
        _hits[sig] = hits
        _samples[sig] = str(message)[:3000]
        _kinds[sig] = kind
        if len(hits) == 1:
            _first_seen[sig] = now
        # One proposal per service and kind per cooldown: different log lines of the same trouble (2026-11-28: three
        # «keeps using the backup path» proposals for the assistant at the same minute) become one task.
        # The same event in several services has one cause (a shared part, a service that was not ready): one task too.
        areas = [sig, f"{service}|{kind}", *([f"*|{e[1]}"] if (e := _EVENT.search(str(message))) else [])]
        if len(hits) < threshold or (kind == "fallback" and hits[-1] - hits[0] < FALLBACK_SPAN):
            return None
        if now - max(_proposed_at.get(a, 0) for a in areas) < cooldown:
            return None
        for a in areas:
            _proposed_at[a] = now
    return sig


def _key_line(message: str) -> str:
    lines = [ln.strip() for ln in str(message or "").splitlines() if ln.strip()]
    return (lines[-1] if any("Traceback" in ln for ln in lines) else (lines[0] if lines else ""))[:400]


def title_for(service: str, kind: str, sample: str) -> str:
    """A short title for the owner, in his language: what keeps going wrong, in plain words. One model call (the
    model writes it from the redacted log line); a plain sentence when the model does not answer."""
    from hestia_common.areas import module_label
    from hestia_common.i18n import t as tr
    area = tr(module_label(service))
    from core import oracle_client
    from hestia_common import i18n, identity
    prompt = ("Title for the owner of the assistant, max 12 words: what keeps going wrong. Plain words, no code, "
              f"no module or file names, no quotes. A neutral sentence, not a message to him. Write in {identity.LANGUAGES.get(i18n.current(), 'English')}. "
              + ("It is a backup path used again and again: the normal way stopped working. " if kind == "fallback" else "")
              + f"Area: {area}. Log line: {_key_line(sample)}")
    try:
        text = oracle_client.analyze(prompt)
    except Exception as exc:
        logger.warning("[🔄] event=argus_forge_title_failed service=%s error=%s", service, exc)
        text = ""
    text = " ".join(str(text or "").split()).strip(" \"'«»*#")
    if 6 <= len(text) <= 140:
        return text
    return tr("«{0}» keeps using its backup way", area) if kind == "fallback" else tr("Something keeps going wrong in «{0}»", area)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds") if ts else ""


def propose(hub_api_url: str, service: str, sig: str) -> bool:
    """Hand the fix to Forge. Runs off the monitor loop (one short model call for the title)."""
    from hestia_common.areas import module_label
    with _lock:
        sample = _samples.get(sig, "")
        hits = list(_hits.get(sig, []))
        kind = _kinds.get(sig, "error")
        first = _first_seen.get(sig, hits[0] if hits else 0.0)
    count = len(hits)
    minutes = cfg.get_int(cfg.FORGE_WINDOW, 1) // 60
    clean = redact(sample)
    if kind == "fallback":
        request = (f"A fallback path ([🔄]) keeps running in service '{service}' (seen {count}x in {minutes} min): the "
                   "main path stopped working, probably because something it depends on changed (a provider's answer, "
                   "an API, a model). Find why the main path broke, fix it so the fallback is the exception again, "
                   "add a regression test.")
    else:
        request = (f"Fix recurring error in service '{service}' (seen {count}x in {minutes} min). "
                   "Find root cause, fix, add regression test.")
    body = {
        "request": request,
        "title": title_for(service, kind, clean),
        "origin": {"kind": f"recurring_{kind}", "service": service, "area": module_label(service), "count": count,
                   "window_minutes": minutes, "first_seen": _iso(first), "last_seen": _iso(hits[-1] if hits else 0.0),
                   "line": _key_line(clean)[:300], "sample": clean[:1500], "signature": sig},
        "services": [service],
        "source": "argus",
        "requested_by": "argus.monitor",
        # No auto_start: Forge applies the user's permission mode.
        # Logs leave for a model (Forge engine): secrets and personal data out first (Cindy 19).
        "context": f"signature={sig}\nlog:\n{clean}",
    }
    try:
        resp = requests.post(
            f"{hub_api_url.rstrip('/')}/route/hephaestus/api/hephaestus/forge/tasks",
            json={"method": "POST", "headers": {}, "query": {}, "body": body, "timeout_seconds": 10},
            timeout=12)
        status = int((resp.json() or {}).get("status_code", 500)) if resp.ok else resp.status_code
        ok = status < 400
    except Exception as exc:
        logger.warning("[🔄] event=argus_forge_proposal_failed service=%s sig=%s error=%s", service, sig, exc)
        ok = False
    if not ok:
        with _lock:
            at = _proposed_at.get(sig)
            for a in [k for k, v in _proposed_at.items() if v == at]:      # the service and the event too: retry on next occurrence
                _proposed_at.pop(a, None)
    else:
        with _lock:
            at = _proposed_at.get(sig, 0.0)
            areas = [k for k, v in _proposed_at.items() if v == at]
        _save_pauses(areas, at)
    logger.info("event=argus_forge_proposal service=%s sig=%s ok=%s", service, sig, ok)
    return ok
