from datetime import datetime, timedelta, timezone

import pytest

from chesttracker.engine.session import MatchSession


def _wall(second: int = 0) -> datetime:
    return datetime(2026, 12, 2, 12, 0, second, tzinfo=timezone.utc)


def test_timer_pace_and_locked_time_to_goal():
    match = MatchSession(goal=30)
    assert match.elapsed(5) == 0
    assert match.start(0.0, _wall())
    assert not match.start(1.0, _wall())
    for index in range(1, 30):
        assert match.add_chest(float(index)) is False
    assert match.goal_time is None
    assert match.add_chest(30.0) is True
    assert match.goal_time == pytest.approx(30.0)
    assert match.goal_met
    assert match.add_chest(45.0) is False
    assert match.goal_time == pytest.approx(30.0)
    assert match.elapsed(90.0) == pytest.approx(90.0)
    assert match.pace(60.0) == pytest.approx(31 / 1.0)
    assert match.remove_chest()
    assert match.count == 30
    assert match.goal_time == pytest.approx(30.0)
    assert match.remove_chest()
    assert match.count == 29
    assert match.goal_time is None
    assert not match.goal_met


def test_lowering_the_goal_locks_the_earlier_chest():
    match = MatchSession(goal=30)
    match.start(0.0, _wall())
    for index in range(1, 11):
        match.add_chest(float(index))
    match.set_goal(10)
    assert match.goal_time == pytest.approx(10.0)
    match.set_goal(30)
    assert match.goal_time is None


def test_end_freezes_the_clock_and_reset_starts_it_over():
    match = MatchSession()
    match.start(10.0, _wall())
    match.add_chest(12.0)
    duration = match.mark_ended(25.0)
    assert duration == pytest.approx(15.0)
    assert match.elapsed(100.0) == pytest.approx(15.0)
    assert not match.active
    match.start(100.0, _wall() + timedelta(seconds=100))
    match.reset_progress(110.0, _wall())
    assert match.active
    assert match.count == 0
    assert match.elapsed(116.0) == pytest.approx(6.0)
    match.clear()
    assert match.elapsed(200.0) == 0
