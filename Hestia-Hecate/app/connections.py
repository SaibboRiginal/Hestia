"""Hecate's connections: the accounts several modules use (Google, Outlook) and the devices (Garmin watch, Android phone) (dossier docs/work/2026-11-19-unified-connections).

The contract (``Connector``, the card's shape, the routes, the keys written by Hephaestus) is shared by every module:
``hestia_common.connections``. Here only Hecate's services; the WebUI draws them with the same card as ComfyUI or
Home Assistant (page «Connections», guided setup).
"""
from __future__ import annotations

import base64
import json
import logging
import os
import secrets as _secrets
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from hestia_common.connections import ConnectError, Connections, Connector, clean_key, field, not_saved, saved_hint
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.secret_hint import SAVED

logger = logging.getLogger("hecate.connections")

# Lines written by hand before the cards (same names as Hephaestus' ``LEGACY_CLEARABLE``).
OLD_LINES = (r"HECATE_MCP_[A-Z0-9_]+_(URL|KEY)|GARMIN_(EMAIL|PASSWORD)|GOOGLE_(REFRESH_TOKEN|TOKEN_JSON|"
             r"CREDENTIALS_JSON|SERVICE_ACCOUNT_JSON)")
hub = Connections("hecate", "/api/gateway/", env_file=Path(__file__).resolve().parent / ".env", legacy=OLD_LINES)
register = hub.register


def _clock(at: Any) -> str:
    """«2026-12-24 09:30» on the owner's clock (the moments are kept in UTC)."""
    try:
        moment = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if moment.tzinfo:
        moment = moment.astimezone(ZoneInfo(os.getenv("TZ") or "Europe/Rome"))
    return f"{moment:%Y-%m-%d %H:%M}"


# ── the services ─────────────────────────────────────────────────────────────

class GarminConnector(Connector):
    id, label, icon, order, group = "garmin", "Garmin", "pulse", 20, "device"
    what = "Sleep and activities from the watch, every morning."
    keywords = ("watch", "garmin connect", "sleep")

    def __init__(self, service, sync: Callable[[], Any], first_sync: Callable[[], None]):
        self.g, self.sync, self.first_sync = service, sync, first_sync

    def state(self) -> dict:
        s = self.g.status()
        if s["connected"]:
            last = s.get("last_sync") or {}
            detail = tr("Last reading {0}", _clock(last.get("at"))) if last.get("at") else tr("Connected.")
            if s.get("last_error"):
                detail += f" · {s['last_error']}"
            actions = [{"id": "sync", "label": tr("Read now"), "icon": "refresh"}]
            return {"state": "connected", "detail": detail, "step": None,
                    "actions": actions + ([{"id": "forget", "label": tr("Unlink"), "icon": "trash", "danger": True}]
                                          if s.get("tokens") else [])}
        if s.get("waiting_code"):
            return {"state": "waiting", "detail": tr("Your turn: type the code Garmin sent you."),
                    "actions": [{"id": "cancel", "label": tr("Cancel"), "icon": "x"}],
                    "step": {"kind": "form", "text": tr("Garmin sent you a code (mail or SMS): type it here."),
                             "fields": [field("code", tr("Garmin code"), "text", "123456")], "submit": tr("Confirm")}}
        return {"state": "not_connected", "detail": "", "actions": [],
                "step": {"kind": "form", "text": tr("Garmin Connect email and password: I use them only once and don't save them."),
                         "fields": [field("email", tr("Email"), "email"), field("password", "Password", "password")],
                         "submit": tr("alt::Link")}}

    def submit(self, values: dict) -> dict:
        from providers.garmin import GarminError
        try:
            if values.get("code"):
                out = self.g.login_code(str(values["code"]))
            else:
                out = self.g.login(str(values.get("email") or "").strip(), str(values.get("password") or ""))
        except GarminError as exc:
            raise ConnectError(str(exc))
        except Exception as exc:  # noqa: BLE001 — wrong password, Garmin down… (the password is never logged)
            logger.warning("[🔄] event=garmin_login_failed error=%s detail=%s", type(exc).__name__, str(exc)[:200])
            raise ConnectError(self.g.explain(exc))
        if out["status"] == "connected":
            self.first_sync()
            return {"message": tr("Garmin linked.")}
        return {}

    def action(self, name: str) -> dict:
        if name == "cancel":
            self.g.cancel()
            return {}
        if name != "sync":
            raise ConnectError(tr("Unknown action."))
        out = self.sync() or {}
        if out.get("status") == "error":
            raise ConnectError(out.get("detail") or tr("Garmin does not answer."))
        return {"message": tr("Read.")}

    def forget(self) -> dict:
        self.g.forget()
        return {"message": tr("Garmin unlinked.")}


