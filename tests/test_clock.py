from datetime import datetime, timezone

from chesttracker.clock import (
    format_clock,
    format_count,
    format_optional_clock,
    format_pace,
    format_seconds,
    format_when,
    isoformat,
)


def test_clock_formats_minutes_and_hours():
    assert format_clock(0) == "00:00"
    assert format_clock(252) == "04:12"
    assert format_clock(3661) == "1:01:01"
    assert format_clock(-4) == "00:00"


def test_pace_and_count_labels():
    assert format_count(18, 30) == "18 / 30"
    assert format_count(30, 30, goal_met=True) == "30"
    assert format_count(33, 30, goal_met=True) == "33"
    assert format_pace(4.26, 60, 4) == "4.3/min"
    assert format_pace(10, 0.2, 1) == "—"
    assert format_pace(0, 30, 0) == "—"
    assert format_optional_clock(None) == "—"
    assert format_optional_clock(90) == "01:30"
    assert format_seconds(None) == "—"
    assert format_seconds(3.25, 1) == "3.2" or format_seconds(3.25, 1) == "3.3"


def test_format_when_is_stable_in_a_chosen_zone():
    moment = datetime(2026, 12, 2, 16, 5, tzinfo=timezone.utc)
    assert format_when(moment.isoformat(), tz=timezone.utc) == "Dec 2, 2026  4:05 PM"
    assert isoformat(moment) == "2026-12-02T16:05:00+00:00"
