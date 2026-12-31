"""Scout settings declared to Themis (central settings).

Replace the old tunable env vars (SCOUT_POLL_INTERVAL_SECONDS — gone with the mail poll, Scout now gets
its mails by push from Iris — SCOUT_EMAIL_SENDERS,
SCOUT_FILTER_QUERIES, SCOUT_*_BATCH_*, SCOUT_LLM_TIMEOUT_SECONDS, SCOUT_RECONCILE_EVERY_CYCLES,
SCOUT_ENABLE_LISTING_ENRICHMENT, LOG_LEVEL). All live: read at the point of use.
"""
from __future__ import annotations

import sys
from pathlib import Path

try:
    from hestia_common.settings_client import SettingsClient, setting
except ModuleNotFoundError:
    _shared_pkg = Path(__file__).resolve().parents[3] / "Hestia-Shared"
    if str(_shared_pkg) not in sys.path:
        sys.path.insert(0, str(_shared_pkg))
    from hestia_common.settings_client import SettingsClient, setting

from domain.wish import MUSTS, Wish

MAIL_SENDERS = "scout.mail.senders"
MAIL_FILTER_QUERIES = "scout.mail.filter_queries"
BATCH_MIN_SIZE = "scout.batch.min_size"
BATCH_MAX_SIZE = "scout.batch.max_size"
BATCH_DEBOUNCE = "scout.batch.debounce"
BATCH_COOLDOWN = "scout.batch.cooldown"
LLM_TIMEOUT = "scout.llm.timeout"
RECONCILE_EVERY_CYCLES = "scout.reconcile.every_cycles"
ENRICHMENT_ENABLED = "scout.enrichment.enabled"
DISCARDED_DAYS = "scout.discarded.keep_days"
NOTIFY_ENABLED = "scout.notifications.enabled"
NOTIFY_VOICE = "scout.notifications.voice"
RETRY_FIRST = "scout.retry.first"
RETRY_MAX = "scout.retry.max"
WISH_TOWNS = "scout.wish.towns"
WISH_PRICE = "scout.wish.price_max"
WISH_ROOMS = "scout.wish.rooms_min"
WISH_SURFACE = "scout.wish.surface_min"
WISH_MUST = "scout.wish.must"
WISH_KEYS = {"towns": WISH_TOWNS, "price_max": WISH_PRICE, "rooms_min": WISH_ROOMS, "surface_min": WISH_SURFACE,
             "must": WISH_MUST}
ROADS_ENABLED = "scout.roads.enabled"
TASTE_KEYS = {"plus": "scout.tastes.plus", "minus": "scout.tastes.minus", "neutral": "scout.tastes.neutral"}
PLACES = "themis.personal.places"

DEFAULT_SENDERS = ["nonrispondere@idealista.it", "noreply@notifiche.immobiliare.it"]  # external-name: the site's own address