class GmailInstant:
    """The optional part of the Google card: Gmail tells Hestia at once about a new email, through Google Cloud Pub/Sub
    (streaming pull, no public address). Topic and subscription are Themis settings, the service account JSON a key in
    Hecate's .env. Off = the light check every 15 minutes, which is enough for most (Marko 2026-12-24: one Google, not two)."""
    CONSOLE = "https://console.cloud.google.com/cloudpubsub/topic/list"

    def __init__(self, *, settings: Any, topic_key: str, subscription_key: str, status: Callable[[], dict],
                 restart: Callable[[], None], connections: Connections | None = None):
        self.settings, self.topic_key, self.subscription_key = settings, topic_key, subscription_key
        self.status, self.restart = status, restart
        self.connections = connections or hub

    def on(self) -> bool:
        return bool((self.status() or {}).get("configured"))

    def detail(self) -> str:
        s = self.status() or {}
        if not s.get("configured"):
            return ""
        if s.get("active"):
            return tr("New emails arrive at once.")
        return tr("Instant notices of new emails are not working: {0}", str(s.get("error") or tr("Starting…"))[:200])

    def form(self) -> dict:
        return {"kind": "form", "text": tr("Optional: new emails arrive at once instead of at the check every 15 minutes. In your Google Cloud project (the same one of the Google access):"),
                "guide": [tr("Pub/Sub → create a topic; in its permissions give «Pub/Sub Publisher» to gmail-api-push@system.gserviceaccount.com."),
                          tr("Create a «Pull» subscription on that topic."),
                          tr("IAM → Service accounts → a new one with only «Pub/Sub Subscriber» → Keys → add a JSON key and paste it here.")],
                "link": {"label": tr("Open Pub/Sub"), "url": self.CONSOLE},
                "fields": [field("topic", tr("Topic"), "text", "projects/<project>/topics/<topic>",
                                 str(self.settings.get(self.topic_key, "") or "")),
                           field("subscription", tr("Subscription"), "text", "projects/<project>/subscriptions/<sub>",
                                 str(self.settings.get(self.subscription_key, "") or "")),
                           field("account", tr("Service account JSON"), "textarea",
                                 saved=SAVED if self.connections.has_key("gmail_pubsub_account") else "")],
                "submit": tr("Save and turn on")}

    def submit(self, values: dict) -> dict:
        topic = str(values.get("topic") or "").strip()
        sub = str(values.get("subscription") or "").strip()
        if not topic.startswith("projects/") or "/topics/" not in topic:
            raise ConnectError(tr("The topic looks like projects/<project>/topics/<topic>."))
        if not sub.startswith("projects/") or "/subscriptions/" not in sub:
            raise ConnectError(tr("The subscription looks like projects/<project>/subscriptions/<sub>."))
        raw = str(values.get("account") or "").strip()
        if raw:
            try:
                data = json.loads(raw)
            except ValueError:
                raise ConnectError(tr("The file is not valid JSON."))
            if not isinstance(data, dict) or data.get("type") != "service_account" or not data.get("private_key"):
                raise ConnectError(tr("This is not the JSON key of a service account."))
            self.connections.save_secret("gmail_pubsub_account",
                                         base64.b64encode(json.dumps(data, separators=(",", ":")).encode()).decode())
        elif not self.connections.has_key("gmail_pubsub_account"):
            raise ConnectError(tr("Paste the service account JSON."))
        for key, value in ((self.topic_key, topic), (self.subscription_key, sub)):
            if not self.settings.put(key, value, actor="user", reason="connection card"):
                raise ConnectError(not_saved(self.settings))
        self.restart()
        return {"message": tr("Gmail instant notices on.")}

    def turn_off(self) -> dict:
        for key in (self.topic_key, self.subscription_key):
            if not self.settings.put(key, "", actor="user", reason="connection card"):
                raise ConnectError(not_saved(self.settings))
        if self.connections.has_key("gmail_pubsub_account"):
            self.connections.save_secret("gmail_pubsub_account", "")
        self.restart()
        return {"message": tr("Gmail instant notices off.")}


