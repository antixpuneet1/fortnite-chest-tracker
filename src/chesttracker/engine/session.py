"""One Fortnite match: timer, chest timestamps, and the locked time-to-goal."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class MatchSession:
    goal: int = 30
    active: bool = False
    detection_paused: bool = False
    mono_start: float | None = None
    mono_end: float | None = None
    wall_start: datetime | None = None
    timestamps: list[float] = field(default_factory=list)
    goal_time: float | None = None

    def __post_init__(self) -> None:
        if self.goal < 1:
            raise ValueError("goal must be at least 1")

    @property
    def count(self) -> int:
        return len(self.timestamps)

    @property
    def goal_met(self) -> bool:
        return self.goal_time is not None and self.count >= self.goal

    def elapsed(self, now: float) -> float:
        if self.mono_start is None:
            return 0.0
        if self.active or self.mono_end is None:
            end = now
        else:
            end = self.mono_end
        return max(0.0, end - self.mono_start)

    def pace(self, now: float) -> float:
        elapsed = self.elapsed(now)
        if elapsed <= 0 or self.count == 0:
            return 0.0
        return self.count / (elapsed / 60.0)

    def start(self, now: float, wall: datetime) -> bool:
        if self.active:
            return False
        self.active = True
        self.detection_paused = False
        self.mono_start = now
        self.mono_end = None
        self.wall_start = wall
        self.timestamps = []
        self.goal_time = None
        return True

    def add_chest(self, now: float) -> bool:
        """Record a chest. The total keeps growing after the goal.

        Return True only for the chest that first reaches the milestone.
        Later chests stay in the list, and the locked goal time does not move.
        """
        if not self.active or self.mono_start is None:
            raise RuntimeError("no active match")
        offset = round(max(0.0, now - self.mono_start), 3)
        self.timestamps.append(offset)
        if self.goal_time is None and self.count >= self.goal:
            self.goal_time = offset
            return True
        return False

    def remove_chest(self) -> bool:
        if not self.active or not self.timestamps:
            return False
        self.timestamps.pop()
        if self.count < self.goal:
            self.goal_time = None
        return True

    def set_goal(self, goal: int) -> None:
        if goal < 1:
            raise ValueError("goal must be at least 1")
        self.goal = goal
        if self.count >= goal:
            self.goal_time = self.timestamps[goal - 1]
        else:
            self.goal_time = None

    def reset_progress(self, now: float, wall: datetime) -> None:
        if not self.active:
            self.clear()
            return
        self.detection_paused = False
        self.mono_start = now
        self.mono_end = None
        self.wall_start = wall
        self.timestamps = []
        self.goal_time = None

    def clear(self) -> None:
        self.active = False
        self.detection_paused = False
        self.mono_start = None
        self.mono_end = None
        self.wall_start = None
        self.timestamps = []
        self.goal_time = None

    def mark_ended(self, now: float) -> float:
        if self.mono_start is None:
            duration = 0.0
        else:
            duration = round(max(0.0, now - self.mono_start), 3)
        self.mono_end = now
        self.active = False
        self.detection_paused = False
        return duration
