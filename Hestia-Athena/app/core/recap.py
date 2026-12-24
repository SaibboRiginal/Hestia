"""Daily recap — collect every module's piece, have Oracle write it, Hermes deliver it.

Dossier ``docs/work/2026-10-20-daily-recap``. Independent from the thinking loop: the recap runs when its
agenda job fires (``athena.recap.evening`` by default, or a «Recap» template the user adds), when the user asks
in chat (tool ``recap_today``) or from the quick action.

- pieces: every Hub service with ``capabilities.recap_endpoint`` (Athena's own included, called through Hub
  like the others), in parallel, each within ``athena.recap.piece_timeout_seconds``; a failing one is skipped;
- text: Oracle ``/api/llm/generate`` use case ``athena.recap``; model unavailable → the same pieces as a plain
  list (the recap is never lost);
- nothing to say → no message (``event=recap_empty``); proposals for quiet days belong elsewhere;
- delivery: Hermes event, ``replaces: athena.recap`` (only the latest stays live), link to the «Recap» page;
- history: Archive, domain ``recap`` (one row per day and moment).
"""
from __future__ import annotations

import html
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

import requests

from .learning import StoreDown
from .athena_settings import RECAP_MAX_CHARS, RECAP_PIECE_TIMEOUT, RECAP_STYLE, get_float, get_int, settings
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.i18n import month_name, weekday_name

logger = logging.getLogger("hestia_athena")

USE_CASE = "athena.recap"
ARCHIVE_DOMAIN = "recap"
REPLACES_KEY = "athena.recap"
JOB_EVENING = "athena.recap.evening"
RETRY_AFTER = (30, 60, 120, 300, 600)     # seconds between the tries of a recap nobody took
MOMENTS = ("evening", "morning")
# Evening by default (Marko 2026-10-20): 21:30, free to move 20:00–23:30 around his own events (Chronos flex).
EVENING_AT = "21:30"
EVENING_FLEX = {"earliest": "20:00", "latest": "23:30"}

_TAG = re.compile(r"</?(?!b>|/b>|i>|/i>)[a-zA-Z][^>]*>")


def day_label(d: date, lang: str | None = None) -> str:
    """«Wednesday 21 Oct» in the owner's language (``lang="en"`` for the hidden prompt)."""
    return f"{weekday_name(d.weekday(), lang)} {d.day} {month_name(d.month, lang)[:3].lower()}"


def moment_days(moment: str, day: date | None = None, *, today: date | None = None) -> tuple[date, date]:
    """``evening``: the day that ends (today) + tomorrow. ``morning``: yesterday + today."""
    base = today or datetime.now().date()
    if moment == "morning":
        d = day or base - timedelta(days=1)
    else:
        d = day or base
    return d, d + timedelta(days=1)


def piece_actions(pieces: list[dict], limit: int = 3) -> list[dict]:
    """Buttons the modules ask for under the recap (``piece(..., actions=)``), ids made unique per module."""
    out: list[dict] = []
    for p in pieces:
        for i, a in enumerate(p.get("actions") or []):
            if isinstance(a, dict) and a.get("label"):
                out.append({**a, "id": f"{str(p.get('module') or 'm')[:12]}{i}"})
    return out[:limit]


def has_content(pieces: list[dict]) -> bool:
    return any(p.get("done") or p.get("missed") or p.get("next") or p.get("handled") or p.get("note") for p in pieces)


def _lines(rows: list[dict] | None) -> list[str]:
    return [str(r.get("text") or "").strip() for r in rows or [] if str(r.get("text") or "").strip()]


