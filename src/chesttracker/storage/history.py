"""Local match history in SQLite, with a spreadsheet export."""

from __future__ import annotations

import csv
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MatchRecord:
    id: int | None
    started_at: str
    ended_at: str
    chests: int
    goal: int
    goal_met: bool
    duration_s: float
    time_to_goal_s: float | None
    avg_seconds_per_chest: float | None
    chest_timestamps: tuple[float, ...]


@dataclass(frozen=True)
class HistorySummary:
    games: int
    average_chests: float | None
    best_time_s: float | None
    goals_met: int


CSV_COLUMNS = (
    "started_at",
    "ended_at",
    "chests",
    "goal",
    "goal_met",
    "duration_seconds",
    "time_to_goal_seconds",
    "avg_seconds_per_chest",
    "chest_timestamps",
)


class HistoryStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                ended_at TEXT NOT NULL,
                chests INTEGER NOT NULL,
                goal INTEGER NOT NULL,
                goal_met INTEGER NOT NULL,
                duration_s REAL NOT NULL,
                time_to_goal_s REAL,
                avg_seconds_per_chest REAL,
                chest_timestamps TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def add(self, record: MatchRecord) -> int:
        cursor = self._conn.execute(
            """
            INSERT INTO matches (
                started_at, ended_at, chests, goal, goal_met, duration_s,
                time_to_goal_s, avg_seconds_per_chest, chest_timestamps
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.started_at,
                record.ended_at,
                record.chests,
                record.goal,
                1 if record.goal_met else 0,
                record.duration_s,
                record.time_to_goal_s,
                record.avg_seconds_per_chest,
                json.dumps(list(record.chest_timestamps)),
            ),
        )
        self._conn.commit()
        row_id = cursor.lastrowid
        if row_id is None:
            raise RuntimeError("match insert did not return an id")
        return int(row_id)

    def recent(self, limit: int = 200) -> list[MatchRecord]:
        rows = self._conn.execute(
            "SELECT * FROM matches ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [_record_from_row(row) for row in rows]

    def all_matches(self, *, newest_first: bool = False) -> list[MatchRecord]:
        sql = (
            "SELECT * FROM matches ORDER BY id DESC"
            if newest_first
            else "SELECT * FROM matches ORDER BY id ASC"
        )
        rows = self._conn.execute(sql).fetchall()
        return [_record_from_row(row) for row in rows]

    def summary(self, goal: int) -> HistorySummary:
        totals = self._conn.execute(
            """
            SELECT COUNT(*) AS games,
                   AVG(chests) AS avg_chests,
                   SUM(CASE WHEN goal_met = 1 THEN 1 ELSE 0 END) AS goals_met
            FROM matches
            """
        ).fetchone()
        best = self._conn.execute(
            """
            SELECT MIN(time_to_goal_s) AS best
            FROM matches
            WHERE goal_met = 1 AND goal = ? AND time_to_goal_s IS NOT NULL
            """,
            (int(goal),),
        ).fetchone()
        games = int(totals["games"])
        average = totals["avg_chests"]
        best_time = best["best"]
        return HistorySummary(
            games=games,
            average_chests=None if average is None else float(average),
            best_time_s=None if best_time is None else float(best_time),
            goals_met=int(totals["goals_met"] or 0),
        )

    def delete(self, match_id: int) -> None:
        self._conn.execute("DELETE FROM matches WHERE id = ?", (int(match_id),))
        self._conn.commit()

    def clear(self) -> None:
        self._conn.execute("DELETE FROM matches")
        self._conn.commit()

    def export_csv(self, path: Path) -> int:
        matches = self.all_matches(newest_first=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(CSV_COLUMNS)
            for match in matches:
                writer.writerow(
                    [
                        match.started_at,
                        match.ended_at,
                        match.chests,
                        match.goal,
                        "Yes" if match.goal_met else "No",
                        f"{match.duration_s:.3f}",
                        "" if match.time_to_goal_s is None else f"{match.time_to_goal_s:.3f}",
                        ""
                        if match.avg_seconds_per_chest is None
                        else f"{match.avg_seconds_per_chest:.3f}",
                        json.dumps(list(match.chest_timestamps)),
                    ]
                )
        return len(matches)


def _record_from_row(row: sqlite3.Row) -> MatchRecord:
    timestamps = json.loads(row["chest_timestamps"])
    return MatchRecord(
        id=int(row["id"]),
        started_at=str(row["started_at"]),
        ended_at=str(row["ended_at"]),
        chests=int(row["chests"]),
        goal=int(row["goal"]),
        goal_met=bool(row["goal_met"]),
        duration_s=float(row["duration_s"]),
        time_to_goal_s=None if row["time_to_goal_s"] is None else float(row["time_to_goal_s"]),
        avg_seconds_per_chest=(
            None if row["avg_seconds_per_chest"] is None else float(row["avg_seconds_per_chest"])
        ),
        chest_timestamps=tuple(float(value) for value in timestamps),
    )
