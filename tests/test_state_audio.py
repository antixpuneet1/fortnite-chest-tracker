import wave

from chesttracker.audio import synthesize_chime
from chesttracker.state import (
    HoldEvent,
    SessionSnap,
    compose_overlay_state,
    detection_note,
    format_last_hold,
    mode_label,
    status_label,
)


def test_mode_badges_match_the_overlay_labels():
    assert mode_label("hybrid") == "Screen + Key"
    assert mode_label("screen") == "Screen Only"
    assert mode_label("key") == "Key Backup"
    assert status_label(False, False) == "IDLE"
    assert status_label(True, False) == "WATCHING"
    assert status_label(True, True) == "PAUSED"


def test_notes_and_last_hold_copy():
    assert "Key backup" in detection_note(mode="hybrid", calibrated=False, toast="")
    assert "Calibrate" in detection_note(mode="screen", calibrated=False, toast="")
    assert detection_note(mode="key", calibrated=False, toast="") == ""
    assert detection_note(mode="hybrid", calibrated=True, toast="Match started") == "Match started"
    assert "F12" in detection_note(
        mode="hybrid", calibrated=True, toast="", locked=True, lock_key="f12"
    )
    text = format_last_hold(HoldEvent(0.8, False, "too long"))
    assert "0.80s" in text
    assert "raise the maximum" in text
    assert "Open one chest" in format_last_hold(None)


def test_compose_overlay_state_carries_the_match():
    snap = SessionSnap(
        active=True,
        paused=False,
        chests=18,
        goal=30,
        elapsed_s=252,
        pace_per_min=4.28,
        time_to_goal_s=None,
        goal_met=False,
        celebration_id=0,
        last_hold=None,
    )
    state = compose_overlay_state(
        snap,
        mode="hybrid",
        calibrated=True,
        locked=False,
        lock_key="f12",
        opacity=0.92,
        toast="",
    )
    assert state.chests == 18
    assert state.mode_label == "Screen + Key"
    assert state.status == "WATCHING"
    assert state.note == ""


def test_chime_wav_is_short(tmp_path):
    path = tmp_path / "chime.wav"
    synthesize_chime(path)
    with wave.open(str(path)) as handle:
        assert handle.getnchannels() == 1
        assert handle.getsampwidth() == 2
        duration = handle.getnframes() / handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    assert 0.2 < duration < 0.6
    assert max(abs(sample) for sample in memoryview(frames).cast("h")) > 1000
