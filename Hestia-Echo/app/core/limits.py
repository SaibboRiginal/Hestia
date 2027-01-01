"""How far each cloud voice service may be used, set by the owner on the service itself, never on a model or a voice
(dossier ``docs/work/2026-12-31-service-limits``, the same idea of Oracle's ``service_rules``).

What can be known, said as it is on the page:

- a service that tells its requests of the day at every answer (Groq's headers): requests a day, per model;
- a service that tells its credit (ElevenLabs): characters of its billing month, what is used elsewhere included;
- the others: minutes listened and characters read this month, counted here from the usage rows.

An engine of the house has no limit. Not knowing a number never stops a service: its own «no» still does.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime
from typing import Any, Callable
from urllib.parse import urlsplit

import requests

from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_echo.limits")

LIMITS_KEY = "echo.service_limits"
LOCAL_TYPES = ("whisper_local", "piper", "kokoro", "wyoming")
TOLD_SEC = 600          # how long the credit told by a service is trusted (what is read here meanwhile is added)
RETRY_SEC = 60          # the rows of the month could not be read: when to try again
MOST = 100_000_000


def seconds_of(text: str) -> float:
    """``2m59.5s`` · ``7.66s`` · ``120ms`` → seconds."""
    units = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}
    return sum(float(n) * units[u] for n, u in re.findall(r"([\d.]+)(ms|[dhms])", str(text or "")))


def _is_host(url: str, domain: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == domain or host.endswith("." + domain)


def _month(now: float) -> tuple[float, float]:
    """Start of this month and of the next one, in the time of the house."""
    day = datetime.fromtimestamp(now).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    after = day.replace(year=day.year + 1, month=1) if day.month == 12 else day.replace(month=day.month + 1)
    return day.timestamp(), after.timestamp()


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at).astimezone().isoformat(timespec="minutes") if at else ""


class Limits:
    def __init__(self, get: Callable[[str, Any], Any], usage: Callable[[int], list[dict]]):
        self.get = get
        self._usage = usage                                      # rows of the last N days, newest first (Keep.usage)
        self._lock = threading.RLock()
        self._requests: dict[tuple[str, str], dict] = {}         # (service, model) → {"max", "left", "resets_at"}
        self._credit: dict[str, dict] = {}                       # service → {"at", "used", "max", "resets_at"} ({} = not told)
        self._month_of: float = 0.0
        self._counted: dict[str, dict[str, float]] = {}          # service → {"minutes", "characters"} of this month
        self._retry_at = 0.0

    # ── the rules ────────────────────────────────────────────────────────────
    def rules(self, service: str) -> dict[str, float]:
        value = self.get(LIMITS_KEY, None)
        row = value.get(service) if isinstance(value, dict) else None
        return {str(k): float(v) for k, v in (row if isinstance(row, dict) else {}).items()
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}

    def changed(self, service: str, limits: dict, allowed: set[str]) -> dict:
        """The whole setting with the limits of one service changed (none, empty or 0 = no limit). ``ValueError`` in words."""
        now = self.rules(service)
        for key, number in limits.items():
            if key not in allowed:
                raise ValueError(tr("This service does not have this limit."))
            if number in (None, "", 0):
                now.pop(key, None)
                continue
            try:
                number = float(number)
            except (TypeError, ValueError):
                raise ValueError(tr("The limit is a number."))
            if not 0 < number <= MOST:
                raise ValueError(tr("The limit is a number."))
            now[key] = number
        value = self.get(LIMITS_KEY, None)
        out = {**(value if isinstance(value, dict) else {}), service: now}
        return {k: v for k, v in out.items() if v}

    # ── what the services say, and what is counted here ──────────────────────
    def note_headers(self, service: str, model: str, headers: Any) -> None:
        """A service that tells the requests of the day left at every answer (only Groq means the day with these names)."""
        try:
            most, left = int(headers["x-ratelimit-limit-requests"]), int(headers["x-ratelimit-remaining-requests"])
        except (KeyError, TypeError, ValueError):
            return
        with self._lock:
            self._requests[(service, model)] = {
                "max": most, "left": left, "resets_at": time.time() + seconds_of(headers.get("x-ratelimit-reset-requests"))}

    def note_use(self, service: str, *, seconds: float = 0.0, chars: int = 0) -> None:
        """One answer more, between two readings."""
        with self._lock:
            if self._month_of == _month(time.time())[0]:
                row = self._counted.setdefault(service, {"minutes": 0.0, "characters": 0.0})
                row["minutes"] += seconds / 60
                row["characters"] += chars
            told = self._credit.get(service)
            if told and told.get("max"):
                told["used"] += chars

    def _month_use(self, service: str) -> dict[str, float] | None:
        """Minutes and characters of this month (None = the rows cannot be read now)."""
        start, _ = _month(time.time())
        with self._lock:
            if self._month_of != start:
                if time.time() < self._retry_at:
                    return None
                try:
                    rows = self._usage(32)
                except Exception as exc:  # noqa: BLE001 - the archive being down never stops a voice
                    self._retry_at = time.time() + RETRY_SEC
                    logger.warning("[🔄] event=voice_month_unread error=%s retry_in_s=%d", str(exc)[:160], RETRY_SEC)
                    return None
                counted: dict[str, dict[str, float]] = {}
                for r in rows:
                    try:
                        if not r.get("ok") or datetime.fromisoformat(str(r.get("at"))).timestamp() < start:
                            continue
                    except ValueError:
                        continue
                    row = counted.setdefault(str(r.get("provider")), {"minutes": 0.0, "characters": 0.0})
                    row["minutes"] += float(r.get("seconds") or 0) / 60
                    row["characters"] += float(r.get("chars") or 0)
                self._counted, self._month_of = counted, start
            return dict(self._counted.get(service) or {"minutes": 0.0, "characters": 0.0})

    def _credit_of(self, provider: dict) -> dict:
        """The credit an ElevenLabs account tells ({} = its key may not read it, or it does not answer)."""
        name = provider["name"]
        with self._lock:
            told = self._credit.get(name)
        if told and time.time() - told["at"] < TOLD_SEC and not 0 < told.get("resets_at", 0) < time.time():
            return told if told.get("max") else {}
        out: dict[str, Any] = {"at": time.time()}
        try:
            from .standards import STANDARDS
            resp = requests.get(f"{STANDARDS['elevenlabs'].url(provider)}/user/subscription",
                                headers={"xi-api-key": provider["key"]}, timeout=4)
            resp.raise_for_status()
            data = resp.json()
            out.update(used=float(data["character_count"]), max=float(data["character_limit"]),
                       resets_at=float(data.get("next_character_count_reset_unix") or 0))
        except Exception as exc:  # noqa: BLE001 - not known: the characters are counted here
            logger.info("[🔄] event=voice_credit_unread provider=%s error=%s fallback=counted_here", name, type(exc).__name__)
        with self._lock:
            self._credit[name] = out
        return out if out.get("max") else {}

    def forget(self, service: str) -> None:
        """A new key is another account."""
        with self._lock:
            self._credit.pop(service, None)
            for key in [k for k in self._requests if k[0] == service]:
                del self._requests[key]

    # ── the limits of a service ──────────────────────────────────────────────
    @staticmethod
    def has(provider: dict) -> bool:
        """A service of the cloud with its key; an engine of the house has no limit."""
        from .voice_setup import is_home
        if provider["type"] in LOCAL_TYPES or not provider.get("key"):
            return False
        return not (provider.get("url") and is_home(provider["url"]))

    def _windows(self, provider: dict, models: list[str], directions: set[str]) -> list[dict]:
        name = provider["name"]
        if provider["type"] == "openai" and _is_host(provider.get("url") or "", "groq.com"):
            out = []
            for m in models:
                with self._lock:
                    told = self._requests.get((name, m))
                fresh = told and told["resets_at"] > time.time()
                out.append({"id": f"requests:{m}", "model": m, "unit": "requests", "max": told["max"] if told else None,
                            "used": (told["max"] - told["left"]) if fresh else 0 if told else None,
                            "resets_at": told["resets_at"] if fresh else 0.0})
            return out
        if provider["type"] == "elevenlabs":
            told = self._credit_of(provider)
            if told:
                return [{"id": "characters", "unit": "characters", "used": told["used"], "max": told["max"],
                         "resets_at": told["resets_at"]}]
        use, end = self._month_use(name), _month(time.time())[1]
        return [{"id": k, "unit": k, "used": use[k] if use else None, "max": None, "resets_at": end}
                for k, d in (("minutes", "listen"), ("characters", "voice")) if d in directions]

    def view(self, provider: dict, models: list[str], directions: set[str]) -> dict:
        """What the page shows in the settings of the service ({} = nothing to limit)."""
        if not self.has(provider):
            return {}
        limits, rows = self.rules(provider["name"]), self._windows(provider, models, directions)
        told = any(w["max"] for w in rows)
        names = {"minutes": tr("Minutes listened this month"), "characters": tr("Characters read this month")}
        note = tr("Told by the service: it counts what you use elsewhere too.") if told else \
            tr("Told by the service at every answer.") if any("model" in w for w in rows) else \
            tr("Counted here: the service does not say how much is left. What you use elsewhere with the same key is not counted.")
        if provider["type"] == "elevenlabs" and not told:
            note = tr("Counted here: this key may not read the credit. Give it the permission «User: read» on ElevenLabs to see it.")
        return {"note": note, "windows": [{
            "id": w["id"], "unit": w["unit"], "label": names.get(w["id"]) or tr("{0}, requests a day", w["model"]),
            "used": w["used"], "max": w["max"], "limit": limits.get(w["id"]), "resets_at": _iso(w["resets_at"])} for w in rows]}

    def reached(self, provider: dict, model: str, direction: str) -> float:
        """When a service stopped by the owner's limit is back (0 = it can be used)."""
        limits = self.rules(provider["name"])
        if not limits or not self.has(provider):
            return 0.0
        for w in self._windows(provider, [model], {direction}):
            top = limits.get(w["id"])
            if top and w["used"] is not None and w["used"] >= top:
                return w["resets_at"] or time.time() + TOLD_SEC
        return 0.0
