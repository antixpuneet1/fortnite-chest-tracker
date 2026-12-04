import numpy as np
import pytest

from chesttracker.geom import Region
from chesttracker.settings import Settings
from chesttracker.state import OverlayState
from chesttracker.storage.history import HistorySummary, MatchRecord
from chesttracker.ui.calibrator import CropDialog
from chesttracker.ui.images import numpy_to_qimage
from chesttracker.ui.main_window import MainWindow
from chesttracker.ui.overlay import Overlay


def _state(
    *,
    chests: int = 18,
    goal: int = 30,
    elapsed_s: float = 252,
    pace_per_min: float = 4.28,
    time_to_goal_s: float | None = None,
    goal_met: bool = False,
    celebration_id: int = 0,
    mode: str = "hybrid",
    mode_label: str = "Screen + Key",
    status: str = "WATCHING",
    calibrated: bool = True,
    locked: bool = False,
    lock_key: str = "f12",
    opacity: float = 0.92,
    note: str = "",
) -> OverlayState:
    return OverlayState(
        chests=chests,
        goal=goal,
        elapsed_s=elapsed_s,
        pace_per_min=pace_per_min,
        time_to_goal_s=time_to_goal_s,
        goal_met=goal_met,
        celebration_id=celebration_id,
        mode=mode,
        mode_label=mode_label,
        status=status,
        calibrated=calibrated,
        locked=locked,
        lock_key=lock_key,
        opacity=opacity,
        note=note,
    )


def test_overlay_shows_the_live_match(qapp):
    del qapp
    overlay = Overlay()
    overlay.apply_state(_state())
    assert overlay.count_label.text() == "18 / 30"
    assert overlay.timer_label.text() == "04:12"
    assert overlay.pace_label.text() == "4.3/min"
    assert overlay.goal_caption.text() == "TIME TO 30"
    assert overlay.goal_time.text() == "—"
    assert overlay.mode_badge.text() == "Screen + Key"
    assert "WATCHING" in overlay.status_label.text()
    assert overlay.progress.value() == 18
    assert overlay.goal_chip.isHidden()
    overlay.apply_state(
        _state(
            chests=33,
            goal_met=True,
            celebration_id=1,
            time_to_goal_s=180,
            elapsed_s=221,
            pace_per_min=8.95,
            note="Goal reached",
        )
    )
    assert overlay.count_label.text() == "33"
    assert not overlay.goal_chip.isHidden()
    assert overlay.goal_time.text() == "03:00"
    assert overlay.timer_label.text() == "03:41"
    assert overlay.note.text() == "Goal reached"
    assert overlay.progress.value() == 30


def test_plus_key_capture_updates_the_button_label(qapp):
    del qapp
    settings = Settings()
    window = MainWindow(settings)
    window.arm_key_capture("plus")
    assert window.key_buttons["plus"].text() == "Press a key…"
    settings.hotkeys.plus = "f1"
    window.disarm_key_capture()
    assert settings.hotkeys.plus == "f1"
    assert window.key_buttons["plus"].text() == "F1"


def test_main_window_live_card_and_history(qapp):
    del qapp
    window = MainWindow(Settings())
    window.resize(980, 700)
    window.show()
    window.set_live(_state(status="IDLE", chests=0, pace_per_min=0, elapsed_s=0))
    assert window.live_count.text() == "0 / 30"
    assert window.start_button.text() == "Start match"
    assert window.plus_button.text() == "+1 Chest"
    assert "F8" in window.plus_hint.text()
    assert window.key_buttons["plus"].text() == "F8"
    window.set_live(_state())
    assert window.start_button.text() == "End and save"
    assert window.live_count.text() == "18 / 30"
    assert window.live_milestone.isHidden()
    window.set_live(_state(chests=33, goal_met=True, time_to_goal_s=180, pace_per_min=8.9))
    assert window.live_count.text() == "33"
    assert not window.live_milestone.isHidden()
    assert window.live_progress.value() == 30
    assert window.live_mode.text() == "Screen + Key"
    record = MatchRecord(
        id=7,
        started_at="2026-12-02T16:05:00+00:00",
        ended_at="2026-12-02T16:15:00+00:00",
        chests=32,
        goal=30,
        goal_met=True,
        duration_s=252,
        time_to_goal_s=180,
        avg_seconds_per_chest=7.8,
        chest_timestamps=(1.0, 2.0),
    )
    summary = HistorySummary(games=1, average_chests=32, best_time_s=180, goals_met=1)
    window.set_history([record], summary, 30)
    assert window.history_table.rowCount() == 1
    chests = window.history_table.item(0, 1)
    met = window.history_table.item(0, 2)
    length = window.history_table.item(0, 3)
    assert chests is not None and chests.text() == "32"
    assert met is not None and met.text() == "Yes"
    assert length is not None and length.text() == "04:12"
    assert window.best_value.text() == "03:00"
    assert window.selected_match_id() is None
    window.history_table.selectRow(0)
    assert window.selected_match_id() == 7
    assert window.empty_history.isHidden()
    window.set_history([], HistorySummary(0, None, None, 0), 30)
    assert not window.empty_history.isHidden()
    assert "No matches yet" in window.empty_history.text()


def test_sound_detection_starts_off_until_a_chest_sound_is_saved(qapp):
    del qapp
    settings = Settings()
    window = MainWindow(settings)
    assert window.sound_box.isChecked() is False
    assert window.sound_sensitivity.value() == 50
    assert window.sound_record.text() == "Record chest sound"
    window.sound_box.setChecked(True)
    assert settings.sound_enabled is False
    assert window.sound_box.isChecked() is False
    window.sound_sensitivity.setValue(80)
    assert settings.sound_sensitivity == pytest.approx(0.80)
    window.set_sound_state(ready=True, enabled=False, status="Chest sound saved.")
    assert window.sound_record.text() == "Record again"
    window.sound_box.setChecked(True)
    assert settings.sound_enabled is True
    assert window.sound_box.isChecked() is True


def test_crop_dialog_maps_a_selection_back_to_the_screen(qapp):
    del qapp
    image = np.zeros((100, 120, 3), dtype=np.uint8)
    image[10:50, 20:60] = 255
    dialog = CropDialog(image, (5, 7))
    dialog.canvas.selection = (20, 10, 40, 40)
    assert dialog.chosen_region() == Region(25, 17, 40, 40)
    crop = dialog.chosen_crop()
    assert crop.shape == (40, 40, 3)
    assert int(crop.min()) == 255
    qt_image = numpy_to_qimage(image)
    assert qt_image.width() == 120
    assert qt_image.height() == 100
    assert not qt_image.isNull()
