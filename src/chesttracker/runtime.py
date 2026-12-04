"""Desktop application wiring.

Safety contract: screen crops come from the OS capture API, keys are
observed only, and optional chest audio is a WASAPI speaker loopback.
This process does not attach to Fortnite, read its memory, inject code,
hook a graphics API, or send input.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
)

from chesttracker.audio import Chime
from chesttracker.engine.sound import (
    SAMPLE_RATE,
    SoundDetector,
    SoundTemplate,
    detection_enabled,
    extract_chest_template,
)
from chesttracker.engine.tracker import CountResult, Tracker, accepts_screen
from chesttracker.engine.vision import classify_cue, decode_image, encode_png
from chesttracker.geom import format_region
from chesttracker.keys import KeyObserver, pretty_key
from chesttracker.loopback import LoopbackListener
from chesttracker.paths import (
    chime_path,
    database_path,
    ignore_template_path,
    settings_path,
    sound_template_path,
    template_path,
)
from chesttracker.settings import Settings, key_conflicts
from chesttracker.state import compose_overlay_state, format_last_hold
from chesttracker.storage.history import HistoryStore
from chesttracker.ui.calibrator import CaptureCountdown, CropDialog
from chesttracker.ui.capture import CaptureWorker, VisionConfig, grab_fullscreen, grab_region
from chesttracker.ui.icons import make_icon
from chesttracker.ui.main_window import MainWindow
from chesttracker.ui.overlay import Overlay

_LOG = logging.getLogger(__name__)


class KeyBridge(QObject):
    pressed = Signal(str, float)
    released = Signal(str, float)


class SoundBridge(QObject):
    detected = Signal(float)
    recorded = Signal()
    failed = Signal(str)


_RECORD_SECONDS = 4.0


class ChestApp:
    def __init__(self, qt: QApplication) -> None:
        self.qt = qt
        self._down = False
        self._capturing = False
        self._pending = "full"
        self._capture_field: str | None = None
        self._preview_on = False
        self._toast = ""
        self._toast_until = 0.0
        self._last_score: float | None = None
        self._capture_error = ""
        self._keyboard_error = ""
        self._sound_error = ""
        self._sound_template: SoundTemplate | None = None
        self._recording = False
        self._record_until = 0.0
        self._record_chunks: list[np.ndarray] = []
        self._recorded: np.ndarray | None = None
        self._audio_lock = threading.Lock()
        self._template: np.ndarray | None = None
        self._ignore_template: np.ndarray | None = None
        self._window_was_visible = True
        self._overlay_was_visible = True
        self.settings_file = settings_path()
        self.settings = Settings.load(self.settings_file)
        self.history = HistoryStore(database_path())
        self.tracker = Tracker(self.settings)
        self.detector = SoundDetector(sensitivity=self.settings.sound_sensitivity)
        self.chime = Chime(chime_path())
        self.vision = VisionConfig()
        self.capture = CaptureWorker(self.vision)
        self.overlay = Overlay()
        self.window = MainWindow(self.settings)
        self.countdown = CaptureCountdown()
        self.bridge = KeyBridge(qt)
        self.sound_bridge = SoundBridge(qt)
        self.listener = LoopbackListener(self._on_loopback_audio, self.sound_bridge.failed.emit)
        self.keys = KeyObserver(self.bridge.pressed.emit, self.bridge.released.emit)
        self.tray: QSystemTrayIcon | None = None
        self.tray_match: QAction | None = None
        self.top_timer: QTimer | None = None
        self._wire()
        self._load_template()
        self._load_ignore_template()
        self._load_sound_template()
        self._setup_tray()
        self._push_vision()
        self.reload_history()
        self.window.set_conflicts(key_conflicts(self.settings))
        self.refresh()
        self.window.show()
        self.overlay.show()
        self._place_overlay()
        self.capture.start()
        if not self.keys.start():
            self._keyboard_error = (
                "Keyboard listener didn't start, so hotkeys and the interact key are off. "
                "Screen detection still works. Details are in data/log.txt."
            )
            self.window.set_banner(self._keyboard_error)
            _LOG.error(self._keyboard_error)
        self.timer = QTimer(qt)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        if sys.platform == "win32":
            self.top_timer = QTimer(qt)
            self.top_timer.setInterval(2000)
            self.top_timer.timeout.connect(self.overlay.bump)
            self.top_timer.start()
        _LOG.info("Chest Tracker ready")

    def _wire(self) -> None:
        self.qt.aboutToQuit.connect(self.shutdown)
        window = self.window
        window.startEndRequested.connect(self.start_or_end)
        window.resetRequested.connect(self.reset_match)
        window.pauseRequested.connect(self.toggle_pause)
        window.plusRequested.connect(self.plus)
        window.minusRequested.connect(self.minus)
        window.calibrateLiveRequested.connect(self.calibrate_live)
        window.calibrateFileRequested.connect(self.calibrate_file)
        window.snapTemplateRequested.connect(self.snap_template)
        window.ignoreSnapRequested.connect(self.snap_ignore)
        window.clearCalibrationRequested.connect(self.clear_calibration)
        window.exportRequested.connect(self.export_history)
        window.deleteRequested.connect(self.delete_match)
        window.clearHistoryRequested.connect(self.clear_history)
        window.keyCaptureRequested.connect(self.begin_key_capture)
        window.settingChanged.connect(self.apply_settings)
        window.lockRequested.connect(self.toggle_lock)
        window.overlayToggleRequested.connect(self.toggle_overlay)
        window.chimeRequested.connect(self.play_chime)
        window.soundRecordRequested.connect(self.record_chest_sound)
        window.quitRequested.connect(self.quit)
        window.pageChanged.connect(self._on_page)
        window.hiddenToTray.connect(self._on_hidden_to_tray)
        self.overlay.lockRequested.connect(self.toggle_lock)
        self.overlay.moved.connect(self._overlay_moved)
        self.countdown.finished.connect(self._capture_now)
        self.capture.scored.connect(self._on_score)
        self.capture.preview.connect(self._on_preview)
        self.capture.failed.connect(self._on_capture_failed)
        self.capture.recovered.connect(self._on_capture_recovered)
        self.bridge.pressed.connect(self.on_key_press)
        self.bridge.released.connect(self.on_key_release)
        self.sound_bridge.detected.connect(self._on_sound_detected)
        self.sound_bridge.recorded.connect(self._on_sound_recorded)
        self.sound_bridge.failed.connect(self._on_sound_failed)

    def shutdown(self) -> None:
        if self._down:
            return
        self._down = True
        _LOG.info("Chest Tracker stopping")
        if hasattr(self, "listener"):
            self.listener.stop()
        self.keys.stop()
        if hasattr(self, "timer"):
            self.timer.stop()
        if self.top_timer is not None:
            self.top_timer.stop()
        self.capture.stop()
        self.capture.wait(2000)
        try:
            self.qt.aboutToQuit.disconnect(self.shutdown)
        except (RuntimeError, TypeError):
            pass
        try:
            self.settings.save(self.settings_file)
        except Exception:
            _LOG.exception("could not save settings")
        self.history.close()

    def quit(self) -> None:
        self.window.force_quit = True
        self.qt.quit()

    def refresh(self) -> None:
        snap = self.tracker.snapshot(time.monotonic())
        state = compose_overlay_state(
            snap,
            mode=self.settings.mode,
            calibrated=self._calibrated(),
            locked=self.settings.overlay_locked,
            lock_key=self.settings.hotkeys.lock_overlay,
            opacity=self.settings.overlay_opacity,
            toast=self._current_toast(),
        )
        self.overlay.apply_state(state)
        self.window.set_live(state)
        self.window.set_last_hold(format_last_hold(snap.last_hold))
        self._refresh_calibration_labels()
        if self.tray_match is not None:
            self.tray_match.setText("End and save" if snap.active else "Start match")

    def apply_settings(self) -> None:
        self.settings.normalize()
        self.tracker.apply_settings(self.settings)
        self.detector.set_sensitivity(self.settings.sound_sensitivity)
        if self.settings.sound_enabled and self._sound_template is None:
            self.settings.sound_enabled = False
        self._sync_listener()
        self._refresh_sound_status()
        self._push_vision()
        self.settings.save(self.settings_file)
        self.window.set_conflicts(key_conflicts(self.settings))
        self.reload_history()
        self.refresh()

    def start_or_end(self) -> None:
        now = time.monotonic()
        wall = datetime.now().astimezone()
        if self.tracker.session.active:
            record = self.tracker.end(now, wall)
            if record is not None:
                self.history.add(record)
                self.toast("Match saved")
                self.reload_history()
        else:
            self.tracker.start(now, wall)
            self.toast("Match started")
        self.refresh()

    def reset_match(self) -> None:
        if not self.tracker.session.active:
            self.tracker.session.clear()
            self.refresh()
            return
        self.tracker.reset(time.monotonic(), datetime.now().astimezone())
        self.toast("Match reset")
        self.refresh()

    def toggle_pause(self) -> None:
        if not self.tracker.session.active:
            self.toast("Start a match first")
            self.refresh()
            return
        paused = self.tracker.toggle_pause()
        self.toast("Detection paused" if paused else "Detection resumed")
        self.refresh()

    def plus(self) -> None:
        result = self.tracker.add_one(time.monotonic(), datetime.now().astimezone())
        if result.source == "deduped":
            self.toast("Already counted")
            self.refresh()
            return
        self.toast("+1 chest")
        self._after_count(result)

    def minus(self) -> None:
        if self.tracker.manual_sub() is None:
            self.toast("Nothing to remove")
        self.refresh()

    def toggle_overlay(self) -> None:
        self.overlay.setVisible(not self.overlay.isVisible())

    def toggle_lock(self) -> None:
        self.settings.overlay_locked = not self.settings.overlay_locked
        self.settings.save(self.settings_file)
        self.refresh()

    def play_chime(self) -> None:
        try:
            self.chime.play()
        except Exception:
            _LOG.exception("chime failed")

    def begin_key_capture(self, field: str) -> None:
        self._capture_field = field
        self.window.arm_key_capture(field)

    def on_key_press(self, name: str, now: float) -> None:
        if self._capture_field:
            if name in {"esc", "escape"}:
                self._capture_field = None
                self.window.disarm_key_capture()
                return
            field = self._capture_field
            self._capture_field = None
            self._assign_key(field, name)
            return
        if self._capturing:
            return
        action = self.settings.hotkeys.action_for(name)
        if action is not None:
            self._dispatch(action)
            return
        if name == self.settings.interact_key:
            self.tracker.hold_down(now)

    def on_key_release(self, name: str, now: float) -> None:
        if self._capture_field or name != self.settings.interact_key:
            return
        if self.settings.hotkeys.action_for(name) is not None:
            return
        serial = self.tracker.hold_serial
        result = self.tracker.hold_up(now)
        if self.tracker.hold_serial != serial:
            event = self.tracker.last_hold
            if event is not None and event.reason in {"too short", "too long"}:
                self.toast(f"Hold {event.duration_s:.2f}s {event.reason}")
        if result is not None:
            self._after_count(result)
        else:
            self.refresh()

    def calibrate_live(self) -> None:
        self._begin_capture("full", countdown=True)

    def snap_template(self) -> None:
        if self.settings.region is None:
            self.window.set_status("Select a region with Calibrate from screen first.")
            return
        self._begin_capture("snap", countdown=True)

    def snap_ignore(self) -> None:
        if self.settings.region is None:
            self.window.set_status("Calibrate the Chest XP area first, then snap an ammo box.")
            return
        self._begin_capture("ignore", countdown=True)

    def calibrate_hotkey(self) -> None:
        self._begin_capture("full", countdown=False)

    def calibrate_file(self) -> None:
        chosen, _selected = QFileDialog.getOpenFileName(
            self.window,
            "Choose a screenshot",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if not chosen:
            return
        try:
            image = decode_image(Path(chosen).read_bytes())
        except Exception as exc:
            QMessageBox.warning(self.window, "Couldn't read that image", str(exc))
            return
        self._open_crop(
            image,
            (0, 0),
            apply_region=False,
            restore=False,
            note=(
                "This updates the picture only. "
                "Calibrate from screen so the tracker knows where to look."
            ),
        )

    def clear_calibration(self) -> None:
        self.settings.region = None
        self._template = None
        self._ignore_template = None
        self._last_score = None
        self.tracker.screen_cue = "none"
        self.tracker.screen_verification = False
        for path in (template_path(), ignore_template_path()):
            if path.exists():
                path.unlink()
        self.settings.save(self.settings_file)
        self._push_vision()
        self.window.set_preview(None)
        self.window.set_score(None, self.settings.match_threshold)
        self.window.set_status("Calibration cleared.")
        self.refresh()

    def export_history(self) -> None:
        dest, _selected = QFileDialog.getSaveFileName(
            self.window,
            "Export match history",
            str(database_path().parent / "chest-history.csv"),
            "CSV (*.csv)",
        )
        if not dest:
            return
        count = self.history.export_csv(Path(dest))
        self.window.set_status(f"Exported {count} matches.")

    def delete_match(self, match_id: int) -> None:
        self.history.delete(match_id)
        self.reload_history()
        self.window.set_status("Match deleted.")

    def clear_history(self) -> None:
        self.history.clear()
        self.reload_history()
        self.window.set_status("History cleared.")

    def reload_history(self) -> None:
        self.window.set_history(
            self.history.recent(),
            self.history.summary(self.settings.goal),
            self.settings.goal,
        )

    def toast(self, text: str, seconds: float = 1.8) -> None:
        self._toast = text
        self._toast_until = time.monotonic() + seconds

    def _current_toast(self) -> str:
        if self._toast and time.monotonic() <= self._toast_until:
            return self._toast
        self._toast = ""
        return ""

    def _after_count(self, result: CountResult) -> None:
        if result.just_reached_goal and self.settings.chime_enabled:
            self.play_chime()
        self.refresh()

    def _dispatch(self, action: str) -> None:
        handlers = {
            "start_end": self.start_or_end,
            "reset": self.reset_match,
            "plus": self.plus,
            "minus": self.minus,
            "pause": self.toggle_pause,
            "toggle_overlay": self.toggle_overlay,
            "lock_overlay": self.toggle_lock,
            "calibrate": self.calibrate_hotkey,
        }
        handler = handlers.get(action)
        if handler is not None:
            handler()

    def _assign_key(self, field: str, name: str) -> None:
        if field == "interact":
            self.settings.interact_key = name
        elif hasattr(self.settings.hotkeys, field):
            setattr(self.settings.hotkeys, field, name)
        self.window.disarm_key_capture()
        self.window.set_status(f"Set to {pretty_key(name)}.")
        self.apply_settings()

    def _begin_capture(self, pending: str, *, countdown: bool) -> None:
        if self._capturing:
            return
        self._capturing = True
        self._pending = pending
        self._window_was_visible = self.window.isVisible()
        self._overlay_was_visible = self.overlay.isVisible()
        self.window.hide()
        self.overlay.hide()
        if countdown:
            self.countdown.start(3)
        else:
            QTimer.singleShot(150, self._capture_now)

    def _capture_now(self) -> None:
        try:
            if self._pending in {"snap", "ignore"}:
                region = self.settings.region
                if region is None:
                    self.window.set_status("Select a region first.")
                elif self._pending == "ignore":
                    self._store_ignore(grab_region(region))
                    self.window.set_status("Ammo Box ignore sample saved.")
                else:
                    self._store_template(grab_region(region))
                    self.window.set_status("Template updated from the screen.")
                self._restore_windows()
                return
            image, origin = grab_fullscreen()
        except Exception as exc:
            _LOG.exception("screen capture failed")
            self._restore_windows()
            QMessageBox.warning(
                self.window,
                "Capture failed",
                "Couldn't read the screen.\n\n"
                "Set Fortnite to Borderless Windowed and try again.\n\n"
                f"{exc}",
            )
            return
        self._open_crop(
            image,
            origin,
            apply_region=True,
            restore=True,
            note=(
                "Drag around the Chest XP popup. Searched and broken chests both count.\n"
                "Then snap an Ammo Box ignore sample so ammo boxes are skipped."
            ),
        )

    def _open_crop(
        self,
        image: np.ndarray,
        origin: tuple[int, int],
        *,
        apply_region: bool,
        restore: bool,
        note: str,
    ) -> None:
        dialog = CropDialog(image, origin, None, note=note)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.canvas.selection is not None:
            if apply_region:
                self.settings.region = dialog.chosen_region()
            self._store_template(dialog.chosen_crop())
            self.window.set_status("Calibration saved.")
        if restore:
            self._restore_windows()
        else:
            self.refresh()

    def _restore_windows(self) -> None:
        self._capturing = False
        if self._window_was_visible:
            self.window.show_normal()
        if self._overlay_was_visible:
            self.overlay.show()
        self.refresh()

    def _store_template(self, image: np.ndarray) -> None:
        path = template_path()
        path.write_bytes(encode_png(image))
        self._template = decode_image(path.read_bytes())
        self._push_vision()

    def _store_ignore(self, image: np.ndarray) -> None:
        path = ignore_template_path()
        path.write_bytes(encode_png(image))
        self._ignore_template = decode_image(path.read_bytes())
        self._push_vision()

    def _load_template(self) -> None:
        self._template = self._read_picture(template_path())

    def _load_ignore_template(self) -> None:
        self._ignore_template = self._read_picture(ignore_template_path())

    def _load_sound_template(self) -> None:
        self._sound_template = SoundTemplate.load(sound_template_path())
        self.detector.set_template(self._sound_template)
        if self.settings.sound_enabled and self._sound_template is None:
            self.settings.sound_enabled = False
        self._sync_listener()
        self._refresh_sound_status()

    def record_chest_sound(self) -> None:
        if self._recording:
            return
        if sys.platform != "win32":
            self._sound_error = (
                "Sound detection listens to speaker output with WASAPI and only runs on Windows."
            )
            self._refresh_sound_status()
            return
        self._sound_error = ""
        with self._audio_lock:
            self._recording = True
            self._record_chunks = []
            self._record_until = time.monotonic() + _RECORD_SECONDS
        self._refresh_sound_status()
        self.listener.start()

    def _sync_listener(self) -> None:
        want = self._recording or detection_enabled(
            enabled=self.settings.sound_enabled,
            calibrated=self._sound_template is not None,
        )
        if want:
            self.listener.start()
        else:
            self.listener.stop()

    def _refresh_sound_status(self) -> None:
        ready = self._sound_template is not None
        if self._recording:
            text = "Recording… open or break one chest now. You have about 4 seconds."
            recording = True
        elif self._sound_error:
            text = self._sound_error
            recording = False
        elif not ready:
            text = "Off until you record a chest sound."
            recording = False
        elif self.settings.sound_enabled:
            text = "Listening to game audio."
            recording = False
        else:
            text = "Chest sound saved. Turn on sound detection to use it."
            recording = False
        self.window.set_sound_state(
            ready=ready,
            enabled=self.settings.sound_enabled,
            status=text,
            recording=recording,
        )

    def _on_loopback_audio(self, chunk: np.ndarray) -> None:
        samples = np.asarray(chunk, dtype=np.float32)
        finished = False
        with self._audio_lock:
            if self._recording:
                self._record_chunks.append(samples.copy())
                if time.monotonic() >= self._record_until:
                    self._recording = False
                    parts = self._record_chunks
                    self._record_chunks = []
                    self._recorded = (
                        np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
                    )
                    finished = True
                else:
                    return
        if finished:
            self.sound_bridge.recorded.emit()
            return
        if not detection_enabled(
            enabled=self.settings.sound_enabled,
            calibrated=self._sound_template is not None,
        ):
            return
        now = time.monotonic()
        if self.detector.feed(samples, now):
            self.sound_bridge.detected.emit(float(now))

    def _on_sound_detected(self, now: float) -> None:
        result = self.tracker.on_chest_sound(now)
        if result is not None:
            self._after_count(result)

    def _on_sound_recorded(self) -> None:
        with self._audio_lock:
            audio = self._recorded
            self._recorded = None
        template = None if audio is None else extract_chest_template(audio, SAMPLE_RATE)
        if template is None:
            self._sound_error = (
                "No chest sound in that take. Turn other audio down, stand close, "
                "and record again while you open or break one chest."
            )
        else:
            try:
                template.save(sound_template_path())
            except Exception:
                _LOG.exception("could not save the chest sound")
                self._sound_error = (
                    "Couldn't save that chest sound. Check the data folder and try again."
                )
            else:
                self._sound_template = template
                self.detector.set_template(template)
                self._sound_error = ""
        self._sync_listener()
        self._refresh_sound_status()

    def _on_sound_failed(self, message: str) -> None:
        with self._audio_lock:
            self._recording = False
            self._record_chunks = []
        self._sound_error = message
        _LOG.error(message)
        self._refresh_sound_status()

    def _read_picture(self, path: Path) -> np.ndarray | None:
        if not path.exists():
            return None
        try:
            return decode_image(path.read_bytes())
        except Exception:
            _LOG.exception("could not load %s", path.name)
            return None

    def _calibrated(self) -> bool:
        return self.settings.region is not None and self._template is not None

    def _push_vision(self) -> None:
        screen_on = accepts_screen(self.settings.mode)
        ready = self._calibrated()
        verified = self.settings.mode == "hybrid" and self._template is not None
        self.tracker.screen_verification = verified
        self.vision.configure(
            region=self.settings.region,
            template=self._template,
            ignore_template=self._ignore_template,
            fps=self.settings.capture_fps,
            enabled=screen_on and ready,
            preview=self._preview_on and screen_on and ready,
        )

    def _refresh_calibration_labels(self) -> None:
        if self._capture_error:
            capture = "Screen capture needs Borderless Windowed"
        elif not accepts_screen(self.settings.mode):
            capture = "Off in Key Backup mode"
        elif not self._calibrated():
            capture = "Calibrate to turn screen detection on"
        else:
            capture = "Watching the region"
        self.window.set_calibration(
            format_region(self.settings.region),
            self._template is not None,
            capture,
            self._ignore_template is not None,
        )

    def _on_score(self, chest_score: float, ignore_score: float, now: float) -> None:
        self._last_score = chest_score
        decision = classify_cue(
            chest_score,
            ignore_score,
            self.settings.match_threshold,
            self.tracker.ignore_margin,
        )
        shown = ignore_score if decision == "ignore" else chest_score
        self.window.set_score(shown, self.settings.match_threshold, decision)
        result = self.tracker.on_screen_reading(chest_score, ignore_score, now)
        if result is not None:
            self._after_count(result)

    def _on_preview(self, frame: object) -> None:
        if not isinstance(frame, np.ndarray):
            return
        from chesttracker.ui.images import numpy_to_qimage

        self.window.set_preview(numpy_to_qimage(frame))

    def _on_capture_failed(self, message: str) -> None:
        self._capture_error = message
        self.window.set_banner(message)
        _LOG.error(message)

    def _on_capture_recovered(self) -> None:
        self._capture_error = ""
        self.window.set_banner(self._keyboard_error)

    def _on_page(self, index: int) -> None:
        self._preview_on = index == 1
        self._push_vision()

    def _overlay_moved(self, x: int, y: int) -> None:
        self.settings.overlay_x = int(x)
        self.settings.overlay_y = int(y)
        self.settings.save(self.settings_file)

    def _place_overlay(self) -> None:
        if self.settings.overlay_x is not None and self.settings.overlay_y is not None:
            self.overlay.move(self.settings.overlay_x, self.settings.overlay_y)
            return
        screen = self.qt.primaryScreen()
        if screen is None:
            self.overlay.move(40, 40)
            return
        area = screen.availableGeometry()
        self.overlay.adjustSize()
        self.overlay.move(area.left() + 28, area.top() + 28)

    def _setup_tray(self) -> None:
        icon = make_icon()
        self.qt.setWindowIcon(icon)
        self.window.setWindowIcon(icon)
        self.overlay.setWindowIcon(icon)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.window.tray_available = False
            return
        tray = QSystemTrayIcon(icon, self.qt)
        menu = QMenu()
        open_action = menu.addAction("Open Chest Tracker")
        open_action.triggered.connect(self.window.show_normal)
        show_overlay = menu.addAction("Show overlay")
        show_overlay.triggered.connect(self.overlay.show)
        hide_overlay = menu.addAction("Hide overlay")
        hide_overlay.triggered.connect(self.overlay.hide)
        menu.addSeparator()
        self.tray_match = menu.addAction("Start match")
        self.tray_match.triggered.connect(self.start_or_end)
        menu.addSeparator()
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self.quit)
        tray.setContextMenu(menu)
        tray.setToolTip("Chest Tracker")
        tray.activated.connect(self._tray_activated)
        tray.show()
        self.tray = tray
        self.window.tray_available = True

    def _tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.window.show_normal()

    def _on_hidden_to_tray(self) -> None:
        if self.settings.seen_tray_tip or self.tray is None:
            return
        self.tray.showMessage(
            "Chest Tracker is still running",
            "The overlay stays up. Right-click this icon to quit.",
            QSystemTrayIcon.MessageIcon.Information,
            4000,
        )
        self.settings.seen_tray_tip = True
        self.settings.save(self.settings_file)


def run_app() -> int:
    existing = QApplication.instance()
    qt = existing if isinstance(existing, QApplication) else QApplication(sys.argv)
    qt.setApplicationName("Chest Tracker")
    qt.setQuitOnLastWindowClosed(False)
    qt.setStyle("Fusion")
    # This local must stay alive until exec() returns. Otherwise Python
    # collects ChestApp immediately, deletes KeyBridge, and every hotkey
    # and button slot dies while the windows are still on screen.
    app = ChestApp(qt)
    _LOG.info("event loop starting")
    code = int(qt.exec())
    del app
    return code
