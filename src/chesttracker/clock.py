"""Display formatters for match time and pace."""

from __future__ import annotations

from datetime import datetime, tzinfo

_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def format_clock(seconds: float) -> str:
    """Format a duration as MM:SS, or H:MM:SS past an hour."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_pace(pace_per_min: float, elapsed_s: float, chests: int) -> str:
    if chests <= 0 or elapsed_s < 1:
        return "—"
    return f"{pace_per_min:.1f}/min"


def format_count(chests: int, goal: int, *, goal_met: bool = False) -> str:
    """Live chest total. `18 / 30` on the way to the milestone, then 31, 32, 33…"""
    if goal_met:
        return str(chests)
    return f"{chests} / {goal}"


def format_optional_clock(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    return format_clock(seconds)


def format_seconds(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}f}"


def format_when(iso_s: str, tz: tzinfo | None = None) -> str:
    moment = datetime.fromisoformat(iso_s)
    if tz is not None:
        moment = moment.astimezone(tz)
    else:
        moment = moment.astimezone()
    hour = moment.hour % 12 or 12
    suffix = "AM" if moment.hour < 12 else "PM"
    month = _MONTHS[moment.month - 1]
    return f"{month} {moment.day}, {moment.year}  {hour}:{moment.minute:02d} {suffix}"


def isoformat(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return moment.isoformat(timespec="seconds")
