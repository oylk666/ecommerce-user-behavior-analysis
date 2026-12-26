"""A small SQLite wrapper. Every metric definition lives in sql/ and is run from there."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from .config import SQL_DIR, Settings
from .ingest import DataError

DAY = 86400
TABLE_COLUMNS = [
    "event_id",
    "user_id",
    "item_id",
    "category_id",
    "behavior_type",
    "ts",
    "day_idx",
    "weekday",
    "hour",
    "price",
]


def _make_room(path: Path) -> None:
    """Reserve a new database without overwriting an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.touch(exist_ok=False)
    except FileExistsError as exc:
        raise DataError(
            f"{path} 已存在，请为数据库选择新文件名。",
            f"{path} already exists. Choose a new database filename.",
        ) from exc


class Store:
    """Loads clean events into SQLite and builds the session and journey tables."""

    def __init__(self, events: pd.DataFrame, settings: Settings = Settings(), path: str | Path = ":memory:"):
        self.settings = settings
        self.first_day = events["timestamp"].min().normalize()
        self.span_days = int(events["day_idx"].max()) + 1
        self.window_days = settings.window_for(self.span_days)
        first_ts, last_ts = int(events["ts"].min()), int(events["ts"].max())
        window = self.window_days * DAY
        # Values any query may refer to as :name.
        self.defaults = {
            "gap_seconds": settings.session_gap_minutes * 60,
            "window_seconds": window,
            "first_ts": first_ts,
            "last_view_ts": last_ts - window,
            "span_days": self.span_days,
            "last_day": self.span_days - 1,
            "from_day": 0,
            "to_day": self.span_days - 1,
        }
        if str(path) != ":memory:":
            _make_room(Path(path))
        self.connection = sqlite3.connect(path)
        self._run_script("00_schema")
        rows = events[TABLE_COLUMNS].astype(object)
        rows = rows.where(rows.notna(), None)
        marks = ", ".join("?" * len(TABLE_COLUMNS))
        self.connection.executemany(f"INSERT INTO events VALUES ({marks})", rows.itertuples(index=False, name=None))
        self._run_script("01_sessions")
        self._run_script("02_journeys")
        self.connection.commit()

    def query(self, name: str, **params) -> pd.DataFrame:
        """Run sql/<name>.sql and return the result."""
        sql = (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
        return pd.read_sql_query(sql, self.connection, params={**self.defaults, **params})

    def _run_script(self, name: str) -> None:
        """Run a file with several statements; unlike executescript, this allows :name values."""
        statement = ""
        for line in (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8").splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                self.connection.execute(statement, self.defaults)
                statement = ""

    def close(self) -> None:
        self.connection.close()
