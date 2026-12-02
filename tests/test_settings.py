import json

import pytest

from chesttracker.geom import Region
from chesttracker.settings import Settings, clamp_hold_pair, key_conflicts


def test_hold_pair_keeps_the_default_window_and_repairs_an_inverted_one():
    assert clamp_hold_pair(0.45, 0.65) == (0.45, 0.65)
    low, high = clamp_hold_pair(1.2, 0.4)
    assert low < high


def test_settings_roundtrip_and_clamps(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(
        goal=40,
        mode="screen",
        interact_key="G",
        min_hold_s=0.40,
        max_hold_s=1.10,
        region=Region(10, 20, 80, 40),
        overlay_x=12,
        overlay_y=18,
    )
    settings.hotkeys.calibrate = "f2"
    settings.save(path)
    loaded = Settings.load(path)
    assert loaded.goal == 40
    assert loaded.mode == "screen"
    assert loaded.interact_key == "g"
    assert loaded.min_hold_s == pytest.approx(0.40)
    assert loaded.max_hold_s == pytest.approx(1.10)
    assert loaded.region == Region(10, 20, 80, 40)
    assert loaded.hotkeys.calibrate == "f2"
    assert loaded.overlay_x == 12

    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    restored = Settings.load(broken)
    assert restored.goal == 30
    assert restored.mode == "hybrid"
    assert (tmp_path / "broken.bad.json").exists()

    wild = tmp_path / "wild.json"
    wild.write_text(
        json.dumps({"goal": 1, "mode": "nope", "capture_fps": 99, "match_threshold": 0.1}),
        encoding="utf-8",
    )
    clamped = Settings.load(wild)
    assert clamped.goal == 30
    assert clamped.mode == "hybrid"
    assert clamped.capture_fps == 12
    assert clamped.match_threshold == pytest.approx(0.50)


def test_overlay_starts_locked_and_windows_bom_settings_load(tmp_path):
    assert Settings().overlay_locked is True
    path = tmp_path / "settings.json"
    path.write_bytes(b'\xef\xbb\xbf{"goal": 35, "overlay_locked": false}\n')
    loaded = Settings.load(path)
    assert loaded.goal == 35
    assert loaded.overlay_locked is False


def test_duplicate_keys_are_reported():
    settings = Settings()
    settings.hotkeys.plus = "e"
    messages = key_conflicts(settings)
    assert any("E" in message and "Interact" in message for message in messages)
    settings.hotkeys.plus = "f8"
    assert key_conflicts(settings) == []
