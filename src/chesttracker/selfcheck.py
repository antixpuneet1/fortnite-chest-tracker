"""Install check that does not open a window or touch Fortnite."""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from chesttracker.engine.tracker import Tracker
from chesttracker.engine.vision import decode_image, encode_png, is_match, score_template
from chesttracker.settings import Settings
from chesttracker.storage.history import HistoryStore


def run_self_check() -> int:
    try:
        _exercise()
    except Exception as exc:
        print(f"Self-check failed: {exc}")
        return 1
    print("Self-check passed.")
    return 0


def _exercise() -> None:
    template = _badge()
    frame = np.zeros((160, 240, 3), dtype=np.uint8)
    frame[40:64, 60:108] = template
    blank = np.full((160, 240, 3), 12, dtype=np.uint8)
    if not is_match(frame, template, 0.9):
        raise RuntimeError("template was not found in the test frame")
    if score_template(blank, template) >= 0.8:
        raise RuntimeError("blank frame matched the template")
    png = encode_png(template)
    if decode_image(png).shape[0] != template.shape[0]:
        raise RuntimeError("image round-trip changed the template")

    tracker = Tracker(Settings())
    start = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    tracker.start(0.0, start)
    for index in range(30):
        moment = 2.0 + index * 2.0
        tracker.hold_down(moment)
        result = tracker.hold_up(moment + 0.5)
        if result is None:
            raise RuntimeError(f"chest {index + 1} was not counted")
    if tracker.session.goal_time is None:
        raise RuntimeError("time to 30 was not locked")
    locked = tracker.session.goal_time
    tracker.hold_down(80.0)
    extra = tracker.hold_up(80.5)
    if extra is None or extra.just_reached_goal or tracker.session.goal_time != locked:
        raise RuntimeError("time to 30 moved after the goal")
    record = tracker.end(90.0, start + timedelta(seconds=90))
    if record is None or not record.goal_met or record.chests != 31:
        raise RuntimeError("finished match was not stored correctly")

    with tempfile.TemporaryDirectory() as folder:
        store = HistoryStore(Path(folder) / "matches.sqlite3")
        store.add(record)
        summary = store.summary(30)
        if summary.games != 1 or summary.best_time_s is None:
            raise RuntimeError("history summary was empty")
        exported = Path(folder) / "history.csv"
        if store.export_csv(exported) != 1:
            raise RuntimeError("csv export did not write the match")
        if not exported.read_bytes().startswith(b"\xef\xbb\xbf"):
            raise RuntimeError("csv is missing the Excel marker")
        store.close()


def _badge() -> np.ndarray:
    image = np.zeros((24, 48, 3), dtype=np.uint8)
    image[:, :] = (18, 18, 22)
    image[4:20, 4:44] = (40, 170, 230)
    image[8:16, 10:18] = (250, 250, 250)
    image[7:12, 24:40] = (20, 20, 20)
    return image
