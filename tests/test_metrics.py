"""Metrics on a log small enough to check by hand, and against a second implementation."""

from collections import Counter

import numpy as np
import pandas as pd
import pytest

from ecom import metrics
from ecom.ingest import load_events, subset
from ecom.store import DAY, Store

# user, item, category, behavior, January day and time. The window is 7 days, the session gap 30 minutes.
LOG = [
    ("A", 1, "x", "view", "01 10:00"),  # A1: view, cart, purchase in 10 minutes
    ("A", 1, "x", "cart", "01 10:05"),
    ("A", 1, "x", "purchase", "01 10:10"),
    ("A", 2, "x", "view", "01 10:20"),  # A2: only looked
    ("B", 1, "x", "view", "02 09:00"),  # B1: bought without cart; a pause of exactly 30 minutes is one session
    ("B", 1, "x", "purchase", "02 09:30"),
    ("B", 3, "y", "purchase", "03 12:00"),  # B3: bought first, viewed later: not a conversion
    ("B", 3, "y", "view", "03 12:05"),
    ("C", 2, "x", "view", "04 08:00"),  # C2: favorite, but bought after 10 days: outside the window
    ("C", 2, "x", "favorite", "05 08:00"),
    ("C", 2, "x", "purchase", "14 08:00"),
    ("A", 5, "y", "view", "15 20:00"),  # A5: favorite and cart, bought the next day
    ("A", 5, "y", "favorite", "15 20:01"),
    ("A", 5, "y", "cart", "15 20:02"),
    ("A", 5, "y", "purchase", "16 20:02"),
    ("C", 4, "y", "view", "28 10:00"),  # C4 and D9: too close to the end to judge
    ("D", 9, "y", "view", "31 23:00"),
]


@pytest.fixture
def store(write_csv):
    rows = [(u, i, c, b, f"2024-01-{when}:00") for u, i, c, b, when in LOG]
    events, _ = load_events(write_csv(rows))
    store = Store(events)
    yield store
    store.close()


def test_window_and_span(store):
    assert (store.span_days, store.window_days) == (31, 7)


def test_sessions_and_orders(store):
    total = store.query("overview").iloc[0]
    # A: Jan 1, 15, 16. B: Jan 2, 3. C: Jan 4, 5, 14, 28. D: Jan 31.
    assert total["sessions"] == 10
    assert total["orders"] == 5
    assert total["buyers"] == 3
    assert total["repeat_buyers"] == 2  # A and B; C ordered once
    assert total["bounces"] == 6  # A on Jan 16, all four of C, D


def test_ordered_funnel(store):
    row = store.query("funnel").iloc[0].to_dict()
    assert row == {"viewed": 6, "intent": 3, "bought_after_intent": 2, "bought_directly": 1}


def test_time_to_purchase(store):
    # 10 minutes, 30 minutes, and one day and 2 minutes
    assert metrics.funnel(store)["time_to_purchase"] == [1, 1, 0, 1, 0]


def test_purchase_paths_look_back_one_window(store):
    # The three purchases of the first week are left out: earlier events may be missing.
    paths = store.query("purchase_paths").set_index("path")["purchases"].to_dict()
    assert paths == {"nothing": 1, "cart_and_favorite": 1}


def test_day_n_retention(store):
    # Nobody is left out here (skip_days=0). First days: A 1, B 2, C 4, D 31.
    curve = store.query("day_n_retention", max_age=14, skip_days=0).set_index("age")
    assert curve.loc[1, ["users", "returned"]].tolist() == [3, 2]  # B on Jan 3 and C on Jan 5; D has no next day
    assert curve.loc[14, ["users", "returned"]].tolist() == [3, 1]  # A on Jan 15


def test_customers_know_nothing_about_the_future(store):
    row = store.query("customers", as_of_day=13).set_index("user_id")  # end of January 14
    assert row.loc["A", ["recency", "frequency"]].tolist() == [13, 1]
    assert row.loc["C", ["recency", "frequency"]].tolist() == [0, 1]
    assert "D" not in row.index


