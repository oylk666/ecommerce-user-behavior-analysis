"""Run every step and collect one plain dictionary that can be saved as JSON."""

from __future__ import annotations

import math
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__, insights, metrics, model, segments
from .config import Settings
from .ingest import QualityReport
from .store import Store


def analyze(
    events: pd.DataFrame,
    quality: QualityReport,
    settings: Settings = Settings(),
    database: str | Path = ":memory:",
    name: str | None = None,
) -> tuple[dict, pd.DataFrame]:
    """Return the full analysis and one row per user (segment, RFM values, purchase score)."""
    store = Store(events, settings, database)
    try:
        prediction, scores = model.predict(store)
        segment_summary, users = segments.summarize(store)
        result = {
            "meta": {
                "name": name or quality.source,
                "version": __version__,
                "first_day": events["timestamp"].min().strftime("%Y-%m-%d"),
                "last_day": events["timestamp"].max().strftime("%Y-%m-%d"),
                "days": store.span_days,
                "window_days": store.window_days,
                "session_gap_minutes": settings.session_gap_minutes,
                "has_price": quality.has_price,
            },
            "quality": asdict(quality),
            "overview": metrics.overview(store),
            "trends": metrics.trends(store),
            "funnel": metrics.funnel(store),
            "categories": metrics.categories(store),
            "retention": metrics.retention(store),
            "segments": segment_summary,
            "model": prediction,
        }
    finally:
        store.close()
    if "source_session" in events:
        purchased = events.loc[events["behavior_type"] == "purchase", ["user_id", "source_session"]]
        result["overview"]["source_purchase_sessions"] = len(purchased.dropna().drop_duplicates())
        result["overview"]["missing_purchase_sessions"] = int(purchased["source_session"].isna().sum())
    if prediction["status"] == "ok":
        test_start = result["meta"]["days"] - prediction["horizon_days"]
        targets = (events["day_idx"] >= test_start) & (events["behavior_type"] == "purchase")
        prediction["all_test_buyers"] = events.loc[targets, "user_id"].nunique()
    for row in segment_summary["rows"]:
        row["name"] = dict(zip(("zh", "en"), insights.SEGMENT_NAMES[row["key"]], strict=True))
    result["insights"] = insights.build(result, quality, settings)
    if scores is not None:
        users = users.merge(scores[["user_id", "open_items", "score"]], on="user_id", how="left")
        users = users.sort_values("score", ascending=False, na_position="last", ignore_index=True)
    return plain(result), users


def plain(value):
    """Turn numpy values into plain Python, NaN into None, and preserve numeric precision."""
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, np.ndarray)):
        return [plain(item) for item in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return None if not math.isfinite(value) else float(value)
    return value
