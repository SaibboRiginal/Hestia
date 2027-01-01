"""The owner's devices: Garmin watch (B10) and Android phone as a sensor (Cindy 32).

Dossier docs/work/2026-10-24-whole-cindy-brainstorm W4. Hecate owns the devices and only passes their data on:
- **Garmin**: «Link Garmin» asks email/password with the Hermes secret form (never stored, only the tokens in
  ``HECATE_GARMIN_TOKENS``), a second form for the two-step code; the agenda job ``hecate.garmin.sync`` (daily
  09:30, user-movable) reads yesterday and today and pushes each day as the ``wearable.daily`` feed (Hercules:
  activities + readiness, Hygieia: sleep) and tells presence when the owner woke up.
- **Phone**: a Tasker-like app POSTs to ``/api/gateway/phone/push`` with header ``X-Hestia-Phone-Token`` =
  ``HECATE_KEY_PHONE`` (env, secret; empty = the webhook answers 503). ``{type: state, wifi, charging, battery}``
  → presence signals ``phone.home`` / ``phone.charging`` + feed ``phone.state``; ``{type: notification, app, title,
  text}`` → feed ``phone.notification`` when the app is in ``hecate.phone.app`` (empty list = every app).
"""
from __future__ import annotations

import hmac
import logging
import os
import threading
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
from fastapi import APIRouter, Body, Header, HTTPException

from core.hecate_settings import PHONE_APPS, PHONE_HOME_WIFI, settings as hecate_settings
from providers.garmin import GarminError, GarminService
from hestia_common.errors import why
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_hecate.devices")

HUB_API_URL = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
TZ = os.getenv("TZ") or "Europe/Rome"
GARMIN_JOB = "hecate.garmin.sync"
LOGIN_PATH = "/api/gateway/garmin/login"

garmin = GarminService()
router = APIRouter()
_phone_state: dict = {}


def _today() -> date:
    return datetime.now(ZoneInfo(TZ)).date()


_clients: dict = {}


def _feeds():
    if "feeds" not in _clients:
        from hestia_common.feeds import FeedPublisher
        _clients["feeds"] = FeedPublisher(HUB_API_URL)
    return _clients["feeds"]


def _presence():
    if "presence" not in _clients:
        from hestia_common.presence_client import PresenceClient
        _clients["presence"] = PresenceClient("hecate", HUB_API_URL)
    return _clients["presence"]


def _hermes(event: dict) -> bool:
    try:
        resp = requests.post(f"{HUB_API_URL}/route/hermes/api/events/ingest",
                             json={"method": "POST", "headers": {}, "query": {}, "body": event, "timeout_seconds": 10},
                             timeout=14)
        resp.raise_for_status()
        return int((resp.json() or {}).get("status_code", 500)) < 400
    except Exception as exc:
        logger.warning("[🔄] event=device_notify_failed error=%s", exc)
        return False


def _ask_secret(step: str) -> bool:
    """Hermes secret form: email + password, or the two-step code. Hecate receives the values, never Hermes."""
    fields = ([{"name": "code", "label": tr("Code received from Garmin"), "type": "text"}] if step == "code" else
              [{"name": "email", "label": tr("Garmin Connect email"), "type": "text"},
               {"name": "password", "label": "Password", "type": "password"}])
    message = (tr("Garmin sent you a code: type it here.") if step == "code" else
               tr("Enter your Garmin Connect access: I use it only once to link the watch, the password is not saved."))
    return _hermes({"event_type": "service.action_required", "domain": "system", "entity_id": f"hecate-garmin-{step}",
                    "payload": {"kind": "hecate.garmin.login", "service": "hecate", "source": "hecate",
                                "_source": "hecate", "_title": tr("Link Garmin"), "_message": message, "level": "info",
                                "target": "owner", "replaces": "hecate.garmin.login", "icon": "watch", "tone": "info",
                                "_secret": {"service": "hecate", "path": LOGIN_PATH, "fields": fields}}})


