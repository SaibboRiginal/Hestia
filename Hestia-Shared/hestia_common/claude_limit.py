"""The limit of a Claude subscription, as its own program says it (one place for whoever calls it).

«You've hit your 5-hour limit · resets 4:20pm (Europe/Rome)», «You've hit your weekly limit · resets Dec 27, 9am (UTC)»,
the older «Claude AI usage limit reached|1734627600». The access is good: the program answered who it is, only not now.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_REACHED = re.compile(r"hit your [\w -]{0,30}limit|usage limit|limit reached|out of (?:extra )?usage", re.I)
_EPOCH = re.compile(r"limit reached\|(\d{10})")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_RESETS = re.compile(r"resets (?:at )?(?:([a-z]{3})[a-z]{0,6} (\d{1,2}),? (?:at )?)?(\d{1,2})(?::(\d\d))? ?(am|pm)(?: \(([\w/+-]{1,40})\))?", re.I)


def reached(text: str) -> bool:
    return bool(_REACHED.search(str(text or "")))


def resets_at(text: str, now: float | None = None) -> float:
    """When it answers again (epoch), 0 when the message does not say it."""
    text = str(text or "")
    epoch = _EPOCH.search(text)
    if epoch:
        return float(epoch.group(1))
    found = _RESETS.search(text)
    if not found:
        return 0.0
    month, day, hour, minute, half, zone = found.groups()
    try:
        tz = ZoneInfo(zone) if zone else datetime.now().astimezone().tzinfo
    except (KeyError, OSError, ValueError):
        tz = timezone.utc
    here = datetime.fromtimestamp(now, tz) if now is not None else datetime.now(tz)
    try:
        at = here.replace(hour=int(hour) % 12 + (12 if half.lower() == "pm" else 0), minute=int(minute or 0), second=0, microsecond=0)
        if month:
            at = at.replace(month=_MONTHS.index(month.lower()) + 1, day=int(day))
            if at < here - timedelta(days=1):                 # said in December about January
                at = at.replace(year=at.year + 1)
        elif at <= here:
            at += timedelta(days=1)
    except ValueError:
        return 0.0
    return at.timestamp()