settings = SettingsClient("scout").follow_personal()      # owner language for fixed texts (i18n)
settings.declare([
    setting(WISH_TOWNS, "Where you look for a house", "list", [], group="What you look for", order=-10,
            help="Towns, quarters or regions, one per line. Empty = anywhere."),
    setting(WISH_PRICE, "Highest price", "int", 0, group="What you look for", min=0, max=100_000_000, unit="€",
            order=-9, help="Houses that cost more are kept apart. 0 = no limit."),
    setting(WISH_ROOMS, "Fewest rooms", "int", 0, group="What you look for", min=0, max=20, order=-8,
            help="Houses with fewer rooms are kept apart. 0 = any."),
    setting(WISH_SURFACE, "Smallest surface", "int", 0, group="What you look for", min=0, max=5000, unit="m²",
            order=-7, help="Smaller houses are kept apart. 0 = any."),
    setting(WISH_MUST, "What it should have", "list", [], group="What you look for", order=-6,
            options=[("balcony", "Balcony or terrace"), ("lift", "Lift"), ("parking", "Garage or parking space"),
                     ("upstairs", "Not on the ground floor")],
            help="Houses that have these things come first; what the listing does not say is a question for the agency."),
    setting(TASTE_KEYS["plus"], "What is a plus for you", "list", [], group="Your tastes", order=-5,
            help="Things that count in favour of a house, one per line (for example: afternoon sun). The opinion on every house follows them."),
    setting(TASTE_KEYS["minus"], "What is a minus for you", "list", [], group="Your tastes", order=-4,
            help="Things that count against a house, one per line."),
    setting(TASTE_KEYS["neutral"], "What does not count for you", "list", [], group="Your tastes", order=-3,
            help="Things that are no reason for you, neither in favour nor against, one per line."),
    setting(ROADS_ENABLED, "Real distances along the streets", "bool", False, group="Distances", order=0,
            help="For the house you open: how long it takes to your places and to the nearest shops and services. The positions, never the names, go to free services on OpenStreetMap data (routing.openstreetmap.de and overpass-api.de), that keep a log of the requests; your places are rounded to about 100 metres."),
    setting(MAIL_SENDERS, "Listing senders", "list", list(DEFAULT_SENDERS), group="Email check",
            order=1,
            help="Addresses (or domains) of the real estate portals: their emails reach House hunt as soon as they arrive. Ignored if you set custom email searches."),
    setting(MAIL_FILTER_QUERIES, "Custom email searches", "list", [], group="Email check",
            order=2, advanced=True,
            help="Explicit email searches (one per line, e.g. FROM \"address\"). If empty the senders are used."),
    setting(BATCH_MIN_SIZE, "Fewest emails to start", "int", 1, group="Listing extraction", min=1, max=50,
            order=10, advanced=True,
            help="Waits to have at least this many new emails before extracting the listings.", technical=True),
    setting(BATCH_MAX_SIZE, "Emails per model call", "int", 5, group="Listing extraction", min=1, max=50,
            order=11, advanced=True,
            help="How many emails it sends together to the model. Higher = fewer but longer calls.", technical=True),
    setting(BATCH_DEBOUNCE, "Wait to collect emails", "int", 45, group="Listing extraction", min=0, max=600,
            unit="s", order=12, advanced=True,
            help="Before extracting it waits a moment to collect emails that arrived almost together (0 = at once).", technical=True),
    setting(BATCH_COOLDOWN, "Pause between one group and the next", "int", 15, group="Listing extraction", min=0,
            max=600, unit="s", order=13, advanced=True,
            help="Pause between two model calls, so as not to exceed quota limits.", technical=True),
    setting(LLM_TIMEOUT, "Longest extraction time", "int", 120, group="Listing extraction", min=10, max=900,
            unit="s", order=14, advanced=True,
            help="How long to wait for the model's answer for a group of emails before trying the next.", technical=True),
    setting(RETRY_FIRST, "First new try", "int", 30, group="Listing extraction", min=5, max=1440, unit="min",
            order=15, advanced=True,
            help="When the model could not read some emails, after how long they are read again (then the time doubles at each try).", technical=True),
    setting(RETRY_MAX, "Longest wait between tries", "int", 360, group="Listing extraction", min=5, max=10080,
            unit="min", order=16, advanced=True,
            help="Longest time between two new tries of emails still waiting to be read.", technical=True),
    setting(RECONCILE_EVERY_CYCLES, "Reconciliation every N cycles", "int", 1, group="Data maintenance",
            min=0, max=100, order=20, advanced=True,
            help="Every how many cycles the saved properties are checked again (position, dates, link). 0 = never.", technical=True),
    setting(ENRICHMENT_ENABLED, "Enrich from the listing page", "bool", True, group="Data maintenance",
            order=21,
            help="Opens the listing page to complete description and address and retries the ones left half done."),
    setting(DISCARDED_DAYS, "Keep discarded houses", "int", 30, group="Data maintenance", min=0, max=3650, unit="days",
            order=22, help="After this many days a discarded house leaves the page for good, and does not come back with the next emails. 0 = never."),
    setting(NOTIFY_ENABLED, "New houses", "bool", True, group="Notifications", order=29,
            help="A notice for every new house that looks like the ones you want, and when one gets cheaper."),
    # Same key as hestia_common.reminders.voice_setting: off, a list of houses reads badly aloud.
    setting(NOTIFY_VOICE, "Notifications by voice too", "bool", False, group="Notifications", order=30,
            help="Besides the text you get a voice message (Telegram) or a play button (site) for new houses."),
]).declare_log_level()


def _as_list(value, sep: str) -> list[str]:
    items = value.split(sep) if isinstance(value, str) else (value or [])
    return [str(i).strip() for i in items if str(i).strip()]


def wish() -> Wish:
    """What the owner looks for, from the settings (nothing set = every house is one to look at)."""
    must = [m for m in _as_list(settings.get(WISH_MUST), ",") if m in MUSTS]
    return Wish(towns=tuple(_as_list(settings.get(WISH_TOWNS), ",")), price_max=get_int(WISH_PRICE, 0),
                rooms_min=get_int(WISH_ROOMS, 0), surface_min=get_int(WISH_SURFACE, 0), must=tuple(must))


def tastes() -> dict[str, list[str]]:
    """What counts for the owner: ``{plus, minus, neutral}``, each a list of topics."""
    return {side: _as_list(settings.get(key), "\n") for side, key in TASTE_KEYS.items()}


def set_taste(about: str, side: str, reason: str) -> bool:
    """``about`` goes in ``side`` (plus | minus | neutral) and leaves the others; no side = forgotten."""
    topic = " ".join(about.split())
    now = tastes()
    for name in sorted(TASTE_KEYS, key=lambda n: n != side):            # the new place first: a failure half way loses nothing
        rows = [t for t in now[name] if t.casefold() != topic.casefold()] + ([topic] if name == side else [])
        if rows != now[name]:
            if not settings.put(TASTE_KEYS[name], rows, reason=reason):
                return False
            settings.took(TASTE_KEYS[name], rows)
    return True


def mail_rule_parts() -> tuple[list[str], list[str]]:
    """``(senders, queries)`` of Scout's Iris subscription: explicit searches win over the sender list."""
    explicit = _as_list(settings.get(MAIL_FILTER_QUERIES), "||")
    if explicit:
        return [], explicit
    return _as_list(settings.get(MAIL_SENDERS), ","), []


def get_int(key: str, floor: int | None = None) -> int:
    """Integer setting, clamped to ``floor``; bad value → declared default."""
    try:
        value = int(settings.get(key))
    except (TypeError, ValueError):
        value = int(settings._defs[key]["default"])
    return max(floor, value) if floor is not None else value
