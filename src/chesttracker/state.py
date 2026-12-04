"""Plain snapshots the overlay and history window render."""

from __future__ import annotations

from dataclasses import dataclass

MODE_LABELS = {
    "hybrid": "Screen + Key",
    "screen": "Screen Only",
    "key": "Key Backup",
}

_HOLD_HINTS = {
    "counted": "counted",
    "too short": "too short — lower the minimum or hold a little longer",
    "too long": "too long — raise the maximum",
    "cooldown": "ignored, still in the cooldown",
    "paused": "detection is paused",
    "screen only": "screen-only mode ignores the key",
    "no match": "timing looks fine — start a match to count it",
    "ammo box": "ammo box — not counted",
    "not a chest": "screen did not see a chest — not counted",
    "already counted": "already counted from the chest sound",
}


def mode_label(mode: str) -> str:
    return MODE_LABELS.get(mode, MODE_LABELS["hybrid"])


def status_label(active: bool, paused: bool) -> str:
    if not active:
        return "IDLE"
    if paused:
        return "PAUSED"
    return "WATCHING"


def detection_note(
    *,
    mode: str,
    calibrated: bool,
    toast: str,
    locked: bool = False,
    lock_key: str = "f12",
) -> str:
    if toast:
        return toast
    if locked:
        from chesttracker.keys import pretty_key

        return f"Locked · {pretty_key(lock_key)} unlocks"
    if mode == "hybrid" and not calibrated:
        return "Key backup on — calibrate for screen detection"
    if mode == "screen" and not calibrated:
        return "Calibrate the screen region to start counting"
    return ""


@dataclass(frozen=True)
class HoldEvent:
    duration_s: float
    counted: bool
    reason: str


def format_last_hold(event: HoldEvent | None) -> str:
    if event is None:
        return "Last hold: —   Open one chest, then read this number."
    hint = _HOLD_HINTS.get(event.reason, event.reason)
    return f"Last hold: {event.duration_s:.2f}s — {hint}"


@dataclass(frozen=True)
class SessionSnap:
    active: bool
    paused: bool
    chests: int
    goal: int
    elapsed_s: float
    pace_per_min: float
    time_to_goal_s: float | None
    goal_met: bool
    celebration_id: int
    last_hold: HoldEvent | None


@dataclass(frozen=True)
class OverlayState:
    chests: int
    goal: int
    elapsed_s: float
    pace_per_min: float
    time_to_goal_s: float | None
    goal_met: bool
    celebration_id: int
    mode: str
    mode_label: str
    status: str
    calibrated: bool
    locked: bool
    lock_key: str
    opacity: float
    note: str


def compose_overlay_state(
    snap: SessionSnap,
    *,
    mode: str,
    calibrated: bool,
    locked: bool,
    lock_key: str,
    opacity: float,
    toast: str,
) -> OverlayState:
    return OverlayState(
        chests=snap.chests,
        goal=snap.goal,
        elapsed_s=snap.elapsed_s,
        pace_per_min=snap.pace_per_min,
        time_to_goal_s=snap.time_to_goal_s,
        goal_met=snap.goal_met,
        celebration_id=snap.celebration_id,
        mode=mode,
        mode_label=mode_label(mode),
        status=status_label(snap.active, snap.paused),
        calibrated=calibrated,
        locked=locked,
        lock_key=lock_key,
        opacity=opacity,
        note=detection_note(
            mode=mode,
            calibrated=calibrated,
            toast=toast,
            locked=locked,
            lock_key=lock_key,
        ),
    )
