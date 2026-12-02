"""Compact always-on-top match overlay."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from chesttracker.clock import format_clock, format_count, format_optional_clock, format_pace
from chesttracker.state import OverlayState
from chesttracker.ui.platform import set_click_through
from chesttracker.ui.theme import overlay_stylesheet


class Overlay(QWidget):
    lockRequested = Signal()
    moved = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("overlay")
        self.setWindowTitle("Chest Tracker Overlay")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(300)

        self._locked = False
        self._drag: QPoint | None = None
        self._goal_met = False
        self._opacity = 0.92
        self._hot = False
        self._status = "IDLE"
        self._style_key: tuple[bool, float, bool, str] | None = None
        self._celebration_id = 0
        self._pulse_ticks = 0

        self.panel = QFrame()
        self.panel.setObjectName("panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.panel)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        header = QHBoxLayout()
        eyebrow = QLabel("CHESTS")
        eyebrow.setObjectName("eyebrow")
        self.lock_button = QPushButton("Lock")
        self.lock_button.setObjectName("lockButton")
        self.lock_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lock_button.clicked.connect(self.lockRequested.emit)
        self.goal_chip = QLabel("GOAL")
        self.goal_chip.setObjectName("goalChip")
        self.goal_chip.setVisible(False)
        header.addWidget(eyebrow)
        header.addWidget(self.goal_chip)
        header.addStretch(1)
        header.addWidget(self.lock_button)

        self.count_label = QLabel("0 / 30")
        self.count_label.setObjectName("countLabel")

        self.progress = QProgressBar()
        self.progress.setObjectName("chestProgress")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 30)
        self.progress.setValue(0)
        self.progress.setFixedHeight(8)

        time_row = QHBoxLayout()
        self.timer_label = QLabel("00:00")
        self.timer_label.setObjectName("timerLabel")
        self.pace_label = QLabel("—")
        self.pace_label.setObjectName("paceLabel")
        self.pace_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        time_row.addWidget(self.timer_label)
        time_row.addStretch(1)
        time_row.addWidget(self.pace_label)

        goal_row = QHBoxLayout()
        self.goal_caption = QLabel("TIME TO 30")
        self.goal_caption.setObjectName("eyebrow")
        self.goal_time = QLabel("—")
        self.goal_time.setObjectName("goalTimeLabel")
        self.goal_time.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        goal_row.addWidget(self.goal_caption)
        goal_row.addStretch(1)
        goal_row.addWidget(self.goal_time)

        foot = QHBoxLayout()
        self.mode_badge = QLabel("Screen + Key")
        self.mode_badge.setObjectName("modeBadge")
        self.status_label = QLabel("●  IDLE")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        foot.addWidget(self.mode_badge)
        foot.addStretch(1)
        foot.addWidget(self.status_label)

        self.note = QLabel("")
        self.note.setObjectName("noteLabel")
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(32)

        layout.addLayout(header)
        layout.addWidget(self.count_label)
        layout.addWidget(self.progress)
        layout.addLayout(time_row)
        layout.addLayout(goal_row)
        layout.addLayout(foot)
        layout.addWidget(self.note)

        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(80)
        self._pulse_timer.timeout.connect(self._pulse)
        self._restyle()

    def apply_state(self, state: OverlayState) -> None:
        self.count_label.setText(format_count(state.chests, state.goal, goal_met=state.goal_met))
        self.goal_chip.setVisible(state.goal_met)
        self.timer_label.setText(format_clock(state.elapsed_s))
        self.pace_label.setText(format_pace(state.pace_per_min, state.elapsed_s, state.chests))
        self.goal_caption.setText(f"TIME TO {state.goal}")
        self.goal_time.setText(format_optional_clock(state.time_to_goal_s))
        self.mode_badge.setText(state.mode_label)
        self.status_label.setText(f"●  {state.status}")
        self.note.setText(state.note)
        self.progress.setMaximum(max(1, state.goal))
        self.progress.setValue(min(max(state.chests, 0), state.goal))
        self.lock_button.setVisible(not state.locked)
        self._goal_met = state.goal_met
        self._opacity = state.opacity
        self._status = state.status
        if state.celebration_id != self._celebration_id:
            self._celebration_id = state.celebration_id
            if state.goal_met:
                self._start_pulse()
        if state.locked != self._locked:
            self._locked = state.locked
            set_click_through(self, state.locked)
        self._restyle()

    def bump(self) -> None:
        from chesttracker.ui.platform import bump_topmost

        bump_topmost(self)

    def _start_pulse(self) -> None:
        self._pulse_ticks = 0
        self._hot = True
        self._pulse_timer.start()

    def _pulse(self) -> None:
        self._pulse_ticks += 1
        self._hot = self._pulse_ticks % 2 == 0
        if self._pulse_ticks >= 12:
            self._pulse_timer.stop()
            self._hot = False
        self._restyle()

    def _restyle(self) -> None:
        key = (self._goal_met, round(self._opacity, 2), self._hot, self._status)
        if key == self._style_key:
            return
        self._style_key = key
        self.setStyleSheet(
            overlay_stylesheet(
                opacity=self._opacity,
                goal_met=self._goal_met,
                hot=self._hot,
                status=self._status,
            )
        )

    def mousePressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton and not self._locked:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if (
            self._drag is not None
            and not self._locked
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            self.move(event.globalPosition().toPoint() - self._drag)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._drag is not None:
            self._drag = None
            self.moved.emit(self.x(), self.y())
        super().mouseReleaseEvent(event)