def template_text(pieces: list[dict], moment: str, day: date, nxt: date) -> str:
    """Deterministic recap (Oracle unavailable): the pieces as a short HTML list, Telegram-safe."""
    head = tr("How today went") if moment == "evening" else tr("Yesterday, {0}", day_label(day))
    out = [f"<b>{head}</b>"]
    upcoming: list[str] = []
    for p in pieces:
        title = html.escape(str(p.get("title") or ""))
        rows = [f"✓ {html.escape(t)}" for t in _lines(p.get("done")) + _lines(p.get("handled"))]
        rows += [f"✗ {html.escape(t)}" for t in _lines(p.get("missed"))]
        if p.get("note"):
            rows.append(html.escape(str(p["note"])))
        if rows:
            out.append(f"{p.get('emoji') or '•'} <b>{title}</b>\n" + "\n".join(rows))
        nxt_rows = _lines(p.get("next"))
        if nxt_rows:
            upcoming.append(f"{title}: " + "; ".join(html.escape(t) for t in nxt_rows))
    if upcoming:
        label = tr("Tomorrow") if moment == "evening" else tr("Today")
        out.append(f"<b>{label}, {day_label(nxt)}</b>\n" + "\n".join(f"• {u}" for u in upcoming))
    return "\n\n".join(out)


def build_prompt(pieces: list[dict], moment: str, day: date, nxt: date, style: str, max_chars: int) -> str:
    """Caveman prompt: facts as compact lines, rules short. Every token is paid each call."""
    facts: list[str] = []
    for p in pieces:
        title = str(p.get("title") or p.get("module") or "")
        for key, tag in (("done", "done"), ("handled", "done by you, the assistant"), ("missed", "failed"), ("next", "next")):
            for t in _lines(p.get(key)):
                facts.append(f"[{title}|{tag}] {t}")
        if p.get("note"):
            facts.append(f"[{title}|note] {p['note']}")
    when = (f"today={day_label(day, 'en')} tomorrow={day_label(nxt, 'en')}" if moment == "evening"
            else f"yesterday={day_label(day, 'en')} today={day_label(nxt, 'en')}")
    tone = ("friendly, warm, one short opening sentence" if style == "friendly"
            else "dry, facts only, no courtesy phrases")
    return (
        f"Write the owner the {'evening' if moment == 'evening' else 'morning'} recap.\n{when}\nParts: 1) how it went ({'today' if moment == 'evening' else 'yesterday'}): done/skipped by area; 2) {'tomorrow' if moment == 'evening' else 'today'}: what is planned, in time order.\nTone: {tone}. Max {max_chars} characters. Format: HTML, only <b> for small titles, no Markdown, one emoji at most per title. Nothing beyond the facts. Never name programs or modules.\nFACTS:\n" + "\n".join(facts)
    )


def clean_text(text: str, max_chars: int) -> str:
    """Model output → Telegram HTML within the cap (only <b>/<i> kept, markdown bold turned into <b>)."""
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", str(text or "").strip())
    text = _TAG.sub("", text).strip()
    if len(text) > max_chars:
        cut = text[:max_chars].rsplit("\n", 1)[0].rstrip()
        text = cut if len(cut) > max_chars // 2 else text[:max_chars].rstrip() + "…"
    return text


