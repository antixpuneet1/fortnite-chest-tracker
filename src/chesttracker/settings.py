"""Saved options. Invalid values are pulled back into a safe range."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from chesttracker.geom import Region

_LOG = logging.getLogger(__name__)

MODES = ("hybrid", "screen", "key")


def clamp_hold_pair(min_s: float, max_s: float) -> tuple[float, float]:
    min_s = min(max(float(min_s), 0.05), 3.0)
    max_s = min(max(float(max_s), 0.10), 5.0)
    min_s = round(min_s, 2)
    max_s = round(max_s, 2)
    if min_s >= max_s:
        max_s = min(5.0, round(min_s + 0.05, 2))
    if min_s >= max_s:
        min_s = max(0.05, round(max_s - 0.05, 2))
    return min_s, max_s


@dataclass
class Hotkeys:
    start_end: str = "f6"
    reset: str = "f7"
    plus: str = "f8"
    minus: str = "f9"
    pause: str = "f10"
    toggle_overlay: str = "f11"
    lock_overlay: str = "f12"
    calibrate: str = "f4"

    def to_dict(self) -> dict[str, str]:
        return {
            "start_end": self.start_end,
            "reset": self.reset,
            "plus": self.plus,
            "minus": self.minus,
            "pause": self.pause,
            "toggle_overlay": self.toggle_overlay,
            "lock_overlay": self.lock_overlay,
            "calibrate": self.calibrate,
        }

    def action_for(self, name: str) -> str | None:
        mapping = {
            self.start_end: "start_end",
            self.reset: "reset",
            self.plus: "plus",
            self.minus: "minus",
            self.pause: "pause",
            self.toggle_overlay: "toggle_overlay",
            self.lock_overlay: "lock_overlay",
            self.calibrate: "calibrate",
        }
        return mapping.get(name)


@dataclass
class Settings:
    goal: int = 30
    mode: str = "hybrid"
    interact_key: str = "e"
    min_hold_s: float = 0.45
    max_hold_s: float = 0.65
    cooldown_s: float = 1.0
    match_threshold: float = 0.80
    capture_fps: int = 5
    chime_enabled: bool = True
    sound_enabled: bool = False
    sound_sensitivity: float = 0.50
    overlay_opacity: float = 0.92
    overlay_x: int | None = None
    overlay_y: int | None = None
    overlay_locked: bool = True
    region: Region | None = None
    seen_tray_tip: bool = False
    hotkeys: Hotkeys = field(default_factory=Hotkeys)

    @property
    def edge_low(self) -> float:
        return max(0.35, round(self.match_threshold - 0.18, 2))

    def normalize(self) -> None:
        self.goal = _clamp_int(self.goal, 30, 99, 30)
        self.mode = self.mode if self.mode in MODES else "hybrid"
        self.interact_key = (self.interact_key or "e").strip().lower() or "e"
        self.min_hold_s, self.max_hold_s = clamp_hold_pair(self.min_hold_s, self.max_hold_s)
        self.cooldown_s = round(min(max(float(self.cooldown_s), 0.30), 5.0), 2)
        self.match_threshold = round(min(max(float(self.match_threshold), 0.50), 0.97), 2)
        self.capture_fps = _clamp_int(self.capture_fps, 2, 12, 5)
        self.overlay_opacity = round(min(max(float(self.overlay_opacity), 0.60), 1.0), 2)
        self.chime_enabled = bool(self.chime_enabled)
        self.sound_enabled = bool(self.sound_enabled)
        self.sound_sensitivity = round(min(max(float(self.sound_sensitivity), 0.0), 1.0), 2)
        self.overlay_locked = bool(self.overlay_locked)
        self.seen_tray_tip = bool(self.seen_tray_tip)
        self.hotkeys = _clean_hotkeys(self.hotkeys)

    def to_dict(self) -> dict[str, object]:
        self.normalize()
        return {
            "version": 1,
            "goal": self.goal,
            "mode": self.mode,
            "interact_key": self.interact_key,
            "min_hold_s": self.min_hold_s,
            "max_hold_s": self.max_hold_s,
            "cooldown_s": self.cooldown_s,
            "match_threshold": self.match_threshold,
            "capture_fps": self.capture_fps,
            "chime_enabled": self.chime_enabled,
            "sound_enabled": self.sound_enabled,
            "sound_sensitivity": self.sound_sensitivity,
            "overlay_opacity": self.overlay_opacity,
            "overlay_x": self.overlay_x,
            "overlay_y": self.overlay_y,
            "overlay_locked": self.overlay_locked,
            "region": None if self.region is None else self.region.to_dict(),
            "seen_tray_tip": self.seen_tray_tip,
            "hotkeys": self.hotkeys.to_dict(),
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), indent=2) + "\n"
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(path)

    @classmethod
    def load(cls, path: Path) -> Settings:
        if not path.exists():
            settings = cls()
            settings.normalize()
            return settings
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            _LOG.warning("settings file was unreadable, using defaults")
            backup = path.with_suffix(".bad.json")
            try:
                path.replace(backup)
            except OSError:
                _LOG.exception("could not preserve unreadable settings")
            settings = cls()
            settings.normalize()
            return settings
        if not isinstance(raw, dict):
            settings = cls()
            settings.normalize()
            return settings
        settings = cls(
            goal=_as_int(raw.get("goal"), 30),
            mode=str(raw.get("mode", "hybrid")),
            interact_key=str(raw.get("interact_key", "e")),
            min_hold_s=_as_float(raw.get("min_hold_s"), 0.45),
            max_hold_s=_as_float(raw.get("max_hold_s"), 0.65),
            cooldown_s=_as_float(raw.get("cooldown_s"), 1.0),
            match_threshold=_as_float(raw.get("match_threshold"), 0.80),
            capture_fps=_as_int(raw.get("capture_fps"), 5),
            chime_enabled=bool(raw.get("chime_enabled", True)),
            sound_enabled=bool(raw.get("sound_enabled", False)),
            sound_sensitivity=_as_float(raw.get("sound_sensitivity"), 0.50),
            overlay_opacity=_as_float(raw.get("overlay_opacity"), 0.92),
            overlay_x=_as_optional_int(raw.get("overlay_x")),
            overlay_y=_as_optional_int(raw.get("overlay_y")),
            overlay_locked=bool(raw.get("overlay_locked", True)),
            region=Region.from_dict(raw.get("region")),
            seen_tray_tip=bool(raw.get("seen_tray_tip", False)),
            hotkeys=_hotkeys_from(raw.get("hotkeys")),
        )
        settings.normalize()
        return settings


def key_conflicts(settings: Settings) -> list[str]:
    from chesttracker.keys import pretty_key

    fields = {
        "Interact": settings.interact_key,
        "Start / End": settings.hotkeys.start_end,
        "Reset": settings.hotkeys.reset,
        "+1": settings.hotkeys.plus,
        "-1": settings.hotkeys.minus,
        "Pause": settings.hotkeys.pause,
        "Show / Hide": settings.hotkeys.toggle_overlay,
        "Lock": settings.hotkeys.lock_overlay,
        "Calibrate": settings.hotkeys.calibrate,
    }
    groups: dict[str, list[str]] = {}
    for label, key in fields.items():
        groups.setdefault(key, []).append(label)
    messages = []
    for key, labels in groups.items():
        if len(labels) > 1:
            messages.append(f"{pretty_key(key)} is used by {' and '.join(labels)}.")
    return messages


def _hotkeys_from(raw: object) -> Hotkeys:
    hotkeys = Hotkeys()
    if not isinstance(raw, dict):
        return hotkeys
    for name in (
        "start_end",
        "reset",
        "plus",
        "minus",
        "pause",
        "toggle_overlay",
        "lock_overlay",
        "calibrate",
    ):
        value = raw.get(name)
        if isinstance(value, str) and value.strip():
            setattr(hotkeys, name, value.strip().lower())
    return hotkeys


def _clean_hotkeys(hotkeys: Hotkeys) -> Hotkeys:
    cleaned = Hotkeys()
    for name in (
        "start_end",
        "reset",
        "plus",
        "minus",
        "pause",
        "toggle_overlay",
        "lock_overlay",
        "calibrate",
    ):
        value = str(getattr(hotkeys, name) or "").strip().lower()
        setattr(cleaned, name, value or str(getattr(Hotkeys(), name)))
    return cleaned


def _clamp_int(value: object, low: int, high: int, default: int) -> int:
    number = _as_int(value, default)
    return min(max(number, low), high)


def _as_int(value: object, default: int) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _as_float(value: object, default: float) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _as_optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
