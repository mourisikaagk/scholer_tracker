"""Turns a stored notice row into what the student actually needs to see:
one clear state, one short label, and how many days are left.

The STORED status only records what the provider said (active / revised / closed /
withdrawn). Whether a deadline has *passed* is worked out here, at display time,
so no alert spam is produced when a date simply lapses.
"""
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from . import timeutil

# Order used when sorting "nearest deadline first"
STATE_ORDER = {"urgent": 0, "soon": 1, "open": 2, "tba": 3, "review": 4, "closed": 5, "withdrawn": 6}
OPEN_STATES = ("urgent", "soon", "open")

# Text + colour class of the small status pill on a card
STATUS_PILL = {
    "open": ("ACTIVE", "open"), "soon": ("CLOSING SOON", "soon"), "urgent": ("CLOSING SOON", "urgent"),
    "tba": ("DATE TBC", "tba"), "review": ("NEEDS REVIEW", "review"),
    "closed": ("CLOSED", "closed"), "withdrawn": ("WITHDRAWN", "withdrawn"),
}


def days_until(due_at: Optional[str], tz_name: Optional[str], now: datetime) -> Optional[float]:
    iso = timeutil.to_utc_iso(due_at, tz_name) if due_at else ""
    if not iso:
        return None
    return (datetime.fromisoformat(iso) - now).total_seconds() / 86400


def decorate(notice: Dict[str, Any], display_tz: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    n = dict(notice)
    days = days_until(n.get("due_at"), n.get("timezone"), now)
    status = n.get("notice_status", "active")

    if status == "withdrawn":
        state = "withdrawn"
    elif status == "closed" or (days is not None and days < 0):
        state = "closed"
    elif status == "needs_review":
        state = "review"
    elif days is None:
        state = "tba"
    elif days <= 7:
        state = "urgent"
    elif days <= 30:
        state = "soon"
    else:
        state = "open"

    due_text = timeutil.format_nice(n.get("due_at"), n.get("timezone"), display_tz)
    if state in OPEN_STATES:
        whole = int(days)
        label = "Closes today" if whole == 0 else ("1 day left" if whole == 1 else f"{whole} days left")
    elif state == "closed":
        label = "Closed"
    elif state == "withdrawn":
        label = "Withdrawn"
    elif state == "review":
        label = "Needs review"
    else:
        label = "Date to be confirmed"

    n.update({
        "state": state,
        "state_label": label,
        "days_left": None if days is None else int(days),
        "due_text": due_text,
        "source_due_text": timeutil.format_nice(n.get("due_at"), n.get("timezone"), n.get("timezone")),
        "due_utc": timeutil.to_utc_iso(n.get("due_at"), n.get("timezone")) if n.get("due_at") else "",
        "is_open": state in OPEN_STATES,
        "status_pill": STATUS_PILL[state][0],
        "status_class": STATUS_PILL[state][1],
    })
    return n


def sort_notices(items: List[Dict[str, Any]], mode: str) -> List[Dict[str, Any]]:
    if mode == "due_asc":
        return sorted(items, key=lambda n: (STATE_ORDER[n["state"]],
                                            n["days_left"] if n["state"] in OPEN_STATES else -(n["days_left"] or 0)))
    if mode == "due_desc":
        return sorted(items, key=lambda n: (STATE_ORDER[n["state"]], -(n["days_left"] or 0)))
    return items   # captured_desc / other: keep the database order


def summarise(items: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    counts = {"total": 0, "open": 0, "closing_soon": 0, "closed": 0, "tba": 0, "revised": 0}
    for n in items:
        counts["total"] += 1
        if n["state"] in OPEN_STATES:
            counts["open"] += 1
        if n["state"] in ("urgent", "soon"):
            counts["closing_soon"] += 1
        if n["state"] == "closed":
            counts["closed"] += 1
        if n["state"] == "tba":
            counts["tba"] += 1
        if n.get("notice_status") == "revised":
            counts["revised"] += 1
    return counts
