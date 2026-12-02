"""Screen crop capture.

Safety contract: this module only grabs pixels from the desktop through the
operating system's screen-capture API. It does not open the Fortnite process,
read game memory, inject code, hook DirectX or Vulkan, or send input.
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np
from PySide6.QtCore import QThread, Signal

from chesttracker.engine.vision import best_ignore_score, score_template
from chesttracker.geom import Region

_LOG = logging.getLogger(__name__)


class VisionConfig:
    """Thread-safe view of the crop the capture loop should read."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._region: Region | None = None
        self._template: np.ndarray | None = None
        self._ignore: np.ndarray | None = None
        self._fps = 5
        self._enabled = False
        self._preview = False

    def configure(
        self,
        *,
        region: Region | None,
        template: np.ndarray | None,
        ignore_template: np.ndarray | None = None,
        fps: int,
        enabled: bool,
        preview: bool,
    ) -> None:
        with self._lock:
            self._region = region
            self._template = None if template is None else template.copy()
            self._ignore = None if ignore_template is None else ignore_template.copy()
            self._fps = max(2, min(12, int(fps)))
            self._enabled = bool(enabled)
            self._preview = bool(preview)

    def read(
        self,
    ) -> tuple[Region | None, np.ndarray | None, np.ndarray | None, int, bool, bool]:
        with self._lock:
            template = None if self._template is None else self._template
            ignore = None if self._ignore is None else self._ignore
            return self._region, template, ignore, self._fps, self._enabled, self._preview


class CaptureWorker(QThread):
    scored = Signal(float, float, float)
    preview = Signal(object)
    failed = Signal(str)
    recovered = Signal()

    def __init__(self, config: VisionConfig) -> None:
        super().__init__()
        self.config = config
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: C901
        try:
            import mss
        except Exception as exc:
            self.failed.emit(f"Screen capture is unavailable ({exc}). Key backup still works.")
            return
        grabber = None
        reported = False
        saw_frame = False
        last_preview = 0.0
        try:
            grabber = mss.mss()
            while not self._stop.is_set():
                region, template, ignore, fps, enabled, want_preview = self.config.read()
                interval = 1.0 / max(2, fps)
                started = time.perf_counter()
                if enabled and region is not None and template is not None:
                    try:
                        shot = grabber.grab(region.as_mss())
                        frame = np.array(shot, copy=True)
                        score = score_template(frame, template)
                        if ignore is None:
                            ignore_score = -1.0
                        else:
                            ignore_score = best_ignore_score(frame, [ignore])
                        self.scored.emit(float(score), float(ignore_score), time.monotonic())
                        now = time.perf_counter()
                        if want_preview and (now - last_preview) >= 0.4:
                            last_preview = now
                            self.preview.emit(frame)
                        if not saw_frame:
                            saw_frame = True
                            self.recovered.emit()
                        reported = False
                    except Exception as exc:
                        if not reported:
                            reported = True
                            _LOG.exception("screen grab failed")
                            self.failed.emit(
                                "Couldn't read that screen region. "
                                "Set Fortnite to Borderless Windowed, then calibrate again. "
                                f"({exc})"
                            )
                        self._stop.wait(0.5)
                        continue
                else:
                    self._stop.wait(0.3)
                    continue
                remaining = interval - (time.perf_counter() - started)
                if remaining > 0:
                    self._stop.wait(remaining)
        finally:
            if grabber is not None:
                grabber.close()


def grab_fullscreen() -> tuple[np.ndarray, tuple[int, int]]:
    import mss

    with mss.mss() as grabber:
        monitor = grabber.monitors[0]
        frame = np.array(grabber.grab(monitor), copy=True)
        return frame, (int(monitor["left"]), int(monitor["top"]))


def grab_region(region: Region) -> np.ndarray:
    import mss

    with mss.mss() as grabber:
        return np.array(grabber.grab(region.as_mss()), copy=True)