class GoogleConnector(Connector):
    id, label, icon, order, group = "google", "Google", "calendar", 10, "account"
    what = "Calendar and Gmail, plus a Drive folder for backups."
    keywords = ("gmail", "calendar", "drive", "backup", "email", "push", "pubsub")
    CONSOLE = "https://console.cloud.google.com/apis/credentials"

    def __init__(self, *, state: Callable[[], dict], save_client: Callable[[dict], None], initiate: Callable[[], dict],
                 complete: Callable[[str], None], services: Callable[[bool], dict], cancel: Callable[[], None], unlink: Callable[[], None],
                 instant: "GmailInstant | None" = None):
        self.instant, self.asking = instant, False      # asking: the form of the instant notices is open
        self._state, self._save, self._initiate, self._complete, self._cancel, self._unlink = (
            state, save_client, initiate, complete, cancel, unlink)
        self._services = services
        self.editing = False

    def _client_step(self) -> dict:
        return {"kind": "form", "text": tr("A Google Cloud access (free) is needed, only once."),
                "guide": [tr("Open Google Cloud, Credentials, and create a project if you don't have one."),
                          tr("Enable Google Calendar API, Gmail API and Google Drive API."),
                          tr("In «Audience» press «Publish app»: left in testing, Google takes the access back after 7 days."),
                          tr("«Create credentials» → «OAuth client ID» → type «Web application»."),
                          tr("In «Authorized redirect URIs» add exactly the address written below."),
                          tr("Copy the client ID and secret here, or paste the JSON file it lets you download.")],
                "copy": [self._back_address()],
                "link": {"label": tr("Open Google Cloud"), "url": self.CONSOLE},
                "fields": [field("client_id", tr("Client ID"), "text", "…apps.googleusercontent.com", hub.secret("google_client_id")),
                           field("client_secret", tr("Client secret"), "password", saved=saved_hint(hub.secret("google_client_secret"))),
                           field("json", tr("Or the JSON file"), "textarea")],
                "submit": tr("Save and link")}

    @staticmethod
    def _back_address() -> dict:
        """The way back, with why it is that one: Google refuses an address of a home network."""
        from core import google_oauth
        return {"label": tr("Authorized redirect URI"), "value": google_oauth.RETURN_PAGE,
                "why": tr("Google accepts only a public address, and I live in your home: this fixed page only brings you back here, and keeps nothing. The access stays yours.")}

    @staticmethod
    def off_words(off: dict) -> str:
        """Which of mail, calendar and Drive do not work, in words: ``{service: {why, url}}``."""
        from core.google_services import NAMES
        by_why: dict[str, list[str]] = {}
        for name in ("mail", "calendar", "drive"):
            if off.get(name):
                by_why.setdefault(off[name]["why"], []).append(NAMES[name])
        words = {"api_off": lambda n: tr("Switched off in your Google Cloud project: {0}. Switch on and come back here: I notice by myself.", n),
                 "scope": lambda n: tr("Not allowed on Google's page: {0}. Press «Link again» and allow everything.", n),
                 "access": lambda n: tr("Google refuses: {0}. Press «Link again».", n)}
        return " ".join(words[w](", ".join(names)) for w, names in by_why.items() if w in words)

    def _linked(self, s: dict) -> dict:
        from core.google_services import NAMES
        off, extra = s.get("services_off") or {}, []
        words = [self.off_words(off) or tr("Mail, calendar and Drive work.")]
        if "mail" not in off and not s.get("can_modify", True):
            words.append(tr("I can read your emails but not mark them as read, archive them or throw them away: press «Link again» and allow everything."))
        if self.instant and "mail" not in off:
            on = self.instant.on()
            words.append(self.instant.detail())
            extra = [{"id": "instant", "label": tr("Change instant notices") if on else tr("New emails at once (optional)"), "icon": "zap"}]
            if on:
                extra.append({"id": "instant_off", "label": tr("Turn off instant notices"), "icon": "x"})
        return {"state": "connected", "detail": " ".join(w for w in words if w), "step": None,
                "links": [{"label": tr("Switch on {0}", NAMES[name]), "url": o["url"]} for name, o in off.items() if o.get("url")],
                "watch": bool(off),
                "actions": [{"id": "again", "label": tr("Link again"), "icon": "refresh"}, *extra,
                            {"id": "client", "label": tr("Change Google Cloud access"), "icon": "edit"},
                            {"id": "forget", "label": tr("Unlink"), "icon": "trash", "danger": True}]}

    def state(self) -> dict:
        s = self._state()
        if not s.get("pending") and s.get("linked") and not self.editing:
            out = self._linked(s)
            if self.asking and self.instant:
                out.update(step=self.instant.form(), actions=[{"id": "cancel", "label": tr("Cancel"), "icon": "x"}])
            return out
        if not s.get("client_set") or self.editing:
            return {"state": "not_connected", "detail": "", "step": self._client_step(),
                    "actions": [{"id": "cancel", "label": tr("Cancel"), "icon": "x"}] if self.editing else []}
        web = s.get("public_redirect")
        if s.get("pending"):
            paste = [] if web else [field("code", tr("Address of the last page"))]
            return {"state": "waiting", "detail": tr("Your turn: choose the account on Google's page."),
                    "actions": [{"id": "client", "label": tr("Change Google Cloud access"), "icon": "edit"},
                                {"id": "cancel", "label": tr("Cancel"), "icon": "x"}],
                    "step": {"kind": "wait", "url": s.get("auth_url") or "", "open": tr("Open Google's page"),
                             "text": tr("Choose your account in Google's tab and grant access. If you closed that tab, open it again from here."),
                             "guide": [tr("If Google says it has not verified the app: «Advanced», then «Go to {assistant}». The app is yours.")]
                             + ([tr("At the end you come back here by yourself.")] if web else [
                                 tr("On another computer or on the phone the last page does not open, or says that something is missing: it is normal."),
                                 tr("Copy the address of that last page and paste it here.")]),
                             **self._mismatch(web), "fields": paste, "submit": tr("Confirm") if paste else ""}}
        err = str(s.get("error") or "")
        return {"state": "not_connected", "detail": str(s.get("failure") or "") or self._why(err),
                "actions": [{"id": "client", "label": tr("Change Google Cloud access"), "icon": "edit"}],
                "step": {"kind": "form", "text": tr("Google's page opens in a new tab: choose the account there and grant access."),
                         "guide": [] if web else [
                             tr("Your Google Cloud access is of the old type: from another computer or from the phone the last page has to be copied by hand."),
                             tr("With one of type «Web application» you come back here by yourself: «Change Google Cloud access» tells how, once.")],
                         **self._mismatch(web), "fields": [], "submit": tr("Link Google")}}

    def _mismatch(self, web: bool) -> dict:
        """Google shows «redirect_uri_mismatch» on its own page and never comes back: what to do is told here before."""
        if not web:
            return {}
        return {"help": {"label": tr("Google says «Error 400: redirect_uri_mismatch»?"),
                         "text": tr("Your Google client does not know this address yet. In Google Cloud open the client, add it to «Authorized redirect URIs», save, wait a few minutes and try again. If «Authorized redirect URIs» is not there, the client is of the old type: create one of type «Web application»."),
                         "copy": [self._back_address()], "link": {"label": tr("Open Google Cloud"), "url": self.CONSOLE}}}

    def test(self) -> dict:
        """«Test» tries mail, calendar and Drive one by one."""
        from core.google_services import NAMES
        s = self._state()
        if not s.get("linked"):
            return super().test()
        off = self._services(True)
        facts = [tr("{0}: works", n) if k not in off else tr("{0}: does not work", n) for k, n in NAMES.items()]
        return {"ok": not off, "detail": self.off_words(off) or tr("Mail, calendar and Drive work."), "facts": facts}

    @staticmethod
    def _why(error: str) -> str:
        """Why the saved access does not work, in words (the technical reason is in the log)."""
        if not error or error.startswith("Google not authorized"):
            return ""
        if "invalid_grant" in error:
            return tr("Google's access expired or was removed: link it again.")
        return tr("Google does not accept the saved access: link it again.")

    def submit(self, values: dict) -> dict:
        # ``back`` = Google's answer brought by its page, always a query with its proof; ``code`` = pasted by the owner.
        if values.get("back") or values.get("code"):
            self._complete("?" + str(values["back"]).lstrip("?") if values.get("back") else str(values["code"]))
            self.editing = False
            return {"message": tr("Google linked.")}
        if self.asking and self.instant:
            out = self.instant.submit(values)
            self.asking = False
            return out
        if not self._state().get("client_set") or self.editing:
            if not any(str(values.get(k) or "").strip() for k in ("client_id", "json")):
                raise ConnectError(tr("Type the client ID and secret, or paste the JSON file."))
            if str(values.get("client_id") or "").strip() == hub.secret("google_client_id") and not str(values.get("client_secret") or "").strip():
                values = {**values, "client_secret": hub.secret("google_client_secret")}      # the saved one stays
            self._save(values)
            self.editing = False
        out = self._initiate()
        return {"open_url": out.get("auth_url") or ""}

    def action(self, name: str) -> dict:
        if name == "cancel":
            asking, self.editing, self.asking = self.asking, False, False
            if not asking:
                self._cancel()
            return {}
        if name == "client":
            self.editing = True
            return {}
        if name == "instant" and self.instant:
            self.asking = True
            return {}
        if name == "instant_off" and self.instant:
            return self.instant.turn_off()
        if name == "again":
            return {"open_url": (self._initiate() or {}).get("auth_url") or ""}
        raise ConnectError(tr("Unknown action."))

    def forget(self) -> dict:
        self.editing = self.asking = False
        self._cancel()
        self._unlink()
        return {"message": tr("Google unlinked.")}


