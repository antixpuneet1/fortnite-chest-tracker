"""Shared colors and styles for the desktop windows."""

from __future__ import annotations

MAIN_QSS = """
QMainWindow, QDialog, QWidget#root {
    background: #121418;
    color: #f3efe6;
    font-family: "Segoe UI", "Liberation Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
}
QLabel { color: #f3efe6; background: transparent; }
QLabel#eyebrow {
    color: #a39e93;
    font-size: 11px;
    font-weight: 700;
}
QLabel#muted, QLabel#cardTitle, QLabel#steps, QLabel#safety, QLabel#plusHint {
    color: #a39e93;
}
QLabel#cardTitle { font-size: 11px; font-weight: 700; }
QLabel#statValue { font-size: 22px; font-weight: 700; color: #f4f0e6; }
QLabel#liveCount { font-size: 36px; font-weight: 700; }
QLabel#liveCount[goal="true"] { color: #ffd78a; }
QLabel#goalChip {
    color: #1a1408;
    background: #e0b15c;
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#banner {
    background: #3a2c18;
    color: #f0d7a6;
    border-radius: 8px;
    padding: 8px 10px;
}
QLabel#conflictLabel { color: #e7a08f; }
QLabel#previewLabel {
    background: #0e1014;
    border: 1px solid #2e333c;
    border-radius: 10px;
    color: #a39e93;
}
QFrame#card, QFrame#navBar {
    background: #1c1f26;
    border: 1px solid #2e333c;
    border-radius: 12px;
}
QFrame#navBar { background: #171a20; }
QPushButton {
    background: #262a32;
    color: #f3efe6;
    border: 1px solid #3a404a;
    border-radius: 8px;
    padding: 8px 12px;
}
QPushButton:hover { background: #323844; }
QPushButton:disabled { color: #7d786e; background: #1a1d23; }
QPushButton#primary {
    background: #e0b15c;
    color: #1a1408;
    border: none;
    font-weight: 700;
}
QPushButton#primary:hover { background: #ebc27a; }
QPushButton#primary:disabled { background: #3a3428; color: #8a8172; }
QPushButton#nav {
    text-align: left;
    background: transparent;
    border: none;
    border-radius: 8px;
    color: #c9c3b6;
    font-weight: 650;
    padding: 10px 12px;
}
QPushButton#nav:hover { background: #242830; }
QPushButton#nav:checked { background: #2a2418; color: #f0d7a6; }
QRadioButton { color: #f3efe6; font-weight: 650; spacing: 8px; }
QCheckBox { color: #f3efe6; spacing: 8px; }
QLineEdit, QSpinBox, QDoubleSpinBox {
    background: #0e1014;
    color: #f3efe6;
    border: 1px solid #3a404a;
    border-radius: 8px;
    padding: 6px 8px;
    min-height: 22px;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #2a2e36;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #e0b15c;
    width: 16px;
    margin: -6px 0;
    border-radius: 8px;
}
QProgressBar#chestProgress {
    background: rgba(255, 255, 255, 0.08);
    border: none;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
}
QProgressBar#chestProgress::chunk {
    background: #e0b15c;
    border-radius: 4px;
}
QTableWidget {
    background: #14171c;
    color: #f3efe6;
    border: 1px solid #2e333c;
    border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: #3a3120;
    selection-color: #f0d7a6;
}
QHeaderView::section {
    background: #1c1f26;
    color: #a39e93;
    border: none;
    padding: 8px;
    font-weight: 700;
}
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #3a404a; border-radius: 5px; }
QStatusBar { color: #a39e93; background: #121418; }
"""


def overlay_stylesheet(*, opacity: float, goal_met: bool, hot: bool, status: str) -> str:
    alpha = int(max(0.6, min(1.0, opacity)) * 232)
    if hot:
        background = f"rgba(78, 52, 18, {min(245, alpha + 12)})"
        border = "2px solid #ffd78a"
    elif goal_met:
        background = f"rgba(46, 32, 14, {alpha})"
        border = "1px solid rgba(224, 177, 92, 0.95)"
    else:
        background = f"rgba(14, 16, 20, {alpha})"
        border = "1px solid rgba(224, 177, 92, 0.28)"
    count = "#ffd78a" if goal_met else "#f4f0e6"
    goal_time = "#ffd78a" if goal_met else "#f4f0e6"
    status_colors = {"WATCHING": "#8fd0a8", "PAUSED": "#e0b15c", "IDLE": "#9a958c"}
    status_color = status_colors.get(status, "#9a958c")
    return f"""
    QWidget#overlay {{ background: transparent; }}
    QFrame#panel {{
        background-color: {background};
        border: {border};
        border-radius: 16px;
    }}
    QLabel {{
        background: transparent;
        color: #f4f0e6;
        font-family: "Segoe UI", "Liberation Sans", "DejaVu Sans", sans-serif;
    }}
    QLabel#eyebrow {{
        color: #b7b1a6;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#countLabel {{
        color: {count};
        font-size: 30px;
        font-weight: 700;
    }}
    QLabel#timerLabel, QLabel#goalTimeLabel {{
        color: {goal_time};
        font-family: "Consolas", "Liberation Mono", "DejaVu Sans Mono", monospace;
        font-size: 16px;
        font-weight: 700;
    }}
    QLabel#paceLabel {{ color: #d9d3c7; font-size: 13px; font-weight: 650; }}
    QLabel#goalChip {{
        background: #ffd78a;
        color: #1a1408;
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#modeBadge {{
        background: rgba(224, 177, 92, 0.16);
        color: #f0d7a6;
        border-radius: 8px;
        padding: 3px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#statusLabel {{ color: {status_color}; font-size: 11px; font-weight: 700; }}
    QLabel#noteLabel {{ color: #d7d0c4; font-size: 11px; }}
    QPushButton#lockButton {{
        background: rgba(255, 255, 255, 0.06);
        color: #f0d7a6;
        border: 1px solid rgba(224, 177, 92, 0.35);
        border-radius: 8px;
        padding: 3px 8px;
        font-size: 11px;
        font-weight: 700;
    }}
    QPushButton#lockButton:hover {{ background: rgba(224, 177, 92, 0.2); }}
    QProgressBar#chestProgress {{
        background: rgba(255, 255, 255, 0.08);
        border: none;
        border-radius: 4px;
        min-height: 8px;
        max-height: 8px;
    }}
    QProgressBar#chestProgress::chunk {{
        background: {"#ffd78a" if goal_met else "#e0b15c"};
        border-radius: 4px;
    }}
    """
