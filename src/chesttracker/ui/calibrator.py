"""One-drag calibration on a frozen screenshot, plus the 3-second countdown."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from chesttracker.geom import Region, fit_scale, screen_region, selection_from_points
from chesttracker.ui.images import numpy_to_qimage
from chesttracker.ui.theme import MAIN_QSS


class ImageCanvas(QWidget):
    selectionChanged = Signal()
    scaleChanged = Signal(float)

    def __init__(self, image: np.ndarray) -> None:
        super().__init__()
        self.image = image
        self.image_height, self.image_width = image.shape[:2]
        self._pixmap = QPixmap.fromImage(numpy_to_qimage(image))
        self.scale = 1.0
        self.selection: tuple[int, int, int, int] | None = None
        self._anchor: tuple[int, int] | None = None
        self._current: tuple[int, int] | None = None
        self.setMouseTracking(True)
        self.set_scale(1.0, notify=False)

    def set_scale(self, scale: float, *, notify: bool = True) -> None:
        self.scale = min(4.0, max(0.1, float(scale)))
        self.setFixedSize(
            max(1, int(round(self.image_width * self.scale))),
            max(1, int(round(self.image_height * self.scale))),
        )
        self.update()
        if notify:
            self.scaleChanged.emit(self.scale)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(self.rect(), self._pixmap)
        rect = self._rubber_band()
        if rect is not None:
            painter.setPen(QPen(QColor("#e0b15c"), 2))
            painter.setBrush(QColor(224, 177, 92, 50))
            painter.drawRect(rect)
        painter.end()

    def mousePressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._anchor = self._to_image(event.position())
        self._current = self._anchor
        self.selection = None
        self.selectionChanged.emit()
        self.update()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._anchor is None:
            return
        self._current = self._to_image(event.position())
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._anchor is None or event.button() != Qt.MouseButton.LeftButton:
            return
        end = self._to_image(event.position())
        self.selection = selection_from_points(
            self._anchor[0],
            self._anchor[1],
            end[0],
            end[1],
            self.image_width,
            self.image_height,
        )
        self._anchor = None
        self._current = None
        self.selectionChanged.emit()
        self.update()

    def wheelEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.1 if delta > 0 else 1 / 1.1
        self.set_scale(self.scale * factor)
        event.accept()

    def _to_image(self, position) -> tuple[int, int]:  # type: ignore[no-untyped-def]
        x = int(position.x() / self.scale)
        y = int(position.y() / self.scale)
        return (
            min(max(x, 0), max(0, self.image_width - 1)),
            min(max(y, 0), max(0, self.image_height - 1)),
        )

    def _rubber_band(self) -> QRect | None:
        if self._anchor is not None and self._current is not None:
            x0, y0 = self._anchor
            x1, y1 = self._current
        elif self.selection is not None:
            x0, y0, width, height = self.selection
            x1, y1 = x0 + width, y0 + height
        else:
            return None
        left, right = sorted((x0, x1))
        top, bottom = sorted((y0, y1))
        return QRect(
            int(left * self.scale),
            int(top * self.scale),
            max(1, int((right - left) * self.scale)),
            max(1, int((bottom - top) * self.scale)),
        )


class CropDialog(QDialog):
    def __init__(
        self,
        image: np.ndarray,
        origin: tuple[int, int],
        parent: QWidget | None = None,
        note: str = "",
    ) -> None:
        super().__init__(parent)
        self.image = image
        self.origin = origin
        self.setWindowTitle("Select the chest prompt")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setStyleSheet(MAIN_QSS)
        self.setMinimumSize(720, 480)
        self._fitted = False

        self.canvas = ImageCanvas(image)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidget(self.canvas)
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)

        intro = QLabel(
            "Drag a box around the Search Chest prompt or the chest XP popup. "
            "Include a little of the background, then press Save."
        )
        intro.setWordWrap(True)
        self.hint = QLabel(note or "A tight box is more accurate.")
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)

        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(10, 400)
        self.zoom.setValue(100)
        self.zoom.valueChanged.connect(lambda value: self.canvas.set_scale(value / 100))
        self.canvas.scaleChanged.connect(self._sync_zoom)
        self.canvas.selectionChanged.connect(self._on_selection)

        fit_btn = QPushButton("Fit")
        fit_btn.clicked.connect(self.fit)
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("primary")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)

        controls = QHBoxLayout()
        controls.addWidget(fit_btn)
        controls.addWidget(QLabel("Zoom"))
        controls.addWidget(self.zoom, 1)
        controls.addWidget(self.save_btn)
        controls.addWidget(cancel)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.hint)
        layout.addWidget(self.scroll_area, 1)
        layout.addLayout(controls)
        self._place()

    def _place(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(960, 640)
            return
        geo = screen.availableGeometry()
        self.resize(int(geo.width() * 0.78), int(geo.height() * 0.78))

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().showEvent(event)
        if not self._fitted:
            self._fitted = True
            self.fit()

    def fit(self) -> None:
        viewport = self.scroll_area.viewport().size()
        scale = fit_scale(
            self.canvas.image_width,
            self.canvas.image_height,
            max(1, viewport.width() - 8),
            max(1, viewport.height() - 8),
        )
        self.canvas.set_scale(scale)

    def _sync_zoom(self, scale: float) -> None:
        self.zoom.blockSignals(True)
        self.zoom.setValue(int(round(scale * 100)))
        self.zoom.blockSignals(False)

    def _on_selection(self) -> None:
        selection = self.canvas.selection
        self.save_btn.setEnabled(selection is not None)
        if selection is None:
            self.hint.setText("Drag a box around the prompt. A tight box is more accurate.")
            return
        _x, _y, width, height = selection
        if width > 900 or height > 500:
            self.hint.setText(f"{width}×{height}. A tight box around the prompt is more accurate.")
        else:
            self.hint.setText(f"Box is {width}×{height}. Save when it covers the prompt.")

    def _save(self) -> None:
        if self.canvas.selection is None:
            return
        self.accept()

    def chosen_crop(self) -> np.ndarray:
        if self.canvas.selection is None:
            raise RuntimeError("no selection")
        x, y, width, height = self.canvas.selection
        return self.image[y : y + height, x : x + width].copy()

    def chosen_region(self) -> Region:
        if self.canvas.selection is None:
            raise RuntimeError("no selection")
        x, y, width, height = self.canvas.selection
        return screen_region(self.origin, x, y, width, height)


class CaptureCountdown(QWidget):
    finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.label = QLabel("Look at a chest.\nCapturing in 3…")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet(
            "color: #1a1408; background: #e0b15c; border-radius: 14px; "
            "padding: 16px 22px; font-size: 18px; font-weight: 700;"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label)
        self._remaining = 3
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

    def start(self, seconds: int = 3) -> None:
        self._remaining = max(1, seconds)
        self._render()
        self.adjustSize()
        self._place()
        self.show()
        self._timer.start()

    def _tick(self) -> None:
        self._remaining -= 1
        if self._remaining <= 0:
            self._timer.stop()
            self.hide()
            QTimer.singleShot(120, self.finished.emit)
            return
        self._render()

    def _render(self) -> None:
        self.label.setText(f"Look at a chest.\nCapturing in {self._remaining}…")
        self.adjustSize()

    def _place(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            self.move(QPoint(40, 40))
            return
        geo = screen.availableGeometry()
        self.adjustSize()
        self.move(geo.center().x() - self.width() // 2, geo.top() + 24)
