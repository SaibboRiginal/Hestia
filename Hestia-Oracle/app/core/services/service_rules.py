"""The owner's rules for each connected service (dossier ``docs/work/2026-12-31-service-limits``).

A rule belongs to the service, never to one model or one program (setting ``oracle.service_rules``):
``{service: {"limits": {window: number}, "busy": "next" | "wait" | "force"}}``.

- **limits**: «use it up to here», before the provider says no. Which windows exist depends on what can be known:
  ``five_hour`` / ``week`` (percent) are read from the Claude program at every answer, so they count what the owner uses
  elsewhere too; ``day`` (requests, per model: ``day:<model>``) and ``month`` (dollars) are counted from the calls
  Oracle keeps in Archive (Groq tells its own day in the headers of its answers).
- **busy**: a program for local models whose graphics card is held by another program. Atlas, on that computer, tells who
  holds it (``/api/graphics``); the name is the one of that moment, none is written here. Background work never forces.

``block(service, model)`` is asked by ``llm_chains.usable``, the one place that says which models of a list can answer now:
a service at its limit is skipped like one out of quota and comes back by itself.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_oracle.service_rules")

BUSY = ("next", "wait", "force")
CLAUDE_WINDOWS = {"five_hour": "five_hour", "week": "seven_day"}    # ours → the program's name
LOOK_SEC = 15           # how long what Atlas said about a card is trusted
UNKNOWN_SEC = 60        # …and how long to leave alone an Atlas that did not answer
TAKEN = 0.15            # a program holding this much of the card is using it for real (the desktop holds less)
FORCED_SEC = 600
_SEED_SEC = 60

_lock = threading.RLock()
_claude: dict[str, dict] = {}                       # five_hour / seven_day → {"used": percent, "resets_at": epoch}
_groq: dict[tuple[str, str], dict] = {}             # (service, model) → {"max", "left", "resets_at"}
_calls: dict[tuple[str, str], int] = {}             # calls of today, seeded from Archive
_spent: dict[str, float] = {}                       # dollars of this month per service
_unpriced: dict[str, set[str]] = {}                 # service → models whose price is not known
_since: dict[str, float] = {"day": 0.0, "month": 0.0}
_seed_at = 0.0
_cards: dict[str, tuple[float, dict]] = {}          # service → (when, what Atlas said)
_forced: dict[str, float] = {}
_balance: dict[str, tuple[float, str]] = {}


# ── the rules ────────────────────────────────────────────────────────────────

def rules(service: str) -> dict:
    from core.services import oracle_settings
    value = oracle_settings.settings.get(oracle_settings.SERVICE_RULES_KEY)
    row = value.get(service) if isinstance(value, dict) else None
    row = row if isinstance(row, dict) else {}
    limits = {str(k): float(v) for k, v in (row.get("limits") or {}).items() if isinstance(v, (int, float)) and v > 0}
    return {"limits": limits, "busy": row.get("busy") if row.get("busy") in BUSY else "next"}


def save(service: str, limits: Any = None, busy: str | None = None) -> None:
    """Write the rules of one service (a limit of 0 or none = no limit)."""
    from core.services import model_choice, oracle_settings
    from core.services import llm_providers
    if service not in llm_providers.providers():
        raise model_choice.ChoiceError(tr("This service is no longer connected."), 404)
    now = rules(service)
    if limits is not None:
        allowed = {w["id"]: w for w in windows(service)}
        for key, number in dict(limits).items():
            if key not in allowed:
                raise model_choice.ChoiceError(tr("This service does not have this limit."))
            if number in (None, "", 0):
                now["limits"].pop(key, None)
                continue
            try:
                number = float(number)
            except (TypeError, ValueError):
                raise model_choice.ChoiceError(tr("The limit is a number."))
            if not 0 < number <= (100 if allowed[key]["unit"] == "percent" else 1_000_000):
                raise model_choice.ChoiceError(tr("From 1 to 100.") if allowed[key]["unit"] == "percent" else tr("The limit is a number."))
            now["limits"][key] = number
    if busy is not None:
        if busy not in BUSY:
            raise model_choice.ChoiceError(tr("I don't know this choice."))
        now["busy"] = busy
    value = oracle_settings.settings.get(oracle_settings.SERVICE_RULES_KEY)
    model_choice._put(oracle_settings.SERVICE_RULES_KEY, {**(value if isinstance(value, dict) else {}), service: now})
    logger.info("event=service_rules_saved service=%s limits=%d busy=%s", service, len(now["limits"]), now["busy"])


def _kind(service: str) -> str:
    """Which limits can be known: ``subscription`` · ``free`` (requests a day) · ``paid`` (dollars) · ``local`` · ''."""
    from core.services import llm_providers, model_choice
    ptype = llm_providers.type_of(service)
    if ptype == "claude_cli":
        return "subscription"
    if not ptype:
        return ""
    if llm_providers.is_local(service):
        return "local"
    return "free" if ptype == "gemini" or service in model_choice.FREE else "paid"


# ── what the services say ────────────────────────────────────────────────────

def note_claude(output: str) -> None:
    """Read how much of the subscription is used from what the Claude program printed (its ``rate_limit_event``)."""
    if "rate_limit_event" not in (output or ""):
        return
    events: list[Any] = []
    for text in (output, *output.splitlines()):
        if "rate_limit_event" not in text:
            continue
        try:
            data = json.loads(text)
        except ValueError:
            continue
        events = data if isinstance(data, list) else [*events, data]
        if isinstance(data, list):
            break
    for event in events:
        info = event.get("rate_limit_info") if isinstance(event, dict) else None
        for name, row in ((info or {}).get("unifiedWindows") or {}).items():
            try:
                with _lock:
                    _claude[str(name)] = {"used": 100 * float(row["utilization"]), "resets_at": float(row.get("resetsAt") or 0)}
            except (KeyError, TypeError, ValueError):
                continue


def _is_host(url: str, domain: str) -> bool:
    """The address belongs to that domain or to one below it (`my-groq.com` does not)."""
    host = (urlsplit(url).hostname or "").lower()
    return host == domain or host.endswith("." + domain)


def note_headers(service: str, model: str, headers: Any) -> None:
    """Groq tells at every answer how many requests of the day are left."""
    from core.services import llm_providers
    if not _is_host(llm_providers.url(service), "groq.com"):
        return
    try:
        most, left = int(headers["x-ratelimit-limit-requests"]), int(headers["x-ratelimit-remaining-requests"])
        with _lock:
            _groq[(service, model)] = {"max": most, "left": left,
                                       "resets_at": time.time() + _seconds(headers.get("x-ratelimit-reset-requests") or "")}
    except (KeyError, TypeError, ValueError):
        return


def _seconds(text: str) -> float:
    import re
    return sum(float(n) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400}[u]
               for n, u in re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)", str(text)))


# ── what Oracle counts ───────────────────────────────────────────────────────

def _day_start(now: float) -> float:
    from core.services import llm_limits
    return llm_limits._day_start(now)          # Google's day, midnight Pacific: the one of the free part


def _month_start(now: float) -> float:
    return datetime.fromtimestamp(now).astimezone().replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()


def _month_end(now: float) -> float:
    first = datetime.fromtimestamp(_month_start(now)).astimezone()
    return (first + timedelta(days=32)).replace(day=1).timestamp()


def _roll(now: float) -> None:
    """Under ``_lock``: a new day or month starts from zero."""
    if _since["day"] < _day_start(now):
        _since["day"] = _day_start(now)
        _calls.clear()
    if _since["month"] < _month_start(now):
        _since["month"] = _month_start(now)
        _spent.clear()
        _unpriced.clear()


def note_row(row: dict) -> None:
    """One finished call, as it goes to Archive (``llm_usage.push``)."""
    service, model = str(row.get("provider") or ""), str(row.get("model") or "")
    if not service:
        return
    with _lock:
        _roll(time.time())
        _calls[(service, model)] = _calls.get((service, model), 0) + 1
        _spent[service] = _spent.get(service, 0.0) + float(row.get("cost_usd") or 0)
        if row.get("cost_kind") == "unknown":
            _unpriced.setdefault(service, set()).add(model)


def _seed() -> None:
    """After a restart the counts come back from Archive (in the background; tried again in a minute when it is off)."""
    global _seed_at
    now = time.time()
    with _lock:
        if _seed_at == float("inf") or now < _seed_at:
            return
        _seed_at = now + _SEED_SEC

    def run():
        global _seed_at
        from core.services import llm_usage
        try:
            def rows(start: float) -> list[dict]:
                since = datetime.fromtimestamp(start, timezone.utc).isoformat()
                return (llm_usage.query("summary", {"group": "model", "since": since, "limit": 2000}) or {}).get("rows") or []
            day, month = rows(_day_start(now)), rows(_month_start(now))
        except Exception as exc:
            logger.warning("[🔄] event=service_counts_unread error=%s retry_in_s=%d", str(exc)[:160], _SEED_SEC)
            return
        with _lock:
            _roll(now)
            for r in day:
                key = (str(r.get("provider") or ""), str(r.get("model") or ""))
                _calls[key] = max(_calls.get(key, 0), int(r.get("calls") or 0))
            total: dict[str, float] = {}
            for r in month:
                total[str(r.get("provider") or "")] = total.get(str(r.get("provider") or ""), 0.0) + float(r.get("cost_usd") or 0)
            for name, cost in total.items():
                _spent[name] = max(_spent.get(name, 0.0), cost)
            _seed_at = float("inf")
        logger.info("event=service_counts_read day_rows=%d month_rows=%d", len(day), len(month))
    threading.Thread(target=run, name="service-counts", daemon=True).start()


# ── the graphics card ────────────────────────────────────────────────────────

def _hub():
    from core.services import llm_usage
    return llm_usage._hub()


def _same_computer(host: str, addresses: list[str]) -> bool:
    if host in ("localhost", "127.0.0.1", "host.docker.internal") or host.startswith("hestia_"):
        from core.services import llm_chains      # the Atlas of this home, or the one of a linked computer?
        atlas = next((s for s in llm_chains._registry_services() if "atlas" in (s.get("service_name"), s.get("name"))), {})
        return (urlsplit(str(atlas.get("base_url") or "")).hostname or "") in ("host.docker.internal", "localhost", "127.0.0.1")
    return host.lower() in {str(a).lower() for a in addresses}


def card(service: str) -> dict:
    """What Atlas says of the graphics card this service uses; {} when nobody can tell (then only the time limit on the
    first piece of the answer protects from a card that is full)."""
    from core.services import llm_providers
    if not llm_providers.is_local(service) or llm_providers.type_of(service) == "llamacpp":
        return {}
    now = time.monotonic()
    with _lock:
        when, said = _cards.get(service, (0.0, {}))
        if when and now - when < (LOOK_SEC if said else UNKNOWN_SEC):
            return said
        _cards[service] = (now, said)           # who asks meanwhile gets the last answer
    parts, out = urlsplit(llm_providers.url(service)), {}
    try:
        ok, got = _hub().route_to_service("atlas", "api/graphics", "GET", query={"port": parts.port or 0}, timeout=4)
        if ok and isinstance(got, dict) and got.get("known") and _same_computer(parts.hostname or "", got.get("addresses") or []):
            out = got
    except Exception as exc:
        logger.info("[🔄] event=graphics_unread service=%s error=%s", service, str(exc)[:120])
    with _lock:
        _cards[service] = (time.monotonic(), out)
    return out


def taken_by(service: str) -> str:
    """The program that holds the graphics card of this service now ('' = free, or nobody can tell)."""
    said = card(service)
    if not said.get("engine_found"):
        return ""       # the program for the models is off or not recognised: nobody is accused
    other = next((p for p in said.get("programs") or [] if not p.get("engine")), None)
    return str(other["name"]) if other and other["mb"] >= TAKEN * float(said.get("total_mb") or 1) else ""


def forget_cards() -> None:
    with _lock:
        _cards.clear()


# ── the answer ───────────────────────────────────────────────────────────────

def _windows_now(service: str, model: str = "") -> list[dict]:
    """The windows of a service with what is used now: ``{id, unit, used, max, resets_at, model}`` (used None = not
    known yet)."""
    kind, now = _kind(service), time.time()
    if kind == "subscription":
        out = []
        for ours, theirs in CLAUDE_WINDOWS.items():
            row = _claude.get(theirs)
            fresh = row and (not row["resets_at"] or row["resets_at"] > now)
            out.append({"id": ours, "unit": "percent", "used": None if not row else row["used"] if fresh else 0.0, "max": 100,
                        "resets_at": row["resets_at"] if fresh else 0.0})
        return out
    if kind == "free":
        _seed()
        from core.services import llm_chains, llm_limits
        models = [model] if model else list(dict.fromkeys(
            s["model"] for c in llm_chains.chains().values() for s in c["steps"] if s["provider"] == service))
        out = []
        for m in models:
            told = _groq.get((service, m))
            if told:
                late = told["resets_at"] <= now
                out.append({"id": f"day:{m}", "unit": "requests", "used": 0 if late else told["max"] - told["left"], "max": told["max"],
                            "resets_at": 0.0 if late else told["resets_at"], "model": m})
                continue
            with _lock:
                _roll(now)
                used = _calls.get((service, m), 0)
            out.append({"id": f"day:{m}", "unit": "requests", "used": used, "max": (llm_limits.learned(service, m) or {}).get("day"),
                        "resets_at": _day_start(now) + 86400, "model": m})
        return out
    if kind == "paid":
        _seed()
        with _lock:
            _roll(now)
            return [{"id": "month", "unit": "dollars", "used": round(_spent.get(service, 0.0), 4), "max": None,
                     "resets_at": _month_end(now)}]
    return []


def _owner() -> bool:
    from core.services import llm_bus
    return llm_bus.current() == llm_bus.CHAT


def block(service: str, model: str, uses_card: bool = True) -> dict:
    """Why this service must not answer now by the owner's rules: ``{until, reason: limit | busy, who}``, or {}. Only
    his own message may be forced. *uses_card* false = a small job (the vectors of the memory) that fits anyway."""
    row, now, owner = rules(service), time.time(), _owner()
    if owner and forced(service):
        return {}
    if row["limits"]:
        for w in _windows_now(service, model):
            most = row["limits"].get(w["id"])
            if most and w["used"] is not None and w["used"] >= most and w["resets_at"] > now:
                return {"until": w["resets_at"], "reason": "limit", "who": ""}
    if uses_card and not (owner and row["busy"] == "force"):
        who = taken_by(service)
        if who:
            return {"until": now + LOOK_SEC, "reason": "busy", "who": who}
    return {}


def waits(service: str) -> bool:
    """Whether a busy card stops the list here instead of passing to the next service."""
    return rules(service)["busy"] == "wait"


def force(service: str) -> None:
    """«Use it anyway», said by the owner: for the next minutes his messages use it whatever the rules say."""
    from core.services import llm_chains
    with _lock:
        _forced[service] = time.time() + FORCED_SEC
    llm_chains.wake(service)
    logger.info("event=service_forced service=%s seconds=%d", service, FORCED_SEC)


def forced(service: str) -> bool:
    return _forced.get(service, 0.0) > time.time()


def patient(service: str) -> bool:
    """The owner knows that the card is taken and wants the answer all the same: a slow start is not a fault."""
    return _owner() and (forced(service) or (rules(service)["busy"] == "force" and bool(taken_by(service))))


# ── the window of a service on the page Models ───────────────────────────────

def balance(service: str) -> str:
    """What is left of a prepaid credit, where the service tells it (DeepSeek), read at most every 10 minutes."""
    import requests
    from core.services import llm_providers
    if not _is_host(llm_providers.url(service), "deepseek.com") or not llm_providers.api_key(service):
        return ""
    when, text = _balance.get(service, (0.0, ""))
    if when and time.monotonic() - when < 600:
        return text
    try:
        resp = requests.get("https://api.deepseek.com/user/balance", headers=llm_providers.auth_headers(service), timeout=4)
        resp.raise_for_status()
        text = " + ".join(f"{b['total_balance']} {b['currency']}" for b in resp.json().get("balance_infos") or [])
    except Exception as exc:
        logger.info("[🔄] event=service_balance_unread service=%s error=%s", service, type(exc).__name__)
        text = ""
    _balance[service] = (time.monotonic(), text)
    return text


def windows(service: str) -> list[dict]:
    """The limits that can be set on a service, with the words the page shows."""
    from core.services.model_names import model_label
    limits, out = rules(service)["limits"], []
    names = {"five_hour": tr("5-hour session"), "week": tr("Week"), "month": tr("Spent this month")}
    for w in _windows_now(service):
        label = names.get(w["id"]) or tr("{0}, requests a day", model_label(service, w["model"]))
        out.append({"id": w["id"], "unit": w["unit"], "label": label, "used": w["used"], "max": w["max"], "limit": limits.get(w["id"]),
                    "resets_at": datetime.fromtimestamp(w["resets_at"]).astimezone().isoformat(timespec="minutes") if w["resets_at"] else ""})
    return out


def _note(service: str, kind: str) -> str:
    """Where the numbers come from, said as it is."""
    if kind == "subscription":
        return tr("Told by Claude at every answer: it counts what you use elsewhere too.")
    if kind == "free":
        if any(k[0] == service for k in _groq):
            return tr("Told by the service at every answer.")
        return tr("Counted here: the service does not say how much is left. What you use elsewhere with the same key is not counted.")
    if kind == "paid":
        missing = _unpriced.get(service)
        if missing:
            return tr("I don't know the price of {0}: what it costs is not in the count.", ", ".join(sorted(missing)))
        return tr("Counted here with the prices of the service: its own bill may be a little different.")
    return tr("It is true for any program that uses the graphics card of that computer.")


def view(service: str) -> dict:
    """Everything the page shows about the rules of a service, and its state in a few words."""
    kind = _kind(service)
    if not kind:
        return {}
    out: dict[str, Any] = {"kind": kind, "windows": windows(service), "note": _note(service, kind), "balance": balance(service) if kind == "paid" else ""}
    if kind == "local":
        said = card(service)
        out.update(busy=rules(service)["busy"], card_known=bool(said), taken_by=taken_by(service))
    return out


def paused(service: str, models: list[str]) -> dict:
    """The state of the whole service when none of its models in the lists can answer: ``{kind: busy | limit | quota,
    who, back}`` or {}. A free service that has finished its day is a normal day, not a fault: the page says it in grey."""
    from core.services import llm_chains
    who = taken_by(service)
    if who:
        return {"kind": "busy", "who": who, "back": ""}
    rows = [(block(service, m), llm_chains.exhausted_until(service, m)) for m in models]
    ends = [max(b.get("until", 0.0), until) for b, until in rows]
    if not ends or not all(ends):
        return {}
    return {"kind": "limit" if any(b for b, _ in rows) else "quota", "who": "",
            "back": datetime.fromtimestamp(min(ends)).astimezone().isoformat(timespec="minutes")}


# ── in the chat, when nobody is left ─────────────────────────────────────────

_told_to_wait: dict[str, float] = {}


def wait_in(session: str) -> None:
    """«Answer as soon as it is free»: the same message comes back now, and goes in the queue without a second question."""
    _told_to_wait[session] = time.time() + 60


def asked_to_wait(session: str) -> bool:
    return _told_to_wait.pop(session, 0.0) > time.time()


def question(use_case: str) -> dict | None:
    """When every service of the list is stopped and at least one only by the owner's rules: what to ask him, naming the
    service and the program of this moment. None = nothing he can lift."""
    from core.services import llm_chains, llm_providers, model_choice
    from core.services.model_names import provider_label
    steps = [s for s in llm_chains.chain_steps(use_case) if llm_providers.available(s["provider"], s["model"])[0]]
    if not steps:
        return None
    for step in steps:
        why = block(step["provider"], step["model"])
        if not why or llm_chains.out_of_quota(step["provider"], step["model"]):
            continue          # what the provider itself refuses cannot be forced
        ok, _ = model_choice.state(step["provider"], step["model"])
        if not ok:
            continue
        name = provider_label(step["provider"])
        if why["reason"] == "busy":
            text = tr("The graphics card is being used by {0}.", why["who"])
            text += " " + tr("No other model of your list can answer now.")
            text += " " + tr("I can use {0} anyway, but it may take minutes and slow the other program down.", name)
        else:
            text = " ".join((tr("{0} has reached the limit you set.", name), tr("No other model of your list can answer now."),
                             tr("I can go past the limit for a few minutes.")))
        return {"service": step["provider"], "prompt": text,
                "options": [{"value": "force", "label": tr("Use {0} anyway", name)},
                            {"value": "wait", "label": tr("Answer as soon as it is free") if why["reason"] == "busy" else tr("Answer as soon as you can")}]}
    return None