class PhoneConnector(Connector):
    """Not Hestia's app: a browser app cannot see in the background the Wi-Fi nor the notifications of the phone. One free
    program does it (MacroDroid), and it has only to open a link: one for each thing to tell, the key already inside."""
    id, label, icon, order, in_setup, group = "phone", "Know when I am at home", "map-pin", 30, False, "device"
    what = "An Android phone says by itself when you come home and when you go out; the notices of the bank can become expenses to review."
    keywords = ("tasker", "macrodroid", "android", "presence", "phone")
    STORE = "https://play.google.com/store/apps/details?id=com.arlosoft.macrodroid"

    def __init__(self, status: Callable[[], dict], addresses: Callable[[], dict] | None = None,
                 connections: Connections | None = None):
        self.status = status
        self.addresses = addresses or (lambda: {})      # {home, away}: where the phone reaches the site
        self.connections = connections or hub
        self.showing = False

    def _links(self) -> dict:
        """What to copy on the phone. Away from home only the way from outside is reached."""
        where = self.addresses() or {}
        home, away = str(where.get("home") or "").rstrip("/"), str(where.get("away") or "").rstrip("/")
        key = self.connections.secret("phone")
        home = home or "http://hestia.local:19015"
        copies = [{"label": tr("When you come home"), "value": f"{home}/api/webui/phone/{key}?home=yes"},
                  {"label": tr("When you go out"), "value": f"{away or home}/api/webui/phone/{key}?home=no",
                   "why": tr("If the address from outside changes, copy this one again.") if away else
                   tr("Out of home the phone reaches me only through the address from outside, which is off now: turn it on and copy this link again.")}]
        return {"kind": "form", "fields": [], "submit": "",
                "text": tr("On the phone, in MacroDroid, make one macro for each link. This is not my app: to open me on the phone use the page «Connection»."),
                "guide": [tr("Install MacroDroid (free) from Google Play."),
                          tr("New macro. Trigger: «Wi-Fi state change», «Connected to network», and choose yours."),
                          tr("Action: «HTTP Request», GET, and paste the first link."),
                          tr("A second macro with «Disconnected from network» and the second link."),
                          tr("Come back here: you'll see the last signal.")],
                "link": {"label": tr("MacroDroid on Google Play"), "url": self.STORE}, "copy": copies,
                "help": {"label": tr("Expenses from the notices of the bank"),
                         "text": tr("A third macro. Trigger: «Notification received» of the bank's app. Action: the link below, with the title and the text of the notice put in place of TITLE and TEXT (the button with the dots lists them) and the name of the bank in place of BANK."),
                         "copy": [{"label": tr("Link of the notices"), "value": f"{away or home}/api/webui/phone/{key}?app=BANK&title=TITLE&text=TEXT"}]}}

    def state(self) -> dict:
        p = self.status() or {}
        last = p.get("last") or {}
        if not p.get("configured"):
            return {"state": "not_connected", "detail": "", "actions": [],
                    "step": {"kind": "form", "fields": [], "submit": tr("Prepare the links for the phone"),
                             "text": tr("Android only. It uses MacroDroid, a free program for the phone: I prepare the links to paste there.")}}
        unlink = {"id": "forget", "label": tr("Unlink"), "icon": "trash", "danger": True}
        when = _clock(last.get("at"))
        if not when or self.showing:
            return {"state": "connected" if when else "waiting", "step": self._links(),
                    "detail": "" if when else tr("Your turn: paste the links in MacroDroid. I am waiting for the first signal."),
                    "actions": [*([{"id": "hide", "label": tr("Done"), "icon": "check"}] if when else []), unlink]}
        bits = []
        if last.get("home") is not None:
            bits.append(tr("at home") if last["home"] else tr("away from home"))
        if last.get("battery") is not None:
            bits.append(tr("battery {0}%", last['battery']))
        return {"state": "connected", "step": None, "detail": tr("Last signal {0}", when) + (f" · {', '.join(bits)}" if bits else ""),
                "actions": [{"id": "show", "label": tr("Show the links again"), "icon": "link"}, unlink]}

    def submit(self, values: dict) -> dict:
        self.connections.save_secret("phone", _secrets.token_urlsafe(24))
        return {"message": tr("Links ready.")}

    def action(self, name: str) -> dict:
        if name in ("hide", "show"):
            self.showing = name == "show"
            return {}
        raise ConnectError(tr("Unknown action."))

    def forget(self) -> dict:
        self.connections.save_secret("phone", "")
        self.showing = False
        return {"message": tr("Phone unlinked.")}