def test_sql_matches_a_second_implementation(demo):
    """Recount funnel, sessions and retention with plain loops over three weeks of the demo data."""
    events = subset(demo[0], end="2024-01-21")
    store = Store(events)
    window, last = store.window_days * DAY, events["ts"].max()

    sessions, orders, previous = 0, set(), None
    journeys: dict[tuple, list] = {}
    active: dict[int, set] = {}
    for e in events.itertuples():
        if previous is None or previous.user_id != e.user_id or e.ts - previous.ts > 1800:
            sessions += 1
        if e.behavior_type == "purchase":
            orders.add(sessions)
        journeys.setdefault((e.user_id, e.item_id), []).append(e)
        active.setdefault(e.user_id, set()).add(e.day_idx)
        previous = e

    counts = Counter()
    for steps in journeys.values():
        first = next((k for k, e in enumerate(steps) if e.behavior_type == "view"), None)
        if first is None or steps[first].ts > last - window:
            continue
        later = [e for e in steps[first + 1 :] if e.ts <= steps[first].ts + window]
        purchase = next((k for k, e in enumerate(later) if e.behavior_type == "purchase"), None)
        intent = any(e.behavior_type in ("cart", "favorite") for e in later[:purchase])
        counts["viewed"] += 1
        counts["intent"] += intent
        counts["bought_after_intent"] += purchase is not None and intent
        counts["bought_directly"] += purchase is not None and not intent

    total = store.query("overview").iloc[0]
    assert (total["sessions"], total["orders"]) == (sessions, len(orders))
    assert store.query("funnel").iloc[0].to_dict() == dict(counts)

    curve = store.query("day_n_retention", max_age=5, skip_days=0).set_index("age")
    for age in range(1, 6):
        eligible = [days for days in active.values() if min(days) + age <= store.span_days - 1]
        returned = sum(min(days) + age in days for days in eligible)
        assert curve.loc[age].tolist() == [len(eligible), returned]
    store.close()


def test_totals_agree_across_sections(demo_result):
    result, users = demo_result
    overview = result["overview"]
    assert sum(result["trends"]["daily"]["orders"]) == overview["orders"]
    assert sum(result["trends"]["hours"]["orders"]) == overview["orders"]
    assert sum(result["trends"]["daily"]["sessions"]) == overview["sessions"]
    assert sum(row["purchases"] for row in result["categories"]["rows"]) == overview["purchases"]
    assert sum(row["journeys"] for row in result["categories"]["rows"]) == result["funnel"]["viewed"]
    assert sum(row["users"] for row in result["segments"]["rows"]) == overview["users"] == len(users)
    assert sum(row["orders"] for row in result["segments"]["rows"]) == overview["orders"]
    assert sum(result["trends"]["daily"]["revenue"]) == pytest.approx(overview["revenue"], rel=1e-4)


def test_first_cohort_column_is_complete(demo_result):
    for cohort in demo_result[0]["retention"]["cohorts"]:
        assert cohort["rates"][0] == 1
        assert all(0 <= rate <= 1 for rate in cohort["rates"])


def test_concentration_of_equal_items_is_only_luck():
    purchases = np.random.default_rng(0).multinomial(3000, np.full(200, 1 / 200))
    result = metrics._concentration(purchases, seed=1)
    assert result["share"] == pytest.approx(result["by_luck"], abs=0.02)


@pytest.mark.parametrize("behaviors", [["view"], ["purchase"], ["view", "cart"]])
def test_incomplete_logs_do_not_crash(write_csv, behaviors):
    from ecom.pipeline import analyze

    times = pd.date_range("2024-01-01", periods=60, freq="17h").strftime("%Y-%m-%d %H:%M:%S")
    rows = [(k % 7, k % 5, "x", behaviors[k % len(behaviors)], time) for k, time in enumerate(times)]
    result, users = analyze(*load_events(write_csv(rows)))
    assert result["overview"]["events"] == 60
    assert len(users) == 7
