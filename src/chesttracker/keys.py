"""Passive key names and press latching.

The listener observes keys the player actually presses. It never types,
clicks, or injects input into Fortnite.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

_LOG = logging.getLogger(__name__)

_SPECIAL = {
    "space": "Space",
    "tab": "Tab",
    "esc": "Esc",
    "escape": "Esc",
    "enter": "Enter",
    "return": "Enter",
    "shift": "Shift",
    "shift_l": "Shift",
    "shift_r": "Shift",
    "ctrl": "Ctrl",
    "ctrl_l": "Ctrl",
    "ctrl_r": "Ctrl",
    "alt": "Alt",
    "alt_l": "Alt",
    "alt_r": "Alt",
    "caps_lock": "Caps Lock",
    "backspace": "Backspace",
    "delete": "Delete",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
}


class PressLatch:
    """Collapse keyboard auto-repeat into one physical press."""

    def __init__(self) -> None:
        self.down: set[str] = set()

    def press(self, name: str) -> bool:
        if name in self.down:
            return False
        self.down.add(name)
        return True

    def release(self, name: str) -> None:
        self.down.discard(name)


def normalize_key(key: object) -> str | None:
    name = getattr(key, "name", None)
    if isinstance(name, str) and name.strip():
        return name.strip().lower()
    char = getattr(key, "char", None)
    if isinstance(char, str) and char:
        if char == " ":
            return "space"
        if char.isprintable():
            return char.lower()
    return None


def pretty_key(name: str) -> str:
    cleaned = name.strip().lower()
    if cleaned.startswith("f") and cleaned[1:].isdigit():
        return cleaned.upper()
    if cleaned in _SPECIAL:
        return _SPECIAL[cleaned]
    if len(cleaned) == 1:
        return cleaned.upper()
    return cleaned.replace("_", " ").title()


class KeyObserver:
    """Global key observer backed by pynput. Read-only: Listener, never Controller."""

    def __init__(
        self,
        on_press: Callable[[str, float], None],
        on_release: Callable[[str, float], None],
    ) -> None:
        self._on_press = on_press
        self._on_release = on_release
        self._latch = PressLatch()
        self._listener = None
        self._closed = False
        self.error: str | None = None

    def start(self) -> bool:
        self._closed = False
        try:
            from pynput import keyboard
        except Exception as exc:
            self.error = str(exc)
            _LOG.exception("keyboard listener import failed")
            return False

        def handle_press(key: object) -> None:
            name = normalize_key(key)
            if name is None or self._closed or not self._latch.press(name):
                return
            self._emit(self._on_press, name, time.monotonic())

        def handle_release(key: object) -> None:
            name = normalize_key(key)
            if name is None or self._closed:
                return
            self._latch.release(name)
            self._emit(self._on_release, name, time.monotonic())

        try:
            listener = keyboard.Listener(on_press=handle_press, on_release=handle_release)
            listener.start()
        except Exception as exc:
            self.error = str(exc)
            _LOG.exception("keyboard listener failed to start")
            return False
        self._listener = listener
        return True

    def stop(self) -> None:
        self._closed = True
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                _LOG.exception("keyboard listener stop failed")

    def _emit(self, callback: Callable[[str, float], None], name: str, when: float) -> None:
        if self._closed:
            return
        try:
            callback(name, when)
        except RuntimeError:
            # The Qt signal owner was already destroyed (shutdown or exit).
            self._closed = True
            _LOG.debug("ignored key event after the signal source was deleted")
