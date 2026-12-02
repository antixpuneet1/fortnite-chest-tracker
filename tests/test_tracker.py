from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from chesttracker.engine.tracker import Tracker
from chesttracker.engine.vision import score_template
from chesttracker.settings import Settings
from chesttracker.storage.history import HistoryStore


def _wall() -> datetime:
    return datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)


def _badge() -> np.ndarray:
    image = np.zeros((20, 40, 3), dtype=np.uint8)
    image[:, :] = (16, 16, 18)
    image[3:17, 4:36] = (30, 160, 220)
    image[7:13, 8:16] = (255, 255, 255)
    return image


def test_counter_keeps_climbing_after_thirty_and_history_keeps_every_chest():
    tracker = Tracker(Settings())
    tracker.start(0.0, _wall())
    result = None
    for moment in range(1, 34):
        result = tracker.manual_add(float(moment))
        assert result is not None
    assert tracker.session.count == 33
    assert tracker.session.goal_time == pytest.approx(30.0)
    assert tracker.session.goal_met
    assert result is not None and result.just_reached_goal is False
    assert tracker.celebration_id == 1
    assert tracker.session.timestamps == [float(moment) for moment in range(1, 34)]
    snap = tracker.snapshot(60.0)
    assert snap.chests == 33
    assert snap.pace_per_min == pytest.approx(33.0)
    record = tracker.end(60.0, _wall() + timedelta(seconds=60))
    assert record is not None
    assert record.chests == 33
    assert record.goal_met
    assert record.time_to_goal_s == pytest.approx(30.0)
    assert record.chest_timestamps == tuple(float(moment) for moment in range(1, 34))


def test_manual_counts_lock_time_to_30_and_keep_it():
    tracker = Tracker(Settings())
    assert tracker.manual_add(1.0) is None
    tracker.start(0.0, _wall())
    for moment in range(1, 31):
        result = tracker.manual_add(float(moment))
        assert result is not None
    assert result is not None
    assert result.just_reached_goal
    assert tracker.session.goal_time == pytest.approx(30.0)
    assert tracker.celebration_id == 1
    later = tracker.manual_add(45.0)
    assert later is not None
    assert later.just_reached_goal is False
    assert tracker.session.goal_time == pytest.approx(30.0)
    assert tracker.session.pace(60.0) == pytest.approx(31.0)
    assert tracker.manual_sub() == 30
    assert tracker.session.goal_time == pytest.approx(30.0)
    assert tracker.manual_sub() == 29
    assert tracker.session.goal_time is None
    record = tracker.end(90.0, _wall() + timedelta(seconds=90))
    assert record is not None
    assert record.chests == 29
    assert record.goal_met is False
    assert record.time_to_goal_s is None
    assert record.duration_s == pytest.approx(90.0)
    assert record.avg_seconds_per_chest == pytest.approx(90.0 / 29, abs=0.01)
    assert tracker.end(100.0, _wall()) is None


def test_thirty_key_holds_then_history_roundtrip(tmp_path):
    tracker = Tracker(Settings())
    tracker.start(0.0, _wall())
    last = None
    for index in range(30):
        moment = 2.0 + index * 2.0
        tracker.hold_down(moment)
        last = tracker.hold_up(moment + 0.5)
        assert last is not None
    assert last is not None and last.just_reached_goal
    expected = 2.0 + 29 * 2.0 + 0.5
    assert tracker.session.goal_time == pytest.approx(expected)
    tracker.hold_down(80.0)
    extra = tracker.hold_up(80.5)
    assert extra is not None and extra.just_reached_goal is False
    assert tracker.session.goal_time == pytest.approx(expected)
    record = tracker.end(90.0, _wall() + timedelta(seconds=90))
    assert record is not None and record.goal_met and record.chests == 31
    store = HistoryStore(tmp_path / "matches.sqlite3")
    store.add(record)
    summary = store.summary(30)
    assert summary.games == 1
    assert summary.best_time_s == pytest.approx(expected)
    assert summary.average_chests == pytest.approx(31)
    assert summary.goals_met == 1
    store.close()


def test_screen_and_key_share_one_count_per_chest():
    tracker = Tracker(Settings())
    tracker.start(0.0, _wall())
    assert tracker.on_screen_score(0.95, 1.0) is not None
    assert tracker.on_screen_score(0.96, 1.2) is None
    tracker.hold_down(1.15)
    assert tracker.hold_up(1.65) is None
    assert tracker.last_hold is not None
    assert tracker.last_hold.reason == "cooldown"
    assert tracker.session.count == 1
    assert tracker.on_screen_score(0.97, 5.0) is None
    assert tracker.on_screen_score(0.1, 5.2) is None
    second = tracker.on_screen_score(0.95, 6.4)
    assert second is not None
    assert tracker.session.count == 2


def test_screen_pipeline_uses_real_template_scores():
    template = _badge()
    frame = np.zeros((90, 120, 3), dtype=np.uint8)
    frame[20:40, 30:70] = template
    blank = np.full((90, 120, 3), 8, dtype=np.uint8)
    tracker = Tracker(Settings())
    tracker.start(0.0, _wall())
    assert tracker.on_screen_score(score_template(blank, template), 0.4) is None
    first = tracker.on_screen_score(score_template(frame, template), 1.0)
    assert first is not None
    assert tracker.on_screen_score(score_template(frame, template), 1.4) is None
    assert tracker.session.count == 1


def test_modes_pause_and_manual_cooldown():
    screen = Tracker(Settings(mode="screen"))
    screen.start(0.0, _wall())
    screen.hold_down(1.0)
    assert screen.hold_up(1.5) is None
    assert screen.last_hold is not None and screen.last_hold.reason == "screen only"
    assert screen.session.count == 0

    keys = Tracker(Settings(mode="key"))
    keys.start(0.0, _wall())
    assert keys.on_screen_score(0.99, 1.0) is None
    assert keys.session.count == 0

    hybrid = Tracker(Settings())
    hybrid.start(0.0, _wall())
    hybrid.pause(True)
    hybrid.hold_down(1.0)
    assert hybrid.hold_up(1.5) is None
    assert hybrid.last_hold is not None and hybrid.last_hold.reason == "paused"
    assert hybrid.on_screen_score(0.99, 2.0) is None
    added = hybrid.manual_add(2.2)
    assert added is not None and hybrid.session.count == 1
    assert hybrid.on_screen_score(0.2, 2.3) is None
    assert hybrid.on_screen_score(0.99, 2.4) is None
    assert hybrid.session.count == 1

    tuning = Tracker(Settings())
    tuning.hold_down(0.0)
    assert tuning.hold_up(0.2) is None
    assert tuning.last_hold is not None and tuning.last_hold.reason == "too short"
    tuning.hold_down(1.0)
    assert tuning.hold_up(1.5) is None
    assert tuning.last_hold is not None and tuning.last_hold.reason == "no match"