# ── Garmin ───────────────────────────────────────────────────────────────────
@router.get("/api/gateway/garmin/status")
def garmin_status():
    return garmin.status()


@router.post("/api/gateway/garmin/connect")
def garmin_connect():
    """«Link Garmin»: a secret form reaches the owner (WebUI / Telegram Mini App)."""
    sent = _ask_secret("login")
    return {"status": "asked" if sent else "error",
            "message": tr("I sent you the form to link Garmin.") if sent else tr("I can't send you the form.")}


@router.post(LOGIN_PATH)
def garmin_login(body: dict = Body(...)):
    """Target of the secret form, and of the form in the Devices page (``direct: true``): ``{values: {email,
    password} | {code}}``. Values are never logged. From the page the two-step code is asked there too, not by a
    notification (Marko 2026-11-06: «why does it go through Hermes? put it straight in the devices»)."""
    direct = bool(body.get("direct"))
    values = body.get("values") if isinstance(body.get("values"), dict) else body
    try:
        if values.get("code"):
            out = garmin.login_code(values["code"])
        else:
            out = garmin.login(str(values.get("email") or "").strip(), str(values.get("password") or ""))
    except GarminError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 — wrong password, Garmin down…
        # the library's message (never the password) tells what really happened: logged and turned into words
        logger.warning("[🔄] event=garmin_login_failed error=%s detail=%s", type(exc).__name__, str(exc)[:200])
        raise HTTPException(status_code=422, detail=garmin.explain(exc))
    if out["status"] == "needs_code":
        if direct:
            return {**out, "message": tr("Garmin sent you a code: type it here.")}
        _ask_secret("code")
        return {**out, "message": tr("The code Garmin sent you is needed: I sent you the form.")}
    threading.Thread(target=lambda: garmin_sync({"days": 2}), daemon=True, name="garmin-first-sync").start()
    return {**out, "message": tr("Garmin linked: I read sleep and activity every morning.")}


@router.delete("/api/gateway/garmin")
def garmin_forget():
    return garmin.forget()


@router.get("/api/gateway/garmin/day")
def garmin_day(day: str = ""):
    try:
        d = date.fromisoformat(day) if day else _today()
    except ValueError:
        raise HTTPException(status_code=422, detail=tr("day YYYY-MM-DD"))
    try:
        return garmin.day(d)
    except GarminError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/api/gateway/garmin/sync")
def garmin_sync(body: dict = Body(default={})):
    """Agenda job: the last ``days`` days (default 2 = yesterday + today) → feed ``wearable.daily``."""
    days = max(1, min(14, int(body.get("days") or 2)))
    if not garmin.status()["connected"]:
        return {"status": "not_connected"}
    today = _today()
    pushed = []
    try:
        for k in range(days - 1, -1, -1):
            item = garmin.day(today - timedelta(days=k))
            out = _feeds().publish("wearable.daily", item)
            pushed.append({"date": item["date"], **out})
            sleep = item.get("sleep") or {}
            if k == 0 and sleep.get("end"):
                _presence().signal("wearable.woke_at", sleep["end"], meta={"module": "hecate", "source": "garmin"},
                                   ttl_seconds=18 * 3600)
    except GarminError as exc:
        garmin.last_error = why(exc)
        logger.warning("[🔄] event=garmin_sync_failed error=%s fallback=next_job", exc)
        return {"status": "error", "detail": why(exc)}
    except Exception as exc:  # noqa: BLE001
        garmin.last_error = type(exc).__name__
        logger.warning("[🔄] event=garmin_sync_failed error=%s fallback=next_job", exc)
        return {"status": "error", "detail": tr("Garmin does not answer")}
    garmin.last_error = ""
    garmin.last_sync = {"at": datetime.now(timezone.utc).isoformat(), "days": [p["date"] for p in pushed]}
    logger.info("event=garmin_synced days=%d", len(pushed))
    return {"status": "ok", "days": pushed}


