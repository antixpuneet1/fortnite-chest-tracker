"""Window icon drawn at runtime so the app ships without a binary asset."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap


def make_icon() -> QIcon:
    pixmap = QPixmap(128, 128)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#121418"))
    painter.drawRoundedRect(4, 4, 120, 120, 28, 28)
    painter.setBrush(QColor("#e0b15c"))
    painter.drawRoundedRect(30, 54, 68, 44, 8, 8)
    painter.setBrush(QColor("#f3d7a0"))
    painter.drawRoundedRect(30, 44, 68, 18, 6, 6)
    painter.setBrush(QColor("#1a1408"))
    painter.drawEllipse(56, 68, 16, 16)
    painter.end()
    return QIcon(pixmap)
