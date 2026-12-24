"""Chronos notification worker — proactive calendar reminders via Hermes.

Background thread started at FastAPI startup.  Every ``chronos.reminders.poll_seconds``
(Themis setting, default 300 = 5 minutes, re-read each iteration) it:

  1. Reads upcoming events from Archive for the next ``chronos.reminders.look_ahead_hours``
     (Themis setting, default 26).
  2. For each event, determines which notification bucket applies:
       • "1d"  — event starts in ≤ look-ahead hours and > 2h 10m
       • "2h"  — event starts in ≤ 2h 10m and > 35m
       • "30m" — event starts in ≤ 35m and > 0m (i.e. hasn't passed yet)
  3. Sends a Hermes notification if that bucket hasn't been sent yet for
     this event (tracked via ``last_notified_bucket`` in Archive).
  4. Marks the bucket as sent in Archive.

Nag control:
  • ``nag_enabled=False`` on a CalendarItem suppresses all notifications.
  • The user can toggle nag via ``PATCH /api/calendar/items/{id}/nag`` on Archive,
    or by saying "stop nagging me about [event title]" to Oracle (which calls
    that endpoint).  A future preference store will allow domain-level rules.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from core import archive_client, hermes_client
from core import chronos_settings as CS
from hestia_common.i18n import month_name, t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_chronos.notification_worker")

# ─────────────────────────────────────────────────────────────────────────────
#  Configuration (Themis settings, read at use time)
# ─────────────────────────────────────────────────────────────────────────────


def _poll_seconds() -> int:
    try:
        return max(30, int(CS.settings.get(CS.REMINDERS_POLL)))
    except (TypeError, ValueError):
        return 300


def _look_ahead_hours() -> float:
    try:
        return max(3.0, float(CS.settings.get(CS.REMINDERS_LOOK_AHEAD_HOURS)))
    except (TypeError, ValueError):
        return 26.0


# Bucket thresholds in minutes (upper boundary — lower boundary is the next bucket);
# the "1d" upper boundary is the look-ahead setting.
_BUCKET_30M_MAX_MINUTES = 35.0
_BUCKET_2H_MAX_MINUTES = 130.0     # 2h 10m


def _heading(bucket: str, start: datetime | None, now: datetime) -> str:
    """How far it really is: an event written in the morning for the evening is not «tomorrow»."""
    if bucket == "now" or start is None:
        return tr("Reminder")
    minutes = (start - now).total_seconds() / 60
    if bucket in ("30m", "2h"):
        return tr("Reminder — in 2 hours") if minutes > 95 else tr("Reminder — in {0} minutes", max(5, round(minutes / 5) * 5))
    days = (start.astimezone(_tz()).date() - now.astimezone(_tz()).date()).days
    if days < 1:
        return tr("Reminder — today")
    return tr("Reminder — tomorrow") if days == 1 else tr("Reminder — in {0} days", days)


# ─────────────────────────────────────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _determine_bucket(minutes_until: float) -> str | None:
    """Return the notification bucket for an event starting ``minutes_until`` minutes from now."""
    if minutes_until <= 0:
        return None   # already started
    if minutes_until <= _BUCKET_30M_MAX_MINUTES:
        return "30m"
    if minutes_until <= _BUCKET_2H_MAX_MINUTES:
        return "2h"
    if minutes_until <= _look_ahead_hours() * 60:
        return "1d"
    return None


def _reminder_due(minutes_until: float) -> str | None:
    """A reminder of the owner is told once, at its time: the check closest to it, or the first one after."""
    return "now" if -60 <= minutes_until <= _poll_seconds() / 120 else None


def _tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo(os.getenv("TZ") or "Europe/Rome")


def _morning_of(start: datetime) -> datetime:
    """A reminder without a time is told at nine in the morning of its day (stored as midnight UTC)."""
    day = start.astimezone(timezone.utc).date()
    return datetime(day.year, day.month, day.day, 9, tzinfo=_tz())


def _format_datetime(iso_str: str) -> str:
    """Date/time in the owner's language and timezone (container ``TZ``, default
    Europe/Rome).  Stored values are often UTC: showing them raw was 1-2h off."""
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        if len(str(iso_str)) == 10:            # all-day: date only
            return tr("{0} {1} {2} (all day)", dt.day, month_name(dt.month), dt.year)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone(_tz())
        return f"{local.day} {month_name(local.month)} {local.year}, {local:%H:%M}"
    except Exception:
        return str(iso_str)


def _build_notification(item: dict, bucket: str, start_dt: datetime | None = None, now: datetime | None = None) -> str:
    """Build an HTML notification message for a calendar event."""
    from html import escape   # user content in Telegram HTML must be escaped

    heading = _heading(bucket, start_dt, now or datetime.now(timezone.utc))
    title = escape(str(item.get("title") or tr("Event")))
    start = item.get("start_at", "")
    location = escape(str(item.get("location") or ""))
    description = escape(str(item.get("description") or ""))
    kind_icons = {"event": "🗓️", "task": "✅", "reminder": "⏰"}
    icon = kind_icons.get(item.get("kind", "event"), "🗓️")

    lines = [
        f"{icon} <b>{escape(heading)}</b>",
        f"<b>{title}</b>",
    ]
    if start:
        lines.append(f"🕐 {_format_datetime(str(start)[:10] if item.get('all_day') else start)}")
    if location:
        lines.append(f"📍 {location}")
    if description:
        snippet = description[:200].strip()
        if len(description) > 200:
            snippet += "…"
        lines.append(f"\n{snippet}")

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
#  Worker loop
# ─────────────────────────────────────────────────────────────────────────────


def _run_loop() -> None:
    logger.info(
        "event=notify_worker_started_poll_every [NOTIFY] Worker started — poll every %ds, look-ahead %.0fh",
        _poll_seconds(),
        _look_ahead_hours(),
    )
    while True:
        try:
            _tick()
        except Exception as exc:
            logger.error("event=notify_unhandled_error_tick [NOTIFY] Unhandled error in tick: %s", exc)
        time.sleep(_poll_seconds())


def _tick() -> None:
    now = datetime.now(timezone.utc)
    look_ahead = now + timedelta(hours=_look_ahead_hours())

    items = archive_client.list_upcoming(
        from_time=(now - timedelta(hours=12)).isoformat(),      # a reminder of the day, or one between two checks
        to_time=look_ahead.isoformat(),
        nag_enabled=True,
        limit=500,
    )

    if not items:
        logger.debug("event=notify_upcoming_nag_enabled_items [NOTIFY] No upcoming nag-enabled items found")
        return

    sent = 0
    for item in items:
        start_iso = item.get("start_at")
        if not start_iso:
            continue

        try:
            start_dt = datetime.fromisoformat(start_iso)
        except ValueError:
            continue

        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=timezone.utc)

        if item.get("all_day"):
            start_dt = _morning_of(start_dt)
        minutes_until = (start_dt - now).total_seconds() / 60.0
        bucket = _reminder_due(minutes_until) if item.get("kind") == "reminder" else _determine_bucket(minutes_until)
        if item.get("all_day") and bucket in ("2h", "30m"):
            continue                          # a whole day has no hour to count down to: the day before is enough
        if bucket is None:
            continue

        last_bucket = item.get("last_notified_bucket")
        # Priority order: "30m" > "2h" > "1d"
        bucket_priority = {"now": 4, "30m": 3, "2h": 2, "1d": 1}
        if last_bucket and bucket_priority.get(last_bucket, 0) >= bucket_priority.get(bucket, 0):
            # Already sent this bucket or a more urgent one — skip.
            continue

        message = _build_notification(item, bucket, start_dt, now)
        event_payload = {**item, "_message": message, "_bucket": bucket}
        ok = hermes_client.publish_event(
            domain="calendar",
            event_type="calendar.reminder",
            entity_id=str(item.get("id", "")),
            payload=event_payload,
        )
        if ok:
            archive_client.mark_notified(item["id"], bucket)
            sent += 1
            logger.info(
                "event=notify_sent_bucket_item_id_title [NOTIFY] Sent bucket=%s for item_id=%s title=%r",
                bucket,
                item["id"],
                item.get("title", ""),
            )
        else:
            logger.warning(
                "event=notify_failed_send_bucket_item_id [NOTIFY] Failed to send bucket=%s for item_id=%s",
                bucket,
                item["id"],
            )

    if sent:
        logger.info("event=notify_tick_complete_notification_sent [NOTIFY] Tick complete — %d notification(s) sent", sent)


# ─────────────────────────────────────────────────────────────────────────────
#  Public start helper
# ─────────────────────────────────────────────────────────────────────────────


def start() -> None:
    """Start the notification worker in a daemon thread."""
    t = threading.Thread(
        target=_run_loop, name="chronos-notify-worker", daemon=True)
    t.start()
    logger.info("event=notify_daemon_thread_started [NOTIFY] Daemon thread started")
