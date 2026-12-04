"""Combines the match clock with screen edges, interact-key holds, and chest audio.

Screen and key signals share one cooldown, so the same chest is counted once.
A chest sound shares a slightly longer window with those cues and with +1:
if they all notice the same chest within a couple of seconds, it counts once.
Manual +1 still ignores the screen/key cooldown.
"""

from __future__ import annotations

from datetime import datetime

from chesttracker.clock import isoformat
from chesttracker.engine.debounce import Debouncer
from chesttracker.engine.edge import RisingEdge
from chesttracker.engine.holds import HoldTracker, classify_hold
from chesttracker.engine.session import MatchSession
from chesttracker.engine.sound import SOUND_DEDUPE_S
from chesttracker.engine.vision import DEFAULT_IGNORE_MARGIN, classify_cue
from chesttracker.settings import Settings
from chesttracker.state import HoldEvent, SessionSnap
from chesttracker.storage.history import MatchRecord


class CountResult:
    def __init__(self, count: int, just_reached_goal: bool, source: str) -> None:
        self.count = count
        self.just_reached_goal = just_reached_goal
        self.source = source


def accepts_screen(mode: str) -> bool:
    return mode in {"hybrid", "screen"}


def accepts_key(mode: str) -> bool:
    return mode in {"hybrid", "key"}


