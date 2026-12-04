"""Chest-sound fingerprint, hum and ammo rejection, and same-chest dedupe."""

from datetime import datetime, timezone

import numpy as np
import pytest

from chesttracker.engine.sound import (
    SAMPLE_RATE,
    SoundDetector,
    SoundTemplate,
    detection_enabled,
    extract_chest_template,
    pcm16_to_mono_float,
    resample_mono,
    threshold_for_sensitivity,
)
from chesttracker.engine.tracker import Tracker
from chesttracker.loopback import LoopbackError, choose_loopback_device
from chesttracker.settings import Settings

SR = SAMPLE_RATE


def _wall() -> datetime:
    return datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)


def _chest(scale: float = 0.7, seed: int = 7) -> np.ndarray:
    count = int(SR * 0.45)
    times = np.arange(count) / SR
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 1, count)
    thud = np.zeros(count)
    acc = 0.0
    for index, sample in enumerate(noise):
        acc = 0.85 * acc + 0.15 * sample
        thud[index] = acc
    thud *= np.exp(-times / 0.045) * 0.8
    partials = (
        0.55 * np.exp(-times / 0.22) * np.sin(2 * np.pi * 280 * times)
        + 0.35 * np.exp(-times / 0.18) * np.sin(2 * np.pi * 560 * times)
        + 0.22 * np.exp(-times / 0.14) * np.sin(2 * np.pi * 1120 * times)
        + 0.12 * np.exp(-times / 0.09) * np.sin(2 * np.pi * 1740 * times)
    )
    burst = noise * np.exp(-times / 0.02) * 0.25
    signal = thud + partials + burst
    signal = signal / (np.max(np.abs(signal)) + 1e-9) * scale
    return signal.astype(np.float32)


def _hum(seconds: float, amplitude: float = 0.3) -> np.ndarray:
    times = np.arange(int(SR * seconds)) / SR
    signal = (
        0.40 * np.sin(2 * np.pi * 196 * times)
        + 0.25 * np.sin(2 * np.pi * 392 * times)
        + 0.15 * np.sin(2 * np.pi * 588 * times)
        + 0.08 * np.sin(2 * np.pi * 784 * times)
    )
    signal *= 0.85 + 0.15 * np.sin(2 * np.pi * 3.0 * times)
    signal = signal / (np.max(np.abs(signal)) + 1e-9) * amplitude
    return signal.astype(np.float32)


def _ammo() -> np.ndarray:
    count = int(SR * 0.12)
    times = np.arange(count) / SR
    rng = np.random.default_rng(3)
    noise = rng.normal(0, 1, count) * np.exp(-times / 0.008)
    click = np.exp(-times / 0.012) * np.sin(2 * np.pi * 3400 * times)
    signal = 0.7 * click + 0.4 * noise
    signal = signal / (np.max(np.abs(signal)) + 1e-9) * 0.8
    return signal.astype(np.float32)


def _noise(seconds: float, amplitude: float = 0.25, seed: int = 11) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.normal(0, amplitude, int(SR * seconds)).astype(np.float32)


def _other() -> np.ndarray:
    count = int(SR * 0.40)
    times = np.arange(count) / SR
    freq = np.linspace(1800, 400, count)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    return (0.6 * np.exp(-times / 0.16) * np.sin(phase)).astype(np.float32)


def _calibrated() -> SoundDetector:
    chest = _chest()
    take = np.concatenate([_hum(0.60, 0.28), chest, _hum(0.40, 0.28)])
    template = extract_chest_template(take, SR)
    assert template is not None
    return SoundDetector(template, sensitivity=0.5)


def _push(detector: SoundDetector, audio: np.ndarray, hop_s: float = 0.08) -> list[float]:
    hits: list[float] = []
    step = int(SR * hop_s)
    now = 0.0
    for start in range(0, len(audio), step):
        if detector.feed(audio[start : start + step], now):
            hits.append(now)
        now += hop_s
    return hits


