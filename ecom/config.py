"""Paths and the few numbers that define the metrics."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "sql"
DATA_DIR = ROOT / "data"
DEMO_CSV = DATA_DIR / "demo_events.csv.gz"
DEMO_TRUTH = DATA_DIR / "demo_truth.json"
RANDOM_CSV = DATA_DIR / "sample_data.csv"  # the original sample: uniform random noise


@dataclass(frozen=True)
class Settings:
    session_gap_minutes: int = 30  # a longer pause starts a new session
    window_days: int = 7  # a purchase belongs to a view if it follows within this many days
    bot_daily_views: int = 300  # more views than this in a day, and never any intent: a bot
    alpha: float = 0.01  # significance level for automatic findings
    min_effect: float = 0.2  # smallest relative difference worth reporting
    seed: int = 7

    def window_for(self, span_days: int) -> int:
        """Shorten the window when the data covers only a few days."""
        return max(1, min(self.window_days, span_days // 3))
