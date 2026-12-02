import csv
import json
from datetime import datetime, timezone

import pytest

from chesttracker.clock import isoformat
from chesttracker.storage.history import HistoryStore, MatchRecord


def _record(
    chests: int,
    goal: int = 30,
    time_to_goal: float | None = None,
    started: str = "2026-12-02T12:00:00+00:00",
) -> MatchRecord:
    met = chests >= goal and time_to_goal is not None
    return MatchRecord(
        id=None,
        started_at=started,
        ended_at="2026-12-02T12:10:00+00:00",
        chests=chests,
        goal=goal,
        goal_met=met,
        duration_s=600.0,
        time_to_goal_s=time_to_goal,
        avg_seconds_per_chest=600.0 / chests if chests else None,
        chest_timestamps=tuple(float(index) for index in range(1, chests + 1)),
    )


def test_summary_best_time_csv_and_delete(tmp_path):
    store = HistoryStore(tmp_path / "matches.sqlite3")
    store.add(_record(30, time_to_goal=200.0, started="2026-12-02T12:00:00+00:00"))
    store.add(_record(10, time_to_goal=None, started="2026-12-02T13:00:00+00:00"))
    store.add(_record(40, goal=40, time_to_goal=90.0, started="2026-12-02T14:00:00+00:00"))
    store.add(_record(36, time_to_goal=150.0, started="2026-12-02T15:00:00+00:00"))

    summary = store.summary(30)
    assert summary.games == 4
    assert summary.average_chests == pytest.approx((30 + 10 + 40 + 36) / 4)
    assert summary.best_time_s == 150.0
    assert summary.goals_met == 3

    recent = store.recent()
    assert [row.chests for row in recent] == [36, 40, 10, 30]
    assert recent[0].chest_timestamps[-1] == 36.0

    dest = tmp_path / "history.csv"
    assert store.export_csv(dest) == 4
    raw = dest.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    with dest.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0][0] == "started_at"
    assert rows[1][0] == "2026-12-02T12:00:00+00:00"
    assert json.loads(rows[1][-1])[0] == 1.0

    store.delete(recent[0].id or 0)
    assert store.summary(30).games == 3
    store.clear()
    assert store.summary(30).games == 0
    assert store.summary(30).best_time_s is None
    assert store.summary(30).average_chests is None
    empty = tmp_path / "empty.csv"
    assert store.export_csv(empty) == 0
    assert "started_at" in empty.read_text(encoding="utf-8-sig")
    store.close()


def test_unmet_match_exports_blank_time_to_goal(tmp_path):
    store = HistoryStore(tmp_path / "matches.sqlite3")
    store.add(_record(4, time_to_goal=None))
    dest = tmp_path / "one.csv"
    store.export_csv(dest)
    with dest.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[1][4] == "No"
    assert rows[1][6] == ""
    store.close()


def test_isoformat_helper_is_used_by_records():
    moment = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    assert isoformat(moment).startswith("2026-12-02T12:00:00")