def test_template_match_counts_and_a_quiet_or_noisy_chest_still_counts():
    detector = _calibrated()
    chest = _chest()
    assert _push(detector, np.concatenate([_hum(0.40, 0.25), chest])) == pytest.approx([0.64])

    quiet = _calibrated()
    assert _push(quiet, np.concatenate([_hum(0.35, 0.15), _chest(scale=0.18)]))

    overlay = _noise(0.45, amplitude=0.02)[: len(chest)]
    noisy = _calibrated()
    assert _push(noisy, np.concatenate([_hum(0.40, 0.22), (chest * 0.85 + overlay)]))


def test_hum_noise_ammo_and_other_sounds_do_not_count():
    hum = _calibrated()
    assert _push(hum, _hum(1.6, 0.9)) == []

    near = _calibrated()
    assert _push(near, _hum(1.2, 0.45)) == []

    noise = _calibrated()
    assert _push(noise, _noise(1.2, 0.25)) == []

    ammo = _calibrated()
    ammo_take = np.concatenate([_hum(0.40, 0.20), _ammo(), _hum(0.30, 0.20)])
    assert _push(ammo, ammo_take) == []

    other = _calibrated()
    assert _push(other, np.concatenate([np.zeros(int(SR * 0.30), np.float32), _other()])) == []

    silence = _calibrated()
    assert _push(silence, np.zeros(SR, np.float32)) == []


