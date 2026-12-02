"""Window stacking helpers.

Click-through and topmost apply to this app's own window only.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget


def set_click_through(widget: QWidget, enabled: bool) -> None:
    position = widget.pos()
    widget.setWindowFlag(Qt.WindowType.WindowTransparentForInput, enabled)
    widget.show()
    widget.move(position)
    if sys.platform == "win32":
        _win32_click_through(int(widget.winId()), enabled)


def bump_topmost(widget: QWidget) -> None:
    if sys.platform != "win32" or not widget.isVisible():
        return
    import ctypes

    hwnd = int(widget.winId())
    flags = 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
    windll = ctypes.windll  # type: ignore[attr-defined]
    windll.user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)


def _win32_click_through(hwnd: int, enabled: bool) -> None:
    import ctypes

    windll = ctypes.windll  # type: ignore[attr-defined]
    user32 = windll.user32
    style = user32.GetWindowLongW(hwnd, -20)
    layered = 0x00080000
    transparent = 0x00000020
    if enabled:
        style |= layered | transparent
    else:
        style &= ~transparent
    user32.SetWindowLongW(hwnd, -20, style)
