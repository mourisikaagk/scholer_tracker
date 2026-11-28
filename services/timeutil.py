"""Timezone helpers shared by the web layer and the tests."""
from datetime import datetime, timezone
from typing import Optional
from dateutil import tz as dtz

ALLOWED_DISPLAY_TZ = ("Asia/Kolkata", "UTC", "America/New_York", "Europe/London", "Asia/Tokyo", "Australia/Sydney")


def _zone(name: Optional[str]):
    if not name or name.upper() == "UTC":
        return timezone.utc
    return dtz.gettz(name) or timezone.utc


def to_utc_iso(due_at: Optional[str], source_tz: Optional[str]) -> str:
    """Deadline (naive or aware ISO) + the source's timezone -> UTC ISO string. '' if unknown/invalid."""
    if not due_at:
        return ""
    try:
        dt = datetime.fromisoformat(due_at)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_zone(source_tz))
        return dt.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError):
        return ""


def format_in_tz(due_at: Optional[str], source_tz: Optional[str], display_tz: Optional[str]) -> str:
    """Deadline rendered as 'YYYY-MM-DD HH:MM' in the viewer's display timezone ('TBA' when unknown)."""
    utc_iso = to_utc_iso(due_at, source_tz)
    if not utc_iso:
        return "TBA"
    return datetime.fromisoformat(utc_iso).astimezone(_zone(display_tz)).strftime("%Y-%m-%d %H:%M")


def format_nice(due_at: Optional[str], source_tz: Optional[str], display_tz: Optional[str]) -> str:
    """Friendly form for cards: '20 Oct 2026, 16:00 IST'. Empty string when the deadline is unknown."""
    utc_iso = to_utc_iso(due_at, source_tz)
    if not utc_iso:
        return ""
    dt = datetime.fromisoformat(utc_iso).astimezone(_zone(display_tz))
    return f"{dt.day} {dt.strftime('%b %Y, %H:%M')} {dt.tzname() or ''}".strip()
