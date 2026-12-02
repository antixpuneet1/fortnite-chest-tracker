"""Interact-key hold timing.

A chest counts when the player releases the interact key after holding it
inside the configured window. Taps and long revives fall outside that window.
"""

from __future__ import annotations


def classify_hold(duration_s: float, min_s: float, max_s: float) -> str:
    if duration_s < min_s:
        return "too short"
    if duration_s > max_s:
        return "too long"
    return "counted"


class HoldTracker:
    def __init__(self, min_s: float, max_s: float) -> None:
        if min_s <= 0 or max_s <= 0 or min_s >= max_s:
            raise ValueError("hold window must be a positive min below max")
        self.min_s = float(min_s)
        self.max_s = float(max_s)
        self.held = False
        self.t0: float | None = None

    def on_down(self, now: float) -> None:
        if self.held:
            return
        self.held = True
        self.t0 = now

    def on_up(self, now: float) -> float | None:
        """Return the hold length when a press was open, otherwise None."""
        if not self.held or self.t0 is None:
            self.held = False
            self.t0 = None
            return None
        duration = max(0.0, now - self.t0)
        self.held = False
        self.t0 = None
        return duration

    def cancel(self) -> None:
        self.held = False
        self.t0 = None
