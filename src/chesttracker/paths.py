"""Locations for settings, history, and the calibration snapshot.

Frozen Windows builds keep data beside the .exe. A source checkout keeps it
in the project folder so a player can find the files.
"""

from __future__ import annotations

import sys
from pathlib import Path


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists():
            return parent
    return Path.cwd()


def data_dir(root: Path | None = None) -> Path:
    path = (root or project_root()) / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_path(root: Path | None = None) -> Path:
    return data_dir(root) / "settings.json"


def database_path(root: Path | None = None) -> Path:
    return data_dir(root) / "matches.sqlite3"


def template_path(root: Path | None = None) -> Path:
    return data_dir(root) / "template.png"


def ignore_template_path(root: Path | None = None) -> Path:
    return data_dir(root) / "ignore_template.png"


def log_path(root: Path | None = None) -> Path:
    return data_dir(root) / "log.txt"


def chime_path(root: Path | None = None) -> Path:
    return data_dir(root) / "chime.wav"


def sound_template_path(root: Path | None = None) -> Path:
    """Calibrated chest-sound fingerprint, next to the other user settings."""
    return data_dir(root) / "chest_sound.npz"
