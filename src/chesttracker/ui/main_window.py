"""History, detection, and hotkey window. The gameplay overlay is separate."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from chesttracker.clock import (
    format_clock,
    format_count,
    format_optional_clock,
    format_pace,
    format_seconds,
    format_when,
)
from chesttracker.keys import pretty_key
from chesttracker.settings import MODES, Settings, clamp_hold_pair
from chesttracker.state import OverlayState
from chesttracker.storage.history import HistorySummary, MatchRecord
from chesttracker.ui.theme import MAIN_QSS

_MODE_COPY = (
    (
        "hybrid",
        "Screen + Key",
        "Counts the Chest XP popup with no key held, so broken chests count too. "
        "The interact key is only a backup until you calibrate.",
    ),
    (
        "screen",
        "Screen Only",
        "Chest XP popup only, including chests you break. Ammo-box samples are skipped.",
    ),
    (
        "key",
        "Key Backup",
        "Interact-key hold only. Use this if an update changes the HUD.",
    ),
)


def _format_average(value: float | None) -> str:
    if value is None:
        return "—"
    text = f"{value:.1f}"
    if text.endswith(".0"):
        return text[:-2]
    return text


_HOTKEY_FIELDS = (
    ("start_end", "Start / end match"),
    ("reset", "Reset the current match"),
    ("minus", "Remove one chest"),
    ("pause", "Pause / resume detection"),
    ("toggle_overlay", "Show / hide overlay"),
    ("lock_overlay", "Lock overlay (click-through)"),
    ("calibrate", "Calibrate from the screen"),
)


class MainWindow(QMainWindow):
    startEndRequested = Signal()
    resetRequested = Signal()
    pauseRequested = Signal()
    plusRequested = Signal()
    minusRequested = Signal()
    calibrateLiveRequested = Signal()
    calibrateFileRequested = Signal()
    snapTemplateRequested = Signal()
    ignoreSnapRequested = Signal()
    clearCalibrationRequested = Signal()
    exportRequested = Signal()
    deleteRequested = Signal(int)
    clearHistoryRequested = Signal()
    keyCaptureRequested = Signal(str)
    settingChanged = Signal()
    lockRequested = Signal()
    overlayToggleRequested = Signal()
    chimeRequested = Signal()
    soundRecordRequested = Signal()
    quitRequested = Signal()
    pageChanged = Signal(int)
    hiddenToTray = Signal()

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.tray_available = False
        self.force_quit = False
        self.key_buttons: dict[str, QPushButton] = {}
        self.setWindowTitle("Chest Tracker")
        self.setMinimumSize(860, 620)
        self.resize(980, 720)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(16, 16, 16, 12)
        shell.setSpacing(16)

        nav = QFrame()
        nav.setObjectName("navBar")
        nav.setFixedWidth(196)
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(10, 12, 10, 12)
        word = QLabel("CHEST TRACKER")
        word.setObjectName("eyebrow")
        nav_layout.addWidget(word)
        nav_layout.addSpacing(8)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for index, name in enumerate(("Play", "Detection", "Hotkeys", "History")):
            button = QPushButton(name)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if index == 0:
                button.setChecked(True)
            self.nav_group.addButton(button, index)
            nav_layout.addWidget(button)
        nav_layout.addStretch(1)
        version = QLabel("Local only")
        version.setObjectName("muted")
        nav_layout.addWidget(version)

        self.stack = QStackedWidget()
        self.banner = QLabel("")
        self.banner.setObjectName("banner")
        self.banner.setWordWrap(True)
        self.banner.setVisible(False)
        content = QVBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(10)
        content.addWidget(self.banner)
        content.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_play())
        self.stack.addWidget(self._build_detection())
        self.stack.addWidget(self._build_hotkeys())
        self.stack.addWidget(self._build_history())
        self.nav_group.idClicked.connect(self.stack.setCurrentIndex)
        self.nav_group.idClicked.connect(self.pageChanged.emit)

        shell.addWidget(nav)
        shell.addLayout(content, 1)
        self.setStatusBar(QStatusBar())
        self.setStyleSheet(MAIN_QSS)
        self.refresh_help()
        self._refresh_key_labels()

    def show_normal(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self.tray_available and not self.force_quit:
            event.ignore()
            self.hide()
            self.hiddenToTray.emit()
            return
        super().closeEvent(event)

    def set_banner(self, text: str) -> None:
        self.banner.setText(text)
        self.banner.setVisible(bool(text))

    def set_status(self, text: str) -> None:
        self.statusBar().showMessage(text, 8000)

    def set_conflicts(self, messages: list[str]) -> None:
        self.conflict_label.setText(" ".join(messages))
        self.conflict_label.setVisible(bool(messages))

    def set_live(self, state: OverlayState) -> None:
        self.live_count.setText(format_count(state.chests, state.goal, goal_met=state.goal_met))
        self._mark(self.live_count, state.goal_met)
        self.live_milestone.setVisible(state.goal_met)
        self.live_timer.setText(format_clock(state.elapsed_s))
        self.live_pace.setText(format_pace(state.pace_per_min, state.elapsed_s, state.chests))
        self.live_goal_caption.setText(f"Time to {state.goal}")
        self.live_goal_time.setText(format_optional_clock(state.time_to_goal_s))
        self.live_mode.setText(state.mode_label)
        self.live_status.setText(state.status)
        status_colors = {"WATCHING": "#8fd0a8", "PAUSED": "#e0b15c", "IDLE": "#9a958c"}
        self.live_status.setStyleSheet(
            f"color: {status_colors.get(state.status, '#9a958c')}; font-weight: 700;"
        )
        goal_color = "#ffd78a" if state.goal_met else "#f3efe6"
        self.live_goal_time.setStyleSheet(f"color: {goal_color}; font-weight: 700;")
        self.live_progress.setMaximum(max(1, state.goal))
        self.live_progress.setValue(min(max(state.chests, 0), state.goal))
        active = state.status != "IDLE"
        self.start_button.setText("End and save" if active else "Start match")
        self.pause_button.setEnabled(active)
        self.pause_button.setText("Resume" if state.status == "PAUSED" else "Pause")
        self.reset_button.setEnabled(active)

    def set_last_hold(self, text: str) -> None:
        self.last_hold.setText(text)

    def set_calibration(
        self,
        region_text: str,
        template_ready: bool,
        capture_text: str,
        ignore_ready: bool = False,
    ) -> None:
        self.region_value.setText(region_text)
        self.template_value.setText("Ready" if template_ready else "Not set")
        self.ignore_value.setText("Ready" if ignore_ready else "Not set")
        self.capture_value.setText(capture_text)

    def set_score(self, score: float | None, threshold: float, decision: str = "none") -> None:
        if score is None:
            self.score_label.setText("Match: —")
            return
        if decision == "ignore":
            self.score_label.setText(f"Ammo box {score:.2f} — not counted")
            return
        word = "chest" if decision == "chest" or score >= threshold else "not yet"
        self.score_label.setText(f"Match: {score:.2f}  ({word}, needs {threshold:.2f})")

    def set_preview(self, image: QImage | None) -> None:
        if image is None or image.isNull():
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Preview shows up here after calibration.")
            return
        self.preview.setText("")
        pixmap = QPixmap.fromImage(image)
        self.preview.setPixmap(
            pixmap.scaled(
                self.preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def set_history(self, records: list[MatchRecord], summary: HistorySummary, goal: int) -> None:
        self.best_title.setText(f"Best time to {goal}")
        self.best_value.setText(format_optional_clock(summary.best_time_s))
        self.avg_value.setText(_format_average(summary.average_chests))
        self.games_value.setText(str(summary.games))
        self.goals_value.setText(str(summary.goals_met))
        self.history_table.setRowCount(len(records))
        for row, record in enumerate(records):
            values = [
                format_when(record.started_at),
                str(record.chests),
                "Yes" if record.goal_met else "No",
                format_clock(record.duration_s),
                format_optional_clock(record.time_to_goal_s),
                format_seconds(record.avg_seconds_per_chest, 1),
            ]
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if column == 0 and record.id is not None:
                    item.setData(Qt.ItemDataRole.UserRole, record.id)
                if column:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.history_table.setItem(row, column, item)
        self.empty_history.setVisible(not records)

    def arm_key_capture(self, field: str) -> None:
        for name, button in self.key_buttons.items():
            button.setEnabled(name == field)
            if name == field:
                button.setText("Press a key…")

    def disarm_key_capture(self) -> None:
        for button in self.key_buttons.values():
            button.setEnabled(True)
        self._refresh_key_labels()

    def set_key_label(self, field: str, key_name: str) -> None:
        button = self.key_buttons.get(field)
        if button is not None:
            button.setText(pretty_key(key_name))
            button.setEnabled(True)
        self.refresh_help()

    def refresh_help(self) -> None:
        hotkeys = self.settings.hotkeys
        self.steps.setText(
            "1. In Fortnite, set Display Mode to Borderless Windowed.\n"
            "2. Break or search a chest so the Chest XP popup is visible.\n"
            f"3. Press {pretty_key(hotkeys.calibrate)} and drag a box around that Chest XP popup.\n"
            f"4. Press {pretty_key(hotkeys.start_end)} to start. The overlay counts from there."
        )
        plus_key = pretty_key(hotkeys.plus)
        self.plus_button.setText("+1 Chest")
        self.plus_hint.setText(f"Tap {plus_key} to add 1 chest. One press, no hold.")
        self.hotkey_line.setText(
            f"Tap {plus_key} for +1 Chest.  "
            f"{pretty_key(hotkeys.start_end)} start/end    "
            f"{pretty_key(hotkeys.minus)} −1    "
            f"{pretty_key(hotkeys.pause)} pause    "
            f"{pretty_key(hotkeys.toggle_overlay)} hide    "
            f"{pretty_key(hotkeys.lock_overlay)} lock"
        )

    def _build_play(self) -> QWidget:
        page, layout = self._page()
        title = QLabel("Track chests. Hit 30. See how fast.")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(title)

        actions = QHBoxLayout()
        self.start_button = QPushButton("Start match")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.startEndRequested.emit)
        self.reset_button = QPushButton("Reset")
        self.reset_button.setEnabled(False)
        self.reset_button.clicked.connect(self.resetRequested.emit)
        self.pause_button = QPushButton("Pause")
        self.pause_button.setEnabled(False)
        self.pause_button.clicked.connect(self.pauseRequested.emit)
        self.plus_button = QPushButton("+1 Chest")
        self.plus_button.clicked.connect(self.plusRequested.emit)
        self.minus_button = QPushButton("−1")
        self.minus_button.clicked.connect(self.minusRequested.emit)
        for button in (
            self.start_button,
            self.reset_button,
            self.pause_button,
            self.plus_button,
            self.minus_button,
        ):
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        count_row = QHBoxLayout()
        self.live_count = QLabel("0 / 30")
        self.live_count.setObjectName("liveCount")
        self.live_milestone = QLabel("Goal met")
        self.live_milestone.setObjectName("goalChip")
        self.live_milestone.setVisible(False)
        count_row.addWidget(self.live_count)
        count_row.addWidget(self.live_milestone)
        count_row.addStretch(1)
        self.live_progress = QProgressBar()
        self.live_progress.setObjectName("chestProgress")
        self.live_progress.setTextVisible(False)
        self.live_progress.setRange(0, 30)
        self.live_progress.setFixedHeight(8)
        time_row = QHBoxLayout()
        self.live_timer = QLabel("00:00")
        self.live_pace = QLabel("—")
        time_row.addWidget(self.live_timer)
        time_row.addStretch(1)
        time_row.addWidget(self.live_pace)
        goal_row = QHBoxLayout()
        self.live_goal_caption = QLabel("Time to 30")
        self.live_goal_caption.setObjectName("eyebrow")
        self.live_goal_time = QLabel("—")
        goal_row.addWidget(self.live_goal_caption)
        goal_row.addStretch(1)
        goal_row.addWidget(self.live_goal_time)
        badge_row = QHBoxLayout()
        self.live_mode = QLabel("Screen + Key")
        self.live_status = QLabel("IDLE")
        self.live_status.setObjectName("eyebrow")
        badge_row.addWidget(self.live_mode)
        badge_row.addStretch(1)
        badge_row.addWidget(self.live_status)
        card_layout.addLayout(count_row)
        card_layout.addWidget(self.live_progress)
        card_layout.addLayout(time_row)
        card_layout.addLayout(goal_row)
        card_layout.addLayout(badge_row)
        layout.addWidget(card)

        overlay_card = QFrame()
        overlay_card.setObjectName("card")
        overlay_layout = QVBoxLayout(overlay_card)
        overlay_layout.addWidget(self._heading("Overlay"))
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel("Opacity"))
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(60, 100)
        self.opacity.setValue(int(round(self.settings.overlay_opacity * 100)))
        self.opacity_label = QLabel(f"{self.opacity.value()}%")
        self.opacity.valueChanged.connect(self._opacity_changed)
        opacity_row.addWidget(self.opacity, 1)
        opacity_row.addWidget(self.opacity_label)
        overlay_layout.addLayout(opacity_row)
        goal_row = QHBoxLayout()
        goal_row.addWidget(QLabel("Goal"))
        self.goal_spin = QSpinBox()
        self.goal_spin.setRange(30, 99)
        self.goal_spin.setValue(self.settings.goal)
        self.goal_spin.valueChanged.connect(self._goal_changed)
        goal_row.addWidget(self.goal_spin)
        goal_row.addStretch(1)
        overlay_layout.addLayout(goal_row)
        self.chime_box = QCheckBox("Play a soft chime when you hit the goal")
        self.chime_box.setChecked(self.settings.chime_enabled)
        self.chime_box.toggled.connect(self._chime_changed)
        overlay_layout.addWidget(self.chime_box)
        extra = QHBoxLayout()
        hide = QPushButton("Show / hide overlay")
        hide.clicked.connect(self.overlayToggleRequested.emit)
        lock = QPushButton("Lock overlay")
        lock.clicked.connect(self.lockRequested.emit)
        chime = QPushButton("Play chime")
        chime.clicked.connect(self.chimeRequested.emit)
        extra.addWidget(hide)
        extra.addWidget(lock)
        extra.addWidget(chime)
        extra.addStretch(1)
        overlay_layout.addLayout(extra)
        layout.addWidget(overlay_card)

        setup = QFrame()
        setup.setObjectName("card")
        setup_layout = QVBoxLayout(setup)
        setup_layout.addWidget(self._heading("Calibrate in about 15 seconds"))
        self.steps = QLabel("")
        self.steps.setObjectName("steps")
        self.steps.setWordWrap(True)
        setup_layout.addWidget(self.steps)
        self.hotkey_line = QLabel("")
        self.hotkey_line.setObjectName("muted")
        self.hotkey_line.setWordWrap(True)
        setup_layout.addWidget(self.hotkey_line)
        self.plus_hint = QLabel("")
        self.plus_hint.setObjectName("plusHint")
        self.plus_hint.setWordWrap(True)
        setup_layout.addWidget(self.plus_hint)
        layout.addWidget(setup)

        safety = QLabel(
            "Chest Tracker reads a small piece of your screen, the timing of your interact key, "
            "and, if you turn it on, the game audio already playing on this PC. "
            "It leaves Fortnite's process, memory, and controls alone."
        )
        safety.setObjectName("safety")
        safety.setWordWrap(True)
        layout.addWidget(safety)
        quit_row = QHBoxLayout()
        quit_btn = QPushButton("Quit")
        quit_btn.clicked.connect(self.quitRequested.emit)
        quit_row.addStretch(1)
        quit_row.addWidget(quit_btn)
        layout.addLayout(quit_row)
        layout.addStretch(1)
        return page

    def _build_detection(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._heading("How a chest gets counted"))
        for mode, title, blurb in _MODE_COPY:
            card = QFrame()
            card.setObjectName("card")
            card_layout = QVBoxLayout(card)
            radio = QRadioButton(title)
            radio.setChecked(self.settings.mode == mode)
            radio.toggled.connect(lambda checked, picked=mode: self._set_mode(picked, checked))
            text = QLabel(blurb)
            text.setObjectName("muted")
            text.setWordWrap(True)
            card_layout.addWidget(radio)
            card_layout.addWidget(text)
            layout.addWidget(card)
            if mode == self.settings.mode:
                radio.setChecked(True)

        audio = QFrame()
        audio.setObjectName("card")
        audio_layout = QVBoxLayout(audio)
        audio_layout.addWidget(self._heading("Game audio"))
        self.sound_box = QCheckBox("Count chests from game audio")
        self.sound_box.setChecked(self.settings.sound_enabled)
        self.sound_box.toggled.connect(self._sound_toggled)
        audio_layout.addWidget(self.sound_box)
        audio_help = QLabel(
            "Listens to what this PC is playing, not the microphone. "
            "Record once while you open or break a chest. The hum you hear just "
            "standing near a chest is ignored, and ammo boxes are not counted. "
            "Loud music or Discord on the same output can miss a chest or add an extra one."
        )
        audio_help.setObjectName("muted")
        audio_help.setWordWrap(True)
        audio_layout.addWidget(audio_help)
        sens_row = QHBoxLayout()
        sens_row.addWidget(QLabel("Sensitivity"))
        self.sound_sensitivity = QSlider(Qt.Orientation.Horizontal)
        self.sound_sensitivity.setRange(0, 100)
        self.sound_sensitivity.setValue(int(round(self.settings.sound_sensitivity * 100)))
        self.sound_sensitivity_label = QLabel(f"{self.sound_sensitivity.value()}%")
        self.sound_sensitivity.valueChanged.connect(self._sound_sensitivity_changed)
        sens_row.addWidget(self.sound_sensitivity, 1)
        sens_row.addWidget(self.sound_sensitivity_label)
        audio_layout.addLayout(sens_row)
        sens_hint = QLabel("Higher catches a quieter chest. Lower ignores more of the room.")
        sens_hint.setObjectName("muted")
        sens_hint.setWordWrap(True)
        audio_layout.addWidget(sens_hint)
        record_row = QHBoxLayout()
        self.sound_record = QPushButton("Record chest sound")
        self.sound_record.setObjectName("primary")
        self.sound_record.clicked.connect(self.soundRecordRequested.emit)
        record_row.addWidget(self.sound_record)
        record_row.addStretch(1)
        audio_layout.addLayout(record_row)
        self.sound_status = QLabel("Off until you record a chest sound.")
        self.sound_status.setObjectName("muted")
        self.sound_status.setWordWrap(True)
        audio_layout.addWidget(self.sound_status)
        self._sound_ready = False
        layout.addWidget(audio)

        key_card = QFrame()
        key_card.setObjectName("card")
        key_layout = QVBoxLayout(key_card)
        key_layout.addWidget(self._heading("Interact key"))
        key_row = QHBoxLayout()
        key_row.addWidget(QLabel("Hold this key to open a chest"))
        key_row.addStretch(1)
        key_row.addWidget(self._key_button("interact", self.settings.interact_key))
        key_layout.addLayout(key_row)
        self.last_hold = QLabel("Last hold: —   Open one chest, then read this number.")
        self.last_hold.setObjectName("lastHold")
        self.last_hold.setWordWrap(True)
        key_layout.addWidget(self.last_hold)
        layout.addWidget(key_card)

        hold = QFrame()
        hold.setObjectName("card")
        hold_layout = QVBoxLayout(hold)
        hold_layout.addWidget(self._heading("Hold time"))
        hint = QLabel(
            "A chest counts when you let go of the interact key between these two times. "
            "Taps are ignored. If real chests are slower, choose Typical chest."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        hold_layout.addWidget(hint)
        spins = QHBoxLayout()
        self.min_hold = self._seconds_box(0.05, 3.0, self.settings.min_hold_s)
        self.max_hold = self._seconds_box(0.10, 5.0, self.settings.max_hold_s)
        self.min_hold.valueChanged.connect(self._holds_changed)
        self.max_hold.valueChanged.connect(self._holds_changed)
        spins.addWidget(QLabel("Shortest"))
        spins.addWidget(self.min_hold)
        spins.addWidget(QLabel("Longest"))
        spins.addWidget(self.max_hold)
        spins.addStretch(1)
        hold_layout.addLayout(spins)
        presets = QHBoxLayout()
        for label, low, high in (
            ("Fast 0.45–0.65", 0.45, 0.65),
            ("Typical chest 0.40–1.10", 0.40, 1.10),
            ("Wide 0.30–1.60", 0.30, 1.60),
        ):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, a=low, b=high: self._apply_preset(a, b))
            presets.addWidget(button)
        presets.addStretch(1)
        hold_layout.addLayout(presets)
        cool = QHBoxLayout()
        cool.addWidget(QLabel("Cooldown"))
        self.cooldown = QDoubleSpinBox()
        self.cooldown.setRange(0.30, 5.0)
        self.cooldown.setSingleStep(0.05)
        self.cooldown.setDecimals(2)
        self.cooldown.setSuffix(" s")
        self.cooldown.setValue(self.settings.cooldown_s)
        self.cooldown.valueChanged.connect(self._cooldown_changed)
        cool.addWidget(self.cooldown)
        cool.addWidget(QLabel("Ignore a second hit this soon after a count."))
        cool.addStretch(1)
        hold_layout.addLayout(cool)
        layout.addWidget(hold)

        tune = QFrame()
        tune.setObjectName("card")
        tune_layout = QVBoxLayout(tune)
        tune_layout.addWidget(self._heading("Screen match"))
        threshold_row = QHBoxLayout()
        threshold_row.addWidget(QLabel("How close the picture must look"))
        self.threshold = QSlider(Qt.Orientation.Horizontal)
        self.threshold.setRange(50, 97)
        self.threshold.setValue(int(round(self.settings.match_threshold * 100)))
        self.threshold_label = QLabel(f"{self.threshold.value()}%")
        self.threshold.valueChanged.connect(self._threshold_changed)
        threshold_row.addWidget(self.threshold, 1)
        threshold_row.addWidget(self.threshold_label)
        tune_layout.addLayout(threshold_row)
        fps_row = QHBoxLayout()
        fps_row.addWidget(QLabel("Checks per second"))
        self.fps = QSlider(Qt.Orientation.Horizontal)
        self.fps.setRange(2, 12)
        self.fps.setValue(self.settings.capture_fps)
        self.fps_label = QLabel(str(self.settings.capture_fps))
        self.fps.valueChanged.connect(self._fps_changed)
        fps_row.addWidget(self.fps, 1)
        fps_row.addWidget(self.fps_label)
        tune_layout.addLayout(fps_row)
        fps_hint = QLabel("5 is plenty and stays light on your PC. Lower it if you want even less.")
        fps_hint.setObjectName("muted")
        fps_hint.setWordWrap(True)
        tune_layout.addWidget(fps_hint)
        layout.addWidget(tune)

        calib = QFrame()
        calib.setObjectName("card")
        calib_layout = QVBoxLayout(calib)
        calib_layout.addWidget(self._heading("Calibration"))
        buttons = QHBoxLayout()
        live = QPushButton("Calibrate from screen")
        live.setObjectName("primary")
        live.clicked.connect(self.calibrateLiveRequested.emit)
        snap = QPushButton("Refresh template")
        snap.clicked.connect(self.snapTemplateRequested.emit)
        ignore = QPushButton("Snap Ammo Box ignore")
        ignore.clicked.connect(self.ignoreSnapRequested.emit)
        from_file = QPushButton("From screenshot…")
        from_file.clicked.connect(self.calibrateFileRequested.emit)
        clear = QPushButton("Clear")
        clear.clicked.connect(self._confirm_clear_calibration)
        for button in (live, snap, ignore, from_file, clear):
            buttons.addWidget(button)
        buttons.addStretch(1)
        calib_layout.addLayout(buttons)
        explain = QLabel(
            "Calibrate on the Chest XP popup so searched and broken chests both count.\n"
            "Optional: snap an Ammo Box ignore sample so ammo boxes are skipped."
        )
        explain.setObjectName("muted")
        explain.setWordWrap(True)
        calib_layout.addWidget(explain)
        facts = QGridLayout()
        self.region_value = QLabel("Not set")
        self.template_value = QLabel("Not set")
        self.ignore_value = QLabel("Not set")
        self.capture_value = QLabel("Waiting")
        self.score_label = QLabel("Match: —")
        self.score_label.setObjectName("scoreLabel")
        for row, (name, widget) in enumerate(
            (
                ("Region", self.region_value),
                ("Template", self.template_value),
                ("Ammo ignore", self.ignore_value),
                ("Screen", self.capture_value),
            )
        ):
            label = QLabel(name)
            label.setObjectName("eyebrow")
            facts.addWidget(label, row, 0)
            facts.addWidget(widget, row, 1)
        calib_layout.addLayout(facts)
        calib_layout.addWidget(self.score_label)
        self.preview = QLabel("Preview shows up here after calibration.")
        self.preview.setObjectName("previewLabel")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(360, 150)
        self.preview.setWordWrap(True)
        calib_layout.addWidget(self.preview)
        layout.addWidget(calib)
        layout.addStretch(1)
        return page

    def _build_hotkeys(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._heading("Hotkeys"))
        plus_card = QFrame()
        plus_card.setObjectName("card")
        plus_layout = QVBoxLayout(plus_card)
        plus_title = QLabel("+1 Chest")
        plus_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        plus_layout.addWidget(plus_title)
        plus_help = QLabel(
            "One tap adds a chest and starts the match timer if it is not running. "
            "It is not blocked by the screen or key cooldown. If the chest sound just "
            "counted that same chest, the tap does not add another. "
            "Click the key, then press any key."
        )
        plus_help.setObjectName("muted")
        plus_help.setWordWrap(True)
        plus_layout.addWidget(plus_help)
        plus_row = QHBoxLayout()
        plus_row.addWidget(QLabel("+1 Chest key"))
        plus_row.addStretch(1)
        plus_row.addWidget(self._key_button("plus", self.settings.hotkeys.plus))
        plus_layout.addLayout(plus_row)
        layout.addWidget(plus_card)
        intro = QLabel(
            "Click a button, then press the key you want. Esc cancels. "
            "These work even when Fortnite is in front. The interact key is on Detection."
        )
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        layout.addWidget(intro)
        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        for field, label in _HOTKEY_FIELDS:
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            row.addStretch(1)
            row.addWidget(self._key_button(field, getattr(self.settings.hotkeys, field)))
            card_layout.addLayout(row)
        self.conflict_label = QLabel("")
        self.conflict_label.setObjectName("conflictLabel")
        self.conflict_label.setWordWrap(True)
        self.conflict_label.setVisible(False)
        card_layout.addWidget(self.conflict_label)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _build_history(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._heading("Match history"))
        stats = QHBoxLayout()
        best_card, self.best_title, self.best_value = self._stat("Best time to 30")
        avg_card, self.avg_title, self.avg_value = self._stat("Average chests")
        games_card, self.games_title, self.games_value = self._stat("Games")
        goals_card, self.goals_title, self.goals_value = self._stat("Goals hit")
        for card in (best_card, avg_card, games_card, goals_card):
            stats.addWidget(card, 1)
        layout.addLayout(stats)

        self.empty_history = QLabel(
            "No matches yet. Play a game, then press End and save. It will show up here."
        )
        self.empty_history.setObjectName("emptyHistory")
        self.empty_history.setWordWrap(True)
        layout.addWidget(self.empty_history)

        self.history_table = QTableWidget(0, 6)
        self.history_table.setHorizontalHeaderLabels(
            ["When", "Chests", "Goal met", "Length", "Time to goal", "Sec/chest"]
        )
        self.history_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.history_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.history_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setShowGrid(False)
        self.history_table.setMinimumHeight(220)
        header = self.history_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 6):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.history_table)

        buttons = QHBoxLayout()
        export = QPushButton("Export CSV")
        export.setObjectName("primary")
        export.clicked.connect(self.exportRequested.emit)
        delete = QPushButton("Delete selected")
        delete.clicked.connect(self._request_delete)
        clear = QPushButton("Clear history")
        clear.clicked.connect(self._request_clear)
        buttons.addWidget(export)
        buttons.addWidget(delete)
        buttons.addWidget(clear)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        note = QLabel("Saved on this PC, in the data folder next to the app. Nothing is uploaded.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def _page(self) -> tuple[QScrollArea, QVBoxLayout]:
        inner = QWidget()
        inner.setObjectName("root")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 8, 8)
        layout.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)
        return scroll, layout

    def _heading(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-size: 16px; font-weight: 700;")
        return label

    def _stat(self, title: str) -> tuple[QFrame, QLabel, QLabel]:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        value = QLabel("—")
        value.setObjectName("statValue")
        layout.addWidget(title_label)
        layout.addWidget(value)
        return card, title_label, value

    def _key_button(self, field: str, current: str) -> QPushButton:
        button = QPushButton(pretty_key(current))
        button.setObjectName(f"key-{field}")
        button.setMinimumWidth(88)
        button.clicked.connect(lambda: self.keyCaptureRequested.emit(field))
        self.key_buttons[field] = button
        return button

    def _seconds_box(self, low: float, high: float, value: float) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setRange(low, high)
        box.setSingleStep(0.05)
        box.setDecimals(2)
        box.setSuffix(" s")
        box.setValue(value)
        return box

    def _refresh_key_labels(self) -> None:
        self.set_key_label("interact", self.settings.interact_key)
        self.set_key_label("plus", self.settings.hotkeys.plus)
        for field, _label in _HOTKEY_FIELDS:
            self.set_key_label(field, getattr(self.settings.hotkeys, field))

    def _set_mode(self, mode: str, checked: bool) -> None:
        if not checked or mode not in MODES or self.settings.mode == mode:
            return
        self.settings.mode = mode
        self.settingChanged.emit()

    def _goal_changed(self, value: int) -> None:
        self.settings.goal = int(value)
        self.settingChanged.emit()

    def _opacity_changed(self, value: int) -> None:
        self.settings.overlay_opacity = value / 100
        self.opacity_label.setText(f"{value}%")
        self.settingChanged.emit()

    def _chime_changed(self, checked: bool) -> None:
        self.settings.chime_enabled = bool(checked)
        self.settingChanged.emit()

    def _holds_changed(self) -> None:
        low, high = clamp_hold_pair(self.min_hold.value(), self.max_hold.value())
        self._write_spin(self.min_hold, low)
        self._write_spin(self.max_hold, high)
        self.settings.min_hold_s = low
        self.settings.max_hold_s = high
        self.settingChanged.emit()

    def _apply_preset(self, low: float, high: float) -> None:
        self.min_hold.setValue(low)
        self.max_hold.setValue(high)

    def _cooldown_changed(self, value: float) -> None:
        self.settings.cooldown_s = float(value)
        self.settingChanged.emit()

    def _threshold_changed(self, value: int) -> None:
        self.settings.match_threshold = value / 100
        self.threshold_label.setText(f"{value}%")
        self.settingChanged.emit()

    def _fps_changed(self, value: int) -> None:
        self.settings.capture_fps = int(value)
        self.fps_label.setText(str(value))
        self.settingChanged.emit()

    def set_sound_state(
        self,
        *,
        ready: bool,
        enabled: bool,
        status: str,
        recording: bool = False,
    ) -> None:
        self._sound_ready = ready
        self.sound_box.blockSignals(True)
        self.sound_box.setChecked(bool(enabled) and ready)
        self.sound_box.blockSignals(False)
        self.sound_record.setEnabled(not recording)
        if recording:
            self.sound_record.setText("Recording…")
        elif ready:
            self.sound_record.setText("Record again")
        else:
            self.sound_record.setText("Record chest sound")
        self.sound_status.setText(status)

    def _sound_toggled(self, checked: bool) -> None:
        if checked and not self._sound_ready:
            self.sound_box.blockSignals(True)
            self.sound_box.setChecked(False)
            self.sound_box.blockSignals(False)
            self.set_status("Record a chest sound first.")
            return
        self.settings.sound_enabled = bool(checked)
        self.settingChanged.emit()

    def _sound_sensitivity_changed(self, value: int) -> None:
        self.settings.sound_sensitivity = value / 100
        self.sound_sensitivity_label.setText(f"{value}%")
        self.settingChanged.emit()

    def _confirm_clear_calibration(self) -> None:
        answer = QMessageBox.question(
            self,
            "Clear calibration",
            "Forget the screen region and the saved prompt picture?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.clearCalibrationRequested.emit()

    def _request_delete(self) -> None:
        match_id = self.selected_match_id()
        if match_id is None:
            self.set_status("Select a match first.")
            return
        answer = QMessageBox.question(
            self,
            "Delete match",
            "Delete this match from the history on this PC?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.deleteRequested.emit(match_id)

    def _request_clear(self) -> None:
        answer = QMessageBox.question(
            self,
            "Clear history",
            "Erase every saved match on this PC?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.clearHistoryRequested.emit()

    def selected_match_id(self) -> int | None:
        row = self.history_table.currentRow()
        if row < 0:
            return None
        item = self.history_table.item(row, 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        if value is None:
            return None
        return int(value)

    def _write_spin(self, box: QDoubleSpinBox, value: float) -> None:
        if abs(box.value() - value) < 0.001:
            return
        box.blockSignals(True)
        box.setValue(value)
        box.blockSignals(False)

    def _mark(self, widget: QLabel, goal_met: bool) -> None:
        value = "true" if goal_met else "false"
        if widget.property("goal") == value:
            return
        widget.setProperty("goal", value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