class OutlookConnector(Connector):
    """Outlook calendar: the app of the Microsoft account (client ID, tenant, optional secret) typed here, then
    Microsoft's sign-in with a code (device code): the card shows the code and the page, and waits."""
    id, label, icon, order, group = "outlook", "Outlook", "mail", 15, "account"
    what = "The Outlook calendar of your Microsoft account."
    keywords = ("microsoft", "office", "365", "hotmail", "calendar")
    PORTAL = "https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade"

    def __init__(self, *, linked: Callable[[], bool], initiate: Callable[[], dict], poll: Callable[[], dict],
                 cancel: Callable[[], None], unlink: Callable[[], None], connections: Connections | None = None):
        self._linked, self._initiate, self._poll, self._cancel, self._unlink = linked, initiate, poll, cancel, unlink
        self.connections = connections or hub
        self.flow: dict = {}
        self.editing = False

    def _client_step(self) -> dict:
        from providers import outlook
        cid, tenant, _ = outlook.client()
        return {"kind": "form", "text": tr("An app of your Microsoft account is needed (free), only once."),
                "guide": [tr("Open Microsoft Entra, «App registrations», «New registration»: any name, accounts «personal and work»."),
                          tr("In «Authentication» turn on «Allow public client flows»; in «API permissions» add Calendars.ReadWrite."),
                          tr("Copy here the «Application (client) ID»; tenant: leave «common» unless your organization gave you one.")],
                "link": {"label": tr("Open Microsoft Entra"), "url": self.PORTAL},
                "fields": [field("client_id", tr("Client ID"), "text", "00000000-0000-0000-0000-000000000000", cid),
                           field("tenant", tr("Tenant"), "text", "common", tenant if cid else ""),
                           field("client_secret", tr("Client secret (only for a work app)"), "password",
                                 saved=saved_hint(self.connections.secret("outlook_client_secret")))],
                "submit": tr("Save and link")}

    def state(self) -> dict:
        from providers import outlook
        has_client = bool(outlook.client()[0])
        if self.flow:
            out = self._poll() or {}
            if out.get("status") == "authorized":
                self.flow = {}
                return {"state": "connected", "detail": tr("Connected."), "step": None, "actions": self._actions()}
            if out.get("status") == "pending":
                return {"state": "waiting", "detail": tr("Your turn: type the code on Microsoft's page."),
                        "actions": [{"id": "cancel", "label": tr("Cancel"), "icon": "x"}],
                        "step": {"kind": "wait", "url": self.flow.get("verification_url") or "", "code": self.flow.get("user_code") or "",
                                 "open": tr("Open Microsoft's page"),
                                 "text": tr("Open Microsoft's page, type this code and grant access: this updates by itself."),
                                 "fields": [], "submit": ""}}
            self.flow = {}
            if out.get("error"):
                return {"state": "not_connected", "detail": "", "actions": self._actions(),
                        "step": {"kind": "form", "text": str(out["error"]), "fields": [],
                                 "submit": tr("Link Outlook")}}
        if not has_client or self.editing:
            return {"state": "not_connected", "detail": "", "step": self._client_step(),
                    "actions": [{"id": "cancel", "label": tr("Cancel"), "icon": "x"}] if self.editing else []}
        if self._linked():
            return {"state": "connected", "detail": tr("Connected."), "step": None, "actions": self._actions()}
        return {"state": "not_connected", "detail": "", "actions": self._actions(),
                "step": {"kind": "form", "text": tr("Microsoft's page opens with a code to type: then grant access."),
                         "fields": [], "submit": tr("Link Outlook")}}

    def _actions(self) -> list[dict]:
        return [{"id": "client", "label": tr("Change the Microsoft app"), "icon": "edit"},
                {"id": "forget", "label": tr("Unlink"), "icon": "trash", "danger": True}]

    def submit(self, values: dict) -> dict:
        from providers import outlook
        if not outlook.client()[0] or self.editing:
            cid = str(values.get("client_id") or "").strip()
            tenant = str(values.get("tenant") or "").strip() or "common"
            if not (8 <= len(cid) <= 80) or any(c.isspace() for c in cid):
                raise ConnectError(tr("Copy the «Application (client) ID» from Microsoft Entra."))
            keys = {"outlook_client_id": cid, "outlook_tenant": tenant}
            old = outlook.client()
            if str(values.get("client_secret") or "").strip():
                keys["outlook_client_secret"] = str(values["client_secret"]).strip()
            elif old[2] and old[0] != cid:
                keys["outlook_client_secret"] = ""          # the secret of the app used before
            self.connections.save_secrets(keys)
            self.editing = False
        out = self._initiate() or {}
        self.flow = {"user_code": out.get("user_code") or "", "verification_url": out.get("verification_url") or ""}
        return {"open_url": self.flow["verification_url"]}

    def action(self, name: str) -> dict:
        if name == "cancel":
            self.flow, self.editing = {}, False
            self._cancel()
            return {}
        if name == "client":
            self.editing = True
            return {}
        raise ConnectError(tr("Unknown action."))

    def forget(self) -> dict:
        self.flow, self.editing = {}, False
        self._cancel()
        self._unlink()
        return {"message": tr("Outlook unlinked.")}