class RecapComposer:
    """Collect → write → deliver → store. One recap at a time."""

    def __init__(self, hub_api_url: str, *, session: Any = None, now: Callable[[], datetime] | None = None):
        self.hub = hub_api_url.rstrip("/")
        self._http = session or requests.Session()
        self._now = now or datetime.now
        self._lock = threading.Lock()
        self._compose_lock = threading.Lock()
        self._recent: list[dict] = []

    # ── Hub helpers ───────────────────────────────────────────────────────────
    def _route(self, service: str, method: str, path: str, *, query: dict | None = None,
               body: dict | None = None, timeout: float = 8.0) -> tuple[int, Any]:
        resp = self._http.post(f"{self.hub}/route/{service}/{path.lstrip('/')}",
                               json={"method": method, "headers": {}, "query": query or {}, "body": body or {},
                                     "timeout_seconds": timeout}, timeout=timeout + 4)
        resp.raise_for_status()
        env = resp.json() if resp.content else {}
        return int((env or {}).get("status_code", 500)), (env or {}).get("payload")

    def sources(self, capability: str = "recap_endpoint") -> list[tuple[str, str]]:
        """``(service, path)`` of every registered service that declares ``capability``."""
        resp = self._http.get(f"{self.hub}/registry/services", timeout=6)
        resp.raise_for_status()
        services = (resp.json() or {}).get("services") or []
        out: list[tuple[str, str]] = []
        for svc in services if isinstance(services, list) else []:
            name = str((svc or {}).get("name") or "").strip()
            path = str(((svc or {}).get("capabilities") or {}).get(capability) or "").strip()
            if name and path and str((svc or {}).get("status") or "online").lower() != "offline":
                out.append((name, path))
        return sorted(set(out))

    # ── 1. collect ────────────────────────────────────────────────────────────
    def collect(self, day: date, nxt: date) -> list[dict]:
        try:
            sources = self.sources()
        except Exception as exc:
            logger.warning("[🔄] event=recap_discovery_failed error=%s fallback=no_pieces", exc)
            return []
        timeout = get_float(RECAP_PIECE_TIMEOUT)
        query = {"day": day.isoformat(), "next": nxt.isoformat()}

        def one(src: tuple[str, str]) -> dict | None:
            service, path = src
            try:
                status, payload = self._route(service, "GET", path, query=query, timeout=timeout)
            except Exception as exc:
                logger.warning("[🔄] event=recap_piece_failed module=%s error=%s fallback=skip", service, exc)
                return None
            if status >= 400 or not isinstance(payload, dict):
                logger.warning("[🔄] event=recap_piece_failed module=%s status=%s fallback=skip", service, status)
                return None
            if payload.get("empty") and not payload.get("actions"):
                return None
            return {**payload, "module": payload.get("module") or service}

        if not sources:
            return []
        with ThreadPoolExecutor(max_workers=min(8, len(sources))) as pool:
            pieces = [p for p in pool.map(one, sources) if p]
        pieces.sort(key=lambda p: (int(p.get("order") or 500), str(p.get("title") or "")))
        logger.info("event=recap_pieces_collected sources=%d pieces=%d", len(sources), len(pieces))
        return pieces

    # ── 2. write ──────────────────────────────────────────────────────────────
    def write(self, pieces: list[dict], moment: str, day: date, nxt: date) -> tuple[str, bool]:
        """→ (text, fallback_used)."""
        max_chars = get_int(RECAP_MAX_CHARS)
        style = str(settings.get(RECAP_STYLE) or "friendly")
        prompt = build_prompt(pieces, moment, day, nxt, style, max_chars)
        try:
            status, payload = self._route("oracle", "POST", "api/llm/generate",
                                          body={"prompt": prompt, "use_case": USE_CASE, "voice": True},
                                          timeout=90)
            text = ""
            if status < 400:
                text = str((payload or {}).get("response") or (payload or {}).get("text") or "") \
                    if isinstance(payload, dict) else str(payload or "")
            text = clean_text(text, max_chars)
            if text:
                return text, False
            logger.warning("[🔄] event=recap_fallback_template reason=oracle_status_%s", status)
        except Exception as exc:
            logger.warning("[🔄] event=recap_fallback_template reason=oracle_error error=%s", exc)
        return clean_text(template_text(pieces, moment, day, nxt), max(max_chars, 1500)), True

    # ── 3. deliver + store ────────────────────────────────────────────────────
    def deliver(self, text: str, moment: str, day: date, actions: list[dict] | None = None) -> bool:
        title = tr("Evening recap") if moment == "evening" else tr("Morning recap")
        event = {"event_type": "service.action_required", "domain": "system",
                 "entity_id": f"athena-recap-{day.isoformat()}-{moment}",
                 "payload": {"kind": "athena.recap", "service": "athena", "source": "athena", "domain": "recap",
                             "_source": "athena", "_title": title, "_message": text, "level": "info",
                             "target": "owner", "replaces": REPLACES_KEY, "emoji": "🌙" if moment == "evening" else "☀️",
                             "icon": "note", "tone": "info", "_actions": list(actions or []),
                             "_link": {"module": "athena", "page": "recap"}}}
        try:
            status, payload = self._route("hermes", "POST", "api/events/ingest", body=event, timeout=10)
            if status >= 400:
                logger.warning("[🔄] event=recap_delivery_failed status=%s body=%s", status, str(payload)[:200])
                return False
            return True
        except Exception as exc:
            logger.warning("[🔄] event=recap_delivery_failed error=%s", exc)
            return False

    def _deliver_later(self, text: str, moment: str, day: date, actions: list[dict]) -> bool:
        for wait in RETRY_AFTER:
            time.sleep(wait)
            if self.deliver(text, moment, day, actions):
                logger.info("event=recap_delivered_late day=%s moment=%s", day, moment)
                return True
        return False

    def store(self, record: dict) -> None:
        with self._lock:
            self._recent = [r for r in self._recent if r.get("id") != record["id"]]
            self._recent.insert(0, record)
            del self._recent[60:]
        try:
            self._route("archive", "POST", "api/entities",
                        body={"domain": ARCHIVE_DOMAIN, "entity_id": record["id"], "status": "active",
                              "payload": {"type": "athena_recap", "source": "athena", **record}}, timeout=6)
        except Exception as exc:
            logger.warning("[🔄] event=recap_archive_failed id=%s error=%s fallback=memory_only", record["id"], exc)

    def history(self, limit: int = 20) -> list[dict]:
        limit = max(1, min(int(limit or 20), 100))
        try:
            status, rows = self._route("archive", "GET", "api/entities/records",
                                       query={"domain": ARCHIVE_DOMAIN, "limit": limit,
                                              "include_embedding": "false"}, timeout=6)
            if status < 400 and isinstance(rows, list):
                out = [r.get("payload") for r in rows if isinstance((r or {}).get("payload"), dict)]
                out = [{k: v for k, v in r.items() if k not in {"type", "source"}} for r in out]
                return sorted(out, key=lambda r: str(r.get("created_at") or ""), reverse=True)[:limit]
        except Exception as exc:
            logger.warning("[🔄] event=recap_history_failed error=%s fallback=memory", exc)
        with self._lock:
            if not self._recent:        # nothing kept here either: an empty list would say «never sent one»
                raise StoreDown("recaps")
            return list(self._recent[:limit])

    # ── all together ──────────────────────────────────────────────────────────
    def compose(self, *, moment: str = "evening", day: str | None = None, deliver: bool = True,
                trigger: str = "manual") -> dict[str, Any]:
        moment = moment if moment in MOMENTS else "evening"
        today = self._now().date()
        d, n = moment_days(moment, date.fromisoformat(day) if day else None, today=today)
        with self._compose_lock:
            return self._compose(moment, d, n, deliver, trigger)

    def _compose(self, moment: str, d: date, n: date, deliver: bool, trigger: str) -> dict[str, Any]:
        pieces = self.collect(d, n)
        base = {"id": f"athena-recap-{d.isoformat()}-{moment}", "day": d.isoformat(), "next": n.isoformat(),
                "moment": moment, "trigger": trigger, "pieces": [p for p in pieces if not p.get("empty")],
                "created_at": datetime.now(timezone.utc).isoformat()}
        if not has_content(pieces):
            logger.info("event=recap_empty day=%s moment=%s trigger=%s", d, moment, trigger)
            return {**base, "status": "empty", "text": "", "delivered": False, "fallback": False}
        text, fallback = self.write(pieces, moment, d, n)
        delivered = self.deliver(text, moment, d, piece_actions(pieces)) if deliver else False
        if deliver and not delivered:       # the messenger is away: the recap still arrives, a little later
            threading.Thread(target=self._deliver_later, args=(text, moment, d, piece_actions(pieces)),
                             name="athena-recap-retry", daemon=True).start()
        record = {**base, "status": "ok", "text": text, "delivered": delivered, "fallback": fallback}
        if deliver:   # a chat request is an answer, not a recap of the day: not stored, not delivered
            self.store(record)
        logger.info("event=recap_composed day=%s moment=%s pieces=%d chars=%d fallback=%s delivered=%s trigger=%s",
                    d, moment, len(pieces), len(text), fallback, delivered, trigger)
        return record
