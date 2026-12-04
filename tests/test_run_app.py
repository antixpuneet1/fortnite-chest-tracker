"""The controller must stay alive for the whole Qt event loop."""

from __future__ import annotations

import gc
import time
import weakref

import shiboken6
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from chesttracker.keys import KeyObserver
from chesttracker.runtime import ChestApp, KeyBridge, run_app


def test_key_observer_swallows_a_deleted_signal(qapp) -> None:
    del qapp
    bridge = KeyBridge()
    observer = KeyObserver(bridge.pressed.emit, bridge.released.emit)
    shiboken6.delete(bridge)
    observer._emit(bridge.pressed.emit, "f8", 1.0)
    assert observer._closed is True


def test_run_app_keeps_chest_app_alive_while_the_event_loop_runs(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("chesttracker.runtime.settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr("chesttracker.runtime.database_path", lambda: tmp_path / "matches.sqlite3")
    monkeypatch.setattr("chesttracker.runtime.template_path", lambda: tmp_path / "template.png")
    monkeypatch.setattr(
        "chesttracker.runtime.ignore_template_path", lambda: tmp_path / "ignore.png"
    )
    monkeypatch.setattr("chesttracker.runtime.chime_path", lambda: tmp_path / "chime.wav")
    monkeypatch.setattr(
        "chesttracker.runtime.sound_template_path", lambda: tmp_path / "chest_sound.npz"
    )
    monkeypatch.setattr(KeyObserver, "start", lambda self: True)

    holder: dict[str, weakref.ReferenceType[ChestApp]] = {}
    errors: list[BaseException] = []
    real_init = ChestApp.__init__

    def init(self: ChestApp, qt: QApplication) -> None:
        real_init(self, qt)
        holder["ref"] = weakref.ref(self)
        QTimer.singleShot(0, probe)

    def probe() -> None:
        try:
            gc.collect()
            app = holder["ref"]()
            assert app is not None, "ChestApp was garbage-collected before the event loop"
            assert app.bridge.parent() is app.qt
            assert app.timer.parent() is app.qt
            app.window.start_button.click()
            assert app.tracker.session.active
            app.bridge.pressed.emit(app.settings.hotkeys.plus, time.monotonic())
            assert app.tracker.session.count == 1
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            instance = QApplication.instance()
            if instance is not None:
                instance.quit()

    monkeypatch.setattr(ChestApp, "__init__", init)
    code = run_app()
    assert code == 0
    if errors:
        raise errors[0]
