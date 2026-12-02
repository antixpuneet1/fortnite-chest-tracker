"""Rising-edge gate so a chest prompt that stays on screen counts once."""

from __future__ import annotations

import math


class RisingEdge:
    def __init__(self, high: float, low: float) -> None:
        self.set_thresholds(high, low)
        self.armed = True

    def set_thresholds(self, high: float, low: float) -> None:
        if low >= high:
            raise ValueError("low threshold must be below the high threshold")
        self.high = float(high)
        self.low = float(low)

    def update(self, score: float) -> bool:
        if not math.isfinite(score):
            return False
        if self.armed:
            if score >= self.high:
                self.armed = False
                return True
            return False
        if score <= self.low:
            self.armed = True
        return False

    def rearm(self) -> None:
        self.armed = True
