"""Chest cues, ammo-box rejection, and the +1 tap."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from chesttracker.engine.tracker import Tracker
from chesttracker.engine.vision import classify_cue, score_template
from chesttracker.settings import Settings


def _wall() -> datetime:
    return datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)


def _mark(kind: str) -> np.ndarray:
    image = np.zeros((28, 64, 3), dtype=np.uint8)
    image[:, :] = (18, 18, 22)
    if kind == "chest":
        image[4:24, 8:56] = (45, 190, 235)
        image[8:16, 12:24] = (250, 250, 250)
        image[14:20, 30:52] = (15, 30, 70)
    else:
        image[3:25, 4:20] = (230, 170, 30)
        image[6:22, 24:60] = (70, 60, 210)
        image[10:14, 30:54] = (255, 255, 255)
    return image


def _frame(mark: np.ndarray) -> np.ndarray:
    frame = np.full((90, 140, 3), 12, dtype=np.uint8)
    frame[30:58, 40:104] = mark
    return frame


def test_classify_cue_prefers_a_clear_chest_and_rejects_a_close_ammo_box():
    assert classify_cue(0.93, 0.20, 0.80, 0.05) == "chest"
    assert classify_cue(0.95, 0.80, 0.80, 0.05) == "chest"
    assert classify_cue(0.86, 0.91, 0.80, 0.05) == "ignore"
    assert classify_cue(0.90, 0.87, 0.80, 0.05) == "ignore"
    assert classify_cue(0.40, 0.30, 0.80, 0.05) == "none"
    assert classify_cue(0.90, -1.0, 0.80, 0.05) == "chest"


def test_real_frames_separate_chest_popups_from_ammo_boxes():
    chest = _mark("chest")
    ammo = _mark("ammo")
    chest_frame = _frame(chest)
    ammo_frame = _frame(ammo)
    chest_on_chest = score_template(chest_frame, chest)
    ammo_on_chest = score_template(chest_frame, ammo)
    chest_on_ammo = score_template(ammo_frame, chest)
    ammo_on_ammo = score_template(ammo_frame, ammo)
    assert classify_cue(chest_on_chest, ammo_on_chest, 0.80, 0.05) == "chest"
    assert classify_cue(chest_on_ammo, ammo_on_ammo, 0.80, 0.05) == "ignore"


def test_broken_chest_counts_from_the_screen_with_no_key_hold():
    tracker = Tracker(Settings(mode="hybrid"))
    tracker.screen_verification = True
    tracker.start(0.0, _wall())
    result = tracker.on_screen_reading(0.94, 0.15, 1.5)
    assert result is not None
    assert result.source == "screen"
    assert tracker.session.count == 1
    assert tracker.hold.held is False
    assert tracker.screen_cue == "chest"


def test_ammo_box_is_rejected_on_screen_and_during_an_interact_hold():
    hybrid = Tracker(Settings(mode="hybrid"))
    hybrid.screen_verification = True
    hybrid.start(0.0, _wall())
    assert hybrid.on_screen_reading(0.86, 0.93, 1.0) is None
    assert hybrid.session.count == 0
    assert hybrid.screen_cue == "ignore"
    hybrid.hold_down(1.2)
    assert hybrid.hold_up(1.7) is None
    assert hybrid.last_hold is not None
    assert hybrid.last_hold.reason == "ammo box"
    assert hybrid.session.count == 0

    screen = Tracker(Settings(mode="screen"))
    screen.start(0.0, _wall())
    assert screen.on_screen_reading(0.88, 0.90, 2.0) is None
    assert screen.session.count == 0

    verified = Tracker(Settings(mode="hybrid"))
    verified.screen_verification = True
    verified.start(0.0, _wall())
    verified.hold_down(1.0)
    assert verified.hold_up(1.5) is None
    assert verified.last_hold is not None
    assert verified.last_hold.reason == "not a chest"


def test_plus_one_starts_the_match_and_is_not_blocked_by_cooldown():
    tracker = Tracker(Settings())
    first = tracker.add_one(0.0, _wall())
    assert tracker.session.active
    assert first.count == 1
    assert tracker.session.elapsed(4.0) == pytest.approx(4.0)

    screen = tracker.on_screen_score(0.96, 0.4)
    assert screen is not None
    assert tracker.session.count == 2

    tapped = tracker.add_one(0.6, _wall())
    assert tapped.count == 3
    tracker.on_screen_score(0.05, 0.7)
    later = tracker.on_screen_score(0.96, 1.5)
    assert later is not None
    assert tracker.session.count == 4


def test_plus_one_keeps_counting_past_thirty_without_moving_the_locked_time():
    tracker = Tracker(Settings())
    tracker.start(0.0, _wall())
    for moment in range(1, 34):
        tracker.add_one(float(moment), _wall())
    assert tracker.session.count == 33
    assert tracker.session.goal_met
    assert tracker.session.goal_time == pytest.approx(30.0)
    record = tracker.end(40.0, _wall() + timedelta(seconds=40))
    assert record is not None
    assert record.chests == 33
    assert record.goal_met
    assert record.time_to_goal_s == pytest.approx(30.0)
    assert len(record.chest_timestamps) == 33
    assert record.chest_timestamps[29] == pytest.approx(30.0)
    assert record.chest_timestamps[-1] == pytest.approx(33.0)
