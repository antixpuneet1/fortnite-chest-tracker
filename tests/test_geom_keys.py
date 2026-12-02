from chesttracker.geom import (
    Region,
    clamp_crop,
    fit_scale,
    format_region,
    screen_region,
    selection_from_points,
)
from chesttracker.keys import PressLatch, normalize_key, pretty_key


class _Key:
    def __init__(self, name=None, char=None):
        self.name = name
        self.char = char


def test_key_names_and_repeat_latch():
    assert normalize_key(_Key(name="F6")) == "f6"
    assert normalize_key(_Key(char="E")) == "e"
    assert normalize_key(_Key(char=" ")) == "space"
    assert normalize_key(_Key()) is None
    assert pretty_key("f12") == "F12"
    assert pretty_key("space") == "Space"
    latch = PressLatch()
    assert latch.press("e") is True
    assert latch.press("e") is False
    latch.release("e")
    assert latch.press("e") is True


def test_region_math_for_a_left_monitor_and_a_drag():
    region = screen_region((-1920, 0), 100, 80, 40, 20)
    assert region == Region(-1820, 80, 40, 20)
    assert format_region(region) == "40×20 at (-1820, 80)"
    assert format_region(None) == "Not set"
    assert clamp_crop(-5, -5, 30, 20, 100, 80) == (0, 0, 30, 20)
    assert clamp_crop(90, 70, 40, 40, 100, 80) is None
    assert selection_from_points(40, 10, 10, 40, 200, 100) == (10, 10, 30, 30)
    assert fit_scale(3840, 2160, 1000, 800) == pytest_min()
    assert fit_scale(800, 600, 1920, 1080) == 1.0


def pytest_min() -> float:
    return min(1000 / 3840, 800 / 2160, 1.0)