def agenda_rules() -> list[dict]:
    from hestia_common.agenda_client import job_rule
    return [job_rule(GARMIN_JOB, "Garmin: sleep and activity", service="hecate", path="/api/gateway/garmin/sync",
                     body={"days": 2}, recurrence="FREQ=DAILY", start_at="2026-01-01T09:30:00", tz=TZ,
                     description="Reads last night and yesterday's and today's activities from the watch and passes them to training and self care. Without Garmin linked it does nothing.",
                     timeout_seconds=120)]


# ── Phone ────────────────────────────────────────────────────────────────────
_seen_wifi: list[str] = []      # Wi-Fi names the phone reported, latest first (memory only, at most 5)

def _yes_no(value) -> bool | None:
    """The phone's apps often send words («true», «1») instead of a JSON boolean."""
    if isinstance(value, bool):
        return value
    return {"true": True, "1": True, "on": True, "yes": True, "false": False, "0": False, "off": False, "no": False}.get(str(value).strip().lower())


def _home(wifi: str, explicit) -> bool | None:
    if _yes_no(explicit) is not None:
        return _yes_no(explicit)
    names = [str(n).strip().casefold() for n in (hecate_settings.get(PHONE_HOME_WIFI) or []) if str(n).strip()]
    if not names:
        return None
    return bool(wifi) and wifi.strip().casefold() in names


def _app_wanted(app: str) -> bool:
    apps = [str(a).strip().casefold() for a in (hecate_settings.get(PHONE_APPS) or []) if str(a).strip()]
    return not apps or app.strip().casefold() in apps


@router.post("/api/gateway/phone/push")
def phone_push(body: dict = Body(...), x_hestia_phone_token: str = Header(default="")):
    """Webhook of the phone (Tasker, MacroDroid…): ``{type: state|notification, …}``."""
    secret = os.getenv("HECATE_KEY_PHONE", "")
    if not secret:
        raise HTTPException(status_code=503, detail=tr("phone not linked yet: create its key in Connections"))
    if not hmac.compare_digest(str(x_hestia_phone_token or ""), secret):
        logger.warning("event=phone_push_refused reason=token")
        raise HTTPException(status_code=401, detail=tr("invalid token"))
    at = str(body.get("at") or datetime.now(timezone.utc).isoformat())
    kind = str(body.get("type") or "state")
    if kind == "notification":
        app_name = str(body.get("app") or "").strip()[:80]
        if not app_name or not _app_wanted(app_name):
            return {"status": "ignored"}
        item = {"app": app_name, "title": str(body.get("title") or "")[:200], "text": str(body.get("text") or "")[:1000],
                "at": at}
        threading.Thread(target=lambda: _feeds().publish("phone.notification", item), daemon=True,
                         name="phone-notification").start()
        logger.info("event=phone_notification app=%s", app_name)
        return {"status": "ok"}
    wifi = str(body.get("wifi") or "").strip()[:64]
    if wifi:                                   # offered as a choice in «Home Wi-Fi» (no typing the name)
        if wifi in _seen_wifi:
            _seen_wifi.remove(wifi)
        _seen_wifi.insert(0, wifi)
        del _seen_wifi[5:]
    state = {"home": _home(wifi, body.get("home")), "charging": _yes_no(body.get("charging")), "battery": body.get("battery"), "at": at}
    _phone_state.clear()
    _phone_state.update({k: v for k, v in state.items() if v is not None})
    p = _presence()
    if state["home"] is not None:
        p.signal("phone.home", state["home"], meta={"module": "hecate", "source": "phone"}, ttl_seconds=12 * 3600)
    if state["charging"] is not None:
        p.signal("phone.charging", state["charging"], meta={"module": "hecate", "source": "phone"},
                 ttl_seconds=6 * 3600)
    threading.Thread(target=lambda: _feeds().publish("phone.state", dict(_phone_state)), daemon=True,
                     name="phone-state").start()
    logger.info("event=phone_state home=%s charging=%s", state["home"], state["charging"])
    return {"status": "ok", "state": dict(_phone_state)}