class ExternalMcpConnector(Connector):
    """Third-party MCP servers Hestia may use (``core/outbound.py``): one card for all of them, N servers. Name and
    address go in the Themis setting ``hecate.mcp.servers``, the key (optional) is ``HECATE_KEY_MCP_<NAME>``. Servers
    written by hand in .env (``HECATE_MCP_<NAME>_URL/_KEY``) keep working and are moved here once (``adopt``)."""
    id, label, icon, order, group, in_setup = "external_mcp", "External MCP servers", "terminal", 40, "home_service", False
    what = "Other MCP servers {assistant} can use (address and, if it asks for one, its key)."
    keywords = ("mcp", "server", "tools", "external", "model context protocol")

    def __init__(self, *, settings: Any, connections: Connections | None = None, http: Any = None):
        self.settings, self.http = settings, http
        self.connections = connections or hub
        self.adding = False
        self._adopted = False

    # ── helpers ─────────────────────────────────────────────────────────────
    def _rows(self) -> list[dict]:
        from core import outbound
        return outbound.configured(self.settings)

    def _put(self, rows: list[dict]) -> None:
        from core import outbound
        if not self.settings.put(outbound.SERVERS, rows, actor="user", reason="connection card"):
            raise ConnectError(not_saved(self.settings))

    def _form(self) -> dict:
        return {"kind": "form", "text": tr("Give it a short name (letters, numbers, _), its address and, if it asks for one, its key."),
                "fields": [field("name", tr("Name"), "text", "github"),
                           field("url", tr("Address"), "url", "https://mcp.example.com/mcp"),
                           field("key", tr("Key (only if it asks for one)"), "password")],
                "submit": tr("Add and test")}

    # ── card ────────────────────────────────────────────────────────────────
    def state(self) -> dict:
        from core import outbound
        servers = outbound.outbound_servers(self.settings)
        if not servers or self.adding:
            actions = [{"id": "cancel", "label": tr("Cancel"), "icon": "x"}] if self.adding else []
            return {"state": "not_connected", "detail": "", "step": self._form(), "actions": actions}
        actions = [{"id": "add", "label": tr("Add a server"), "icon": "plus"}]
        actions += [{"id": f"remove-{s['name']}", "label": tr("Remove {0}", s["name"]), "icon": "trash", "danger": True}
                    for s in servers]
        names = ", ".join(f"{s['name']} ({s['host'] or tr('wrong address')})" for s in servers)
        return {"state": "connected", "step": None, "actions": actions, "detail": names}

    def submit(self, values: dict) -> dict:
        from core import outbound
        name = str(values.get("name") or "").strip().lower().replace("-", "_").replace(" ", "_")
        url = str(values.get("url") or "").strip()
        key = clean_key(values.get("key"))
        if not outbound.NAME_RE.match(name):
            raise ConnectError(tr("The name: letters, numbers and _, at most 31."))
        if not outbound.valid_url(url):
            raise ConnectError(tr("The address starts with http:// or https://, for example {0}.", "https://mcp.example.com/mcp"))
        if key:
            self.connections.save_secret(outbound.key_name(name), key)
        rows = [r for r in self._rows() if r["name"] != name] + [{"name": name, "url": url}]
        self._put(rows)
        self.adding = False
        ok, why = outbound.probe(url, key or outbound.bearer_for(name) or "", http=self.http)
        logger.info("event=external_mcp_added name=%s ok=%s", name, ok)
        return {"message": tr("{0} added.", name) if ok else tr("Saved, but: {0}", self._why(why))}

    def action(self, name: str) -> dict:
        from core import outbound
        if name in ("add", "cancel"):
            self.adding = name == "add"
            return {}
        if name.startswith("remove-"):
            server = name[len("remove-"):]
            self._put([r for r in self._rows() if r["name"] != server])
            if self.connections.has_key(outbound.key_name(server)):
                self.connections.save_secret(outbound.key_name(server), "")
            if any(r["name"] == server for r in outbound.legacy_servers()):   # an old hand-written line too
                self.connections.clear_legacy(outbound.legacy_envs(server))
            logger.info("event=external_mcp_removed name=%s", server)
            return {"message": tr("{0} removed.", server)}
        raise ConnectError(tr("Unknown action."))

    def forget(self) -> dict:
        raise ConnectError(tr("Remove the servers one by one."))

    def test(self) -> dict:
        from core import outbound
        rows = {r["name"]: r["url"] for r in self._rows()}
        for r in outbound.legacy_servers():
            rows.setdefault(r["name"], r["url"])
        if not rows:
            return {"ok": False, "detail": tr("No server yet."), "facts": []}
        facts, ok_all = [], True
        for name in sorted(rows):
            ok, why = outbound.probe(rows[name], outbound.bearer_for(name) or "", http=self.http)
            ok_all = ok_all and ok
            facts.append(tr("{0}: answers", name) if ok else tr("{0}: {1}", name, self._why(why)))
        return {"ok": ok_all, "detail": tr("Every server answers.") if ok_all else tr("Some servers do not answer."),
                "facts": facts}

    @staticmethod
    def _why(code: str) -> str:
        if code == "key":
            return tr("the key is refused")
        if code == "unreachable":
            return tr("it does not answer at that address")
        return tr("it answered {0}", code.removeprefix("http_"))

    def adopt(self) -> None:
        """Once, when the settings are there: servers written by hand in .env move into the card (address in the
        setting, key through Hephaestus), then their old lines are emptied. On failure they keep working from .env and
        the next start tries again."""
        from core import outbound
        if self._adopted:
            return
        self._adopted = True       # set first: the settings change below calls back here
        legacy = [r for r in outbound.legacy_servers() if outbound.NAME_RE.match(r["name"])]
        if not legacy:
            return
        mine = {r["name"] for r in self._rows()}
        todo = [r for r in legacy if r["name"] not in mine]
        try:
            for r in todo:
                if r["key"] and not self.connections.has_key(outbound.key_name(r["name"])):
                    self.connections.save_secret(outbound.key_name(r["name"]), r["key"])
            if todo:
                self._put(self._rows() + [{"name": r["name"], "url": r["url"]} for r in todo])
            self.connections.clear_legacy([e for r in legacy for e in outbound.legacy_envs(r["name"])])
            logger.info("[🔄] event=external_mcp_adopted_from_env servers=%d", len(legacy))
        except Exception as exc:  # noqa: BLE001
            self._adopted = False
            logger.warning("[🔄] event=external_mcp_adopt_failed error=%s — they keep working from .env",
                           type(exc).__name__)
