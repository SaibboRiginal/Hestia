"""Hecate settings declared to Themis (central settings).

Env keeps only secrets (the keys written by Hestia from Connections, tokens) and infrastructure (URLs, token/tunnel
files, OAuth flow mode/scopes).
"""
from __future__ import annotations

import sys
from pathlib import Path

try:
    from hestia_common.settings_client import SettingsClient, setting
except ModuleNotFoundError:  # local run outside the container: use the workspace copy
    _shared = Path(__file__).resolve().parents[3] / "Hestia-Shared"
    if str(_shared) not in sys.path:
        sys.path.insert(0, str(_shared))
    from hestia_common.settings_client import SettingsClient, setting

CALENDAR_BACKFILL_DAYS = "hecate.calendar.backfill_days"
ARCHIVE_ROUTE_TIMEOUT = "hecate.archive.route_timeout"
CALENDAR_WRITE_TIMEOUT = "hecate.archive.calendar_write_timeout"
AUTH_RECHECK_INTERVAL = "hecate.auth.recheck_interval"
ACTION_NOTIFY_COOLDOWN = "hecate.auth.notify_cooldown"
MAIL_WATCH_INTERVAL = "hecate.mail.watch_interval"
MAIL_SAFETY_INTERVAL = "hecate.mail.safety_interval"
WEATHER_CACHE_MINUTES = "hecate.weather.cache_minutes"
PERSONAL_PLACES = "themis.personal.places"
PHONE_HOME_WIFI = "hecate.phone.home_wifi"
PHONE_APPS = "hecate.phone.app"
GMAIL_PUSH_TOPIC = "hecate.gmail.push_topic"
GMAIL_PUSH_SUBSCRIPTION = "hecate.gmail.push_subscription"
MCP_SERVERS = "hecate.mcp.servers"     # == core.outbound.SERVERS

settings = SettingsClient("hecate")
settings.declare([
    setting(CALENDAR_BACKFILL_DAYS, "Past days to sync", "int", 7, group="Calendar",
            min=0, max=365, unit="days",
            help="How many days back I read from the calendars (Google/Outlook) at each sync. More days = more past events imported, slower sync."),
    setting(ARCHIVE_ROUTE_TIMEOUT, "Wait to save data", "int", 8, group="Archive",
            min=1, max=120, unit="s", advanced=True,
            help="How long I wait for the archive when I save data. If it is slow, raise it.", technical=True),
    setting(CALENDAR_WRITE_TIMEOUT, "Wait to save events", "int", 10, group="Archive",
            min=1, max=120, unit="s", advanced=True,
            help="How long I wait for the archive when I save a calendar event.", technical=True),
    setting(AUTH_RECHECK_INTERVAL, "Account access check", "int", 3600, group="alt::Account",
            min=0, max=86400, unit="s",
            help="How often I check again that Google/Outlook are still linked and, if not, I tell you again. 0 = only at startup."),
    setting(ACTION_NOTIFY_COOLDOWN, "Pause between identical notices", "int", 300, group="alt::Account",
            min=0, max=86400, unit="s", advanced=True,
            help="Shortest time between two identical notices (e.g. 'link Google again'), so you don't get duplicates.", technical=True),
    setting(MAIL_WATCH_INTERVAL, "New email check", "int", 900, group="Email", min=60, max=86400,
            unit="s",
            help="How often I look for new emails (one light check for all of {assistant}, then each email goes to the parts that use it). It is the default recurrence of the agenda job."),
    setting(MAIL_SAFETY_INTERVAL, "Safety check with Gmail push", "int", 21600, group="Email",
            min=300, max=86400, unit="s", advanced=True,
            help="When Gmail push notifications (Pub/Sub) are on, the periodic check is only a safety net and moves to this interval.", technical=True),
    setting(WEATHER_CACHE_MINUTES, "Weather forecast validity", "int", 30, group="Weather", min=5, max=360,
            unit="min", advanced=True,
            help="How long I reuse the forecast already downloaded for a place before asking again (the weather service updates the data about every hour).", technical=True),
    setting(PHONE_HOME_WIFI, "Home Wi-Fi", "list", [], group="Phone", options_source="/api/gateway/phone/wifi/options",
            help="The home Wi-Fi networks: when the phone is connected to one of these you are «home». Tick the phone's network once it has sent its state; none = the phone must say it itself."),
    setting(PHONE_APPS, "Apps to listen to", "list", [], group="Phone",
            help="Notifications from these apps (e.g. the bank, Satispay) go to the modules that use them, like expenses. Empty = all the phone sends."),
    # Set from the «Google» card (Connections), its optional instant notices: Settings shows a link to it.
    setting(GMAIL_PUSH_TOPIC, "Gmail instant notices: topic", "string", "", group="Email", editor="connection:hecate.google",
            advanced=True, help="The Google Cloud Pub/Sub topic Gmail writes to (projects/<project>/topics/<topic>)."),
    setting(GMAIL_PUSH_SUBSCRIPTION, "Gmail instant notices: subscription", "string", "", group="Email",
            editor="connection:hecate.google", advanced=True,
            help="The pull subscription Hestia reads (projects/<project>/subscriptions/<sub>)."),
    # Set from the «External MCP servers» card (Connections); the keys are HECATE_KEY_MCP_<NAME>.
    setting(MCP_SERVERS, "External MCP servers", "object", [], group="External services",
            editor="connection:hecate.external_mcp", advanced=True,
            help="Third-party MCP servers {assistant} can use: name and address of each one."),
]).declare_log_level().follow_personal()