@router.get("/api/gateway/phone/wifi/options")
def phone_wifi_options():
    """Choices of «Home Wi-Fi» (Themis ``options_source``): the networks the phone said it was on, latest first,
    then the ones already chosen. Empty until the phone sends its state once."""
    chosen = [str(n) for n in (hecate_settings.get(PHONE_HOME_WIFI) or []) if str(n).strip()]
    out = [{"value": n, "label": tr("{0} (the phone's network now)", n) if i == 0 else n}
           for i, n in enumerate(_seen_wifi)]
    return {"options": out + [{"value": n, "label": n} for n in chosen if n not in _seen_wifi] if out else []}


@router.get("/api/gateway/phone/status")
def phone_status():
    return {"configured": bool(os.getenv("HECATE_KEY_PHONE")), "last": dict(_phone_state),
            "home_wifi": len(hecate_settings.get(PHONE_HOME_WIFI) or []), "apps": hecate_settings.get(PHONE_APPS) or []}


# presence: a data-defined overlay so the state line says it (no effect: being out never loosens anything)
PRESENCE_STATES = {"away_from_home": {
    "kind": "overlay", "priority": 20, "label": "Outside home", "icon": "map-pin", "tone": "muted",
    "help": "The phone (home Wi-Fi not connected) or the house say you are not at home.",
    # «==» needs the signal to exist: no phone and no house connected → never «Away from home»
    "when": [[{"signal": "phone.home", "op": "==", "value": False}],
             [{"signal": "home.present", "op": "==", "value": False}]], "effects": {}}}


def declare_presence() -> None:
    """Chronos keeps declared states in memory: re-assert hourly (background thread started by main)."""
    import time
    while True:
        _presence().declare_states(PRESENCE_STATES)
        time.sleep(3600)


def tools(MCPTool) -> list:
    """MCP tools (Telegram + WebUI + assistant): group system, section «Devices»."""
    def t(name, title, description, method, path, props=None, required=None, label=None):
        return MCPTool(name=name, title=title, description=description,
                       parameters={"type": "object", "properties": props or {}, "required": required or []},
                       handler=lambda **kw: {"status": "ok", "tool": name, "params": kw}, method=method, path=path,
                       read_only=name == "garmin_sync",   # a reading: nothing of the owner's changes
                       clients=["telegram", "ui"], response_mode="oracle_natural", telegram_group="system",
                       telegram={"section": "Devices", **({"label": label} if label else {})})
    return [
        t("garmin_status", "Garmin", "Whether the Garmin watch is linked and when the last data was read.", "GET",
          "/api/gateway/garmin/status", label="Garmin"),
        t("garmin_link", "Link Garmin", "Send the user the form to link Garmin Connect (email and password do not pass through the chat).", "POST", "/api/gateway/garmin/connect"),
        t("garmin_sync", "Read Garmin now", ("Read now sleep, steps, heart rate and activities of the last days (days, default 2) and pass "
                                                     "them to training and self care."), "POST", "/api/gateway/garmin/sync",
          {"days": {"type": "integer", "minimum": 1, "maximum": 14}}),
        t("garmin_day", "Garmin data of one day", ("Sleep, steps, resting heart rate, body battery, HRV, readiness and activities of a day (day "
                                                        "YYYY-MM-DD, empty = today)."), "GET", "/api/gateway/garmin/day",
          {"day": {"type": "string", "format": "date", "title": "Day"}}),
        t("garmin_unlink", "Disconnect Garmin", "Remove the access to Garmin (deletes the tokens).", "DELETE",
          "/api/gateway/garmin"),
        t("phone_status", "Phone", "Last state sent by the phone (at home, charging, battery) and whether that link is set up. Only these data: to put the assistant on a phone or tablet, connect it or get its link use away_status.", "GET", "/api/gateway/phone/status", label="Phone"),
    ]