def test_calibration_keeps_a_chest_and_rejects_hum_noise_and_clicks(tmp_path):
    chest = _chest()
    take = np.concatenate([_hum(0.55, 0.30), chest, _hum(0.35, 0.30)])
    template = extract_chest_template(take, SR)
    assert template is not None
    assert extract_chest_template(_hum(1.2, 0.8), SR) is None
    assert extract_chest_template(_noise(1.0, 0.3), SR) is None
    ammo_take = np.concatenate([np.zeros(SR // 5, np.float32), _ammo()])
    assert extract_chest_template(ammo_take, SR) is None
    assert extract_chest_template(np.zeros(SR, np.float32), SR) is None

    path = tmp_path / "chest_sound.npz"
    template.save(path)
    loaded = SoundTemplate.load(path)
    assert loaded is not None
    assert np.allclose(loaded.bands, template.bands)
    again = _chest(seed=21)
    replacement = extract_chest_template(np.concatenate([_hum(0.4, 0.2), again]), SR)
    assert replacement is not None
    replacement.save(path)
    replaced = SoundTemplate.load(path)
    assert replaced is not None
    assert np.allclose(replaced.bands, replacement.bands)

    broken = tmp_path / "broken.npz"
    broken.write_bytes(b"not a template")
    assert SoundTemplate.load(broken) is None
    assert SoundTemplate.load(tmp_path / "missing.npz") is None


def test_cooldown_counts_one_chest_sound_until_the_gap_has_passed():
    detector = _calibrated()
    back_to_back = np.concatenate([_hum(0.30, 0.22), _chest(), _chest(seed=4)])
    assert len(_push(detector, back_to_back)) == 1

    later = _calibrated()
    spaced = np.concatenate([_hum(0.35, 0.22), _chest(), _hum(1.6, 0.22), _chest(seed=21)])
    hits = _push(later, spaced)
    assert len(hits) == 2
    assert hits[1] - hits[0] > later.cooldown_s


def test_sound_screen_and_plus_count_the_same_chest_once():
    tracker = Tracker(Settings())
    tracker.start(0.0, _wall())
    assert tracker.on_chest_sound(1.0) is not None
    assert tracker.on_screen_score(0.95, 1.4) is None
    tracker.hold_down(1.5)
    assert tracker.hold_up(2.0) is None
    assert tracker.last_hold is not None
    assert tracker.last_hold.reason == "already counted"
    tapped = tracker.add_one(2.2, _wall())
    assert tapped.source == "deduped"
    assert tracker.session.count == 1

    screen_first = Tracker(Settings())
    screen_first.start(0.0, _wall())
    assert screen_first.on_screen_score(0.95, 1.0) is not None
    assert screen_first.on_chest_sound(2.4) is None
    assert screen_first.session.count == 1

    plus_first = Tracker(Settings())
    plus_first.add_one(1.0, _wall())
    assert plus_first.on_chest_sound(2.2) is None
    assert plus_first.session.count == 1

    later = Tracker(Settings())
    later.start(0.0, _wall())
    assert later.on_chest_sound(1.0) is not None
    later.on_screen_score(0.10, 3.6)
    second = later.on_screen_score(0.95, 4.0)
    assert second is not None
    assert later.session.count == 2
    assert later.on_chest_sound(6.8) is not None
    assert later.session.count == 3


def test_sound_does_not_count_before_a_match_or_while_paused_and_plus_still_works():
    idle = Tracker(Settings())
    assert idle.on_chest_sound(1.0) is None
    added = idle.add_one(1.2, _wall())
    assert added.source == "manual"
    assert idle.session.count == 1

    paused = Tracker(Settings())
    paused.start(0.0, _wall())
    paused.pause(True)
    assert paused.on_chest_sound(1.0) is None
    assert paused.session.count == 0


def test_sound_detection_stays_off_until_it_is_enabled_and_calibrated():
    assert detection_enabled(enabled=False, calibrated=False) is False
    assert detection_enabled(enabled=True, calibrated=False) is False
    assert detection_enabled(enabled=False, calibrated=True) is False
    assert detection_enabled(enabled=True, calibrated=True) is True
    assert Settings().sound_enabled is False
    assert threshold_for_sensitivity(0.0) > threshold_for_sensitivity(1.0)
    strict = _calibrated()
    strict.set_sensitivity(0.0)
    assert _push(strict, np.concatenate([_hum(0.40, 0.25), _chest()]))


def test_old_settings_leave_sound_off_and_a_saved_slider_roundtrips(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"goal": 30}\n', encoding="utf-8")
    loaded = Settings.load(path)
    assert loaded.sound_enabled is False
    assert loaded.sound_sensitivity == pytest.approx(0.50)

    tuned = Settings(sound_enabled=True, sound_sensitivity=1.4)
    tuned.save(path)
    stored = Settings.load(path)
    assert stored.sound_enabled is True
    assert stored.sound_sensitivity == pytest.approx(1.0)


def test_loopback_selection_never_returns_a_microphone():
    speakers = {
        "index": 3,
        "name": "Speakers (Realtek)",
        "isLoopbackDevice": False,
        "maxInputChannels": 0,
    }
    microphone = {
        "index": 1,
        "name": "Microphone (Realtek)",
        "isLoopbackDevice": False,
        "maxInputChannels": 2,
    }
    loopback = {
        "index": 8,
        "name": "Speakers (Realtek) [Loopback]",
        "isLoopbackDevice": True,
        "maxInputChannels": 2,
    }
    chosen = choose_loopback_device([microphone, speakers, loopback], 3)
    assert chosen["index"] == 8
    assert chosen["isLoopbackDevice"] is True

    already = choose_loopback_device([loopback], 8)
    assert already["index"] == 8

    with pytest.raises(LoopbackError):
        choose_loopback_device([microphone, speakers], 3)


def test_pcm_downmix_and_resample_keep_a_steady_level():
    stereo = np.array([32767, -32767, 0, 0], dtype="<i2").tobytes()
    mono = pcm16_to_mono_float(stereo, 2)
    assert mono.shape == (2,)
    assert mono[0] == pytest.approx(0.0, abs=0.001)
    assert mono[1] == pytest.approx(0.0, abs=0.001)
    audio = np.full(48000, 0.25, dtype=np.float32)
    down = resample_mono(audio, 48000, 16000)
    assert down.shape == (16000,)
    assert down[100] == pytest.approx(0.25)
