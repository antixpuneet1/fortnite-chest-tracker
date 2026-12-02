"""Minimum gap between counted chests."""

from __future__ import annotations


class Debouncer:
    def __init__(self, cooldown_s: float) -> None:
        self.cooldown_s = float(cooldown_s)
        self.last: float | None = None

    def allow(self, now: float) -> bool:
        if self.last is not None and (now - self.last) < self.cooldown_s:
            return False
        self.last = now
        return True

    def stamp(self, now: float) -> None:
        self.last = now

    def reset(self) -> None:
        self.last = None