class Tracker:
    def __init__(self, settings: Settings) -> None:
        self.mode = settings.mode
        self.session = MatchSession(goal=settings.goal)
        self.debouncer = Debouncer(settings.cooldown_s)
        self.hold = HoldTracker(settings.min_hold_s, settings.max_hold_s)
        self.edge = RisingEdge(settings.match_threshold, settings.edge_low)
        self.celebration_id = 0
        self.hold_serial = 0
        self.last_hold: HoldEvent | None = None
        self.threshold = settings.match_threshold
        self.ignore_margin = DEFAULT_IGNORE_MARGIN
        # True in Screen + Key once a chest sample exists. Key holds then
        # count only while the screen currently shows a chest, so ammo boxes
        # and other holds do not sneak in. Broken chests still count from
        # the screen cue alone.
        self.screen_verification = False
        self.screen_cue = "none"
        self.sound_dedupe_s = SOUND_DEDUPE_S
        self.last_sound_at: float | None = None
        self.last_nonsound_at: float | None = None

    def apply_settings(self, settings: Settings) -> None:
        self.mode = settings.mode if settings.mode in {"hybrid", "screen", "key"} else "hybrid"
        self.session.set_goal(settings.goal)
        self.hold.min_s = settings.min_hold_s
        self.hold.max_s = settings.max_hold_s
        self.debouncer.cooldown_s = settings.cooldown_s
        self.threshold = settings.match_threshold
        self.edge.set_thresholds(settings.match_threshold, settings.edge_low)

    def start(self, now: float, wall: datetime) -> bool:
        if not self.session.start(now, wall):
            return False
        self._arm_fresh()
        return True

    def end(self, now: float, wall_end: datetime) -> MatchRecord | None:
        session = self.session
        if not session.active or session.mono_start is None or session.wall_start is None:
            return None
        duration = session.mark_ended(now)
        count = session.count
        average = round(duration / count, 3) if count else None
        record = MatchRecord(
            id=None,
            started_at=isoformat(session.wall_start),
            ended_at=isoformat(wall_end),
            chests=count,
            goal=session.goal,
            goal_met=count >= session.goal,
            duration_s=duration,
            time_to_goal_s=session.goal_time,
            avg_seconds_per_chest=average,
            chest_timestamps=tuple(session.timestamps),
        )
        self._arm_fresh()
        return record

    def reset(self, now: float, wall: datetime) -> None:
        self._arm_fresh()
        self.session.reset_progress(now, wall)

    def pause(self, paused: bool) -> None:
        if self.session.active:
            self.session.detection_paused = paused
            if paused:
                self.hold.cancel()

    def toggle_pause(self) -> bool:
        self.pause(not self.session.detection_paused)
        return self.session.detection_paused

    def on_screen_score(self, score: float, now: float) -> CountResult | None:
        return self.on_screen_reading(score, -1.0, now)

    def on_screen_reading(
        self, chest_score: float, ignore_score: float, now: float
    ) -> CountResult | None:
        """Count a chest cue even when the interact key was never held.

        An ammo-box / ignore match rejects the frame instead.
        """
        decision = classify_cue(chest_score, ignore_score, self.threshold, self.ignore_margin)
        self.screen_cue = decision
        edge_score = chest_score if decision == "chest" else 0.0
        if edge_score < 0:
            return None
        fired = self.edge.update(edge_score)
        if not fired or decision != "chest" or not accepts_screen(self.mode):
            return None
        return self._count("screen", now)

    def hold_down(self, now: float) -> None:
        self.hold.on_down(now)

    def hold_up(self, now: float) -> CountResult | None:
        duration = self.hold.on_up(now)
        if duration is None:
            return None
        self.hold_serial += 1
        kind = classify_hold(duration, self.hold.min_s, self.hold.max_s)
        if kind != "counted":
            self.last_hold = HoldEvent(duration, False, kind)
            return None
        if not self.session.active:
            self.last_hold = HoldEvent(duration, False, "no match")
            return None
        if self.session.detection_paused:
            self.last_hold = HoldEvent(duration, False, "paused")
            return None
        if not accepts_key(self.mode):
            self.last_hold = HoldEvent(duration, False, "screen only")
            return None
        if self.screen_verification and self.screen_cue == "ignore":
            self.last_hold = HoldEvent(duration, False, "ammo box")
            return None
        if self.screen_verification and self.screen_cue != "chest":
            self.last_hold = HoldEvent(duration, False, "not a chest")
            return None
        if self._recent(self.last_sound_at, now):
            self.last_hold = HoldEvent(duration, False, "already counted")
            return None
        result = self._count("key", now)
        if result is None:
            self.last_hold = HoldEvent(duration, False, "cooldown")
            return None
        self.last_hold = HoldEvent(duration, True, "counted")
        return result

    def manual_add(self, now: float) -> CountResult | None:
        if not self.session.active:
            return None
        if self._recent(self.last_sound_at, now):
            return CountResult(self.session.count, False, "deduped")
        just = self.session.add_chest(now)
        if just:
            self.celebration_id += 1
        self.last_nonsound_at = now
        return CountResult(self.session.count, just, "manual")

    def on_chest_sound(self, now: float) -> CountResult | None:
        """Count a calibrated chest sound unless this chest was just counted."""
        return self._count("sound", now)

    def add_one(self, now: float, wall: datetime) -> CountResult:
        """Add one chest immediately. Starts the match timer when it is idle.

        This path ignores the detection cooldown, and it does not start a
        cooldown, so a screen cue can still count beside the tap.
        """
        if not self.session.active:
            self.start(now, wall)
        result = self.manual_add(now)
        if result is None:
            raise RuntimeError("could not add a chest")
        return result

    def manual_sub(self) -> int | None:
        if not self.session.remove_chest():
            return None
        return self.session.count

    def snapshot(self, now: float) -> SessionSnap:
        session = self.session
        return SessionSnap(
            active=session.active,
            paused=session.detection_paused,
            chests=session.count,
            goal=session.goal,
            elapsed_s=session.elapsed(now),
            pace_per_min=session.pace(now),
            time_to_goal_s=session.goal_time,
            goal_met=session.goal_met,
            celebration_id=self.celebration_id,
            last_hold=self.last_hold,
        )

    def _arm_fresh(self) -> None:
        self.hold.cancel()
        self.debouncer.reset()
        self.edge.rearm()
        self.last_sound_at = None
        self.last_nonsound_at = None

    def _recent(self, stamp: float | None, now: float) -> bool:
        return stamp is not None and (now - stamp) < self.sound_dedupe_s

    def _count(self, source: str, now: float) -> CountResult | None:
        if not self.session.active or self.session.detection_paused:
            return None
        if source == "sound" and self._recent(self.last_nonsound_at, now):
            return None
        if source != "sound" and self._recent(self.last_sound_at, now):
            return None
        if not self.debouncer.allow(now):
            return None
        just = self.session.add_chest(now)
        if just:
            self.celebration_id += 1
        if source == "sound":
            self.last_sound_at = now
        else:
            self.last_nonsound_at = now
        return CountResult(self.session.count, just, source)
