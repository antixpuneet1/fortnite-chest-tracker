import pytest

from chesttracker.engine.debounce import Debouncer
from chesttracker.engine.edge import RisingEdge
from chesttracker.engine.holds import HoldTracker, classify_hold


def test_debounce_blocks_until_the_cooldown_elapses():
    gate = Debouncer(1.0)
    assert gate.allow(10.0)
    assert not gate.allow(10.5)
    assert not gate.allow(10.999)
    assert gate.allow(11.0)
    gate.stamp(20.0)
    assert not gate.allow(20.5)
    gate.reset()
    assert gate.allow(20.5)


def test_rising_edge_fires_once_while_the_prompt_stays_visible():
    edge = RisingEdge(0.8, 0.6)
    assert edge.update(0.2) is False
    assert edge.update(0.9) is True
    assert edge.update(0.95) is False
    assert edge.update(0.7) is False
    assert edge.update(0.4) is False
    assert edge.armed is True
    assert edge.update(0.85) is True
    assert edge.update(float("nan")) is False
    assert edge.armed is False


def test_rising_edge_rejects_a_low_threshold_above_the_high_one():
    with pytest.raises(ValueError):
        RisingEdge(0.4, 0.5)


def test_hold_window_classification():
    assert classify_hold(0.44, 0.45, 0.65) == "too short"
    assert classify_hold(0.45, 0.45, 0.65) == "counted"
    assert classify_hold(0.65, 0.45, 0.65) == "counted"
    assert classify_hold(0.66, 0.45, 0.65) == "too long"


def test_hold_tracker_ignores_repeats_and_reports_one_duration():
    hold = HoldTracker(0.45, 0.65)
    hold.on_down(1.0)
    hold.on_down(1.1)
    assert hold.on_up(1.5) == pytest.approx(0.5)
    assert hold.on_up(1.8) is None
    hold.on_down(3.0)
    hold.cancel()
    assert hold.on_up(3.4) is None
