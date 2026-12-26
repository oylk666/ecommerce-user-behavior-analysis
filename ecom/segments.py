"""RFM segments, and a check that they say something about what customers do next."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import stats
from .store import Store

INTENT_DAYS = 14  # a cart or favorite this recent marks a non-buyer as interested

# Keys: recent, frequent, high value. Order = order of display.
WITH_VALUE = {
    (1, 1, 1): "champions",
    (0, 1, 1): "keep_high",
    (1, 0, 1): "grow_high",
    (0, 0, 1): "win_back_high",
    (1, 1, 0): "loyal_low",
    (0, 1, 0): "keep_low",
    (1, 0, 0): "grow_low",
    (0, 0, 0): "win_back_low",
}
# Without prices only recency and frequency are left.
WITHOUT_VALUE = {(1, 1): "active_regular", (0, 1): "sleeping_regular", (1, 0): "recent_once", (0, 0): "lost_once"}
NON_BUYERS = ("interested", "browsing")


def assign(store: Store, as_of_day: int) -> tuple[pd.DataFrame, dict]:
    """Give every user seen up to ``as_of_day`` a segment."""
    users = store.query("customers", as_of_day=as_of_day)
    for column in ("days_since_intent", "recency", "monetary"):
        users[column] = users[column].astype(float)
    buyer = users["frequency"] > 0
    has_value = bool(users.loc[buyer, "monetary"].notna().any())
    rules = {
        "recent_days": float(users.loc[buyer, "recency"].median()) if buyer.any() else None,
        "frequent_orders": 2,
        "high_value": float(users.loc[buyer, "monetary"].median()) if has_value else None,
        "intent_days": INTENT_DAYS,
    }
    segment = pd.Series(np.where(users["days_since_intent"] <= INTENT_DAYS, *NON_BUYERS), index=users.index)
    if buyer.any():
        recent = (users["recency"] <= rules["recent_days"]).astype(int)
        frequent = (users["frequency"] >= rules["frequent_orders"]).astype(int)
        if has_value:
            valuable = (users["monetary"] >= rules["high_value"]).astype(int)
            named = [WITH_VALUE[key] for key in zip(recent, frequent, valuable, strict=True)]
        else:
            named = [WITHOUT_VALUE[key] for key in zip(recent, frequent, strict=True)]
        segment = segment.where(~buyer, pd.Series(named, index=users.index))
    return users.assign(segment=segment), rules


def summarize(store: Store) -> tuple[dict, pd.DataFrame]:
    """Segment sizes today, plus the backtest: did segments of the past predict later orders?"""
    last = store.span_days - 1
    users, rules = assign(store, last)
    horizon = min(14, store.span_days // 4)
    later: dict[str, dict] = {}
    p_value = 1.0
    if horizon >= 1:
        past, _ = assign(store, last - horizon)
        orders = store.query("customers", as_of_day=last).set_index("user_id")["frequency"]
        past["bought"] = past["user_id"].map(orders) > past["frequency"]
        counts = past.groupby("segment")["bought"].agg(["sum", "size"])
        buyers_only = counts.loc[[s for s in counts.index if s not in NON_BUYERS]]
        p_value = stats.groups_differ(buyers_only["sum"], buyers_only["size"])
        for name, row in counts.iterrows():
            low, high = stats.wilson(row["sum"], row["size"])
            later[name] = {"rate": row["sum"] / row["size"], "low": low, "high": high, "users": int(row["size"])}

    names = [*(WITH_VALUE if rules["high_value"] is not None else WITHOUT_VALUE).values(), *NON_BUYERS]
    revenue = users["monetary"].sum()
    orders_total = users["frequency"].sum()
    rows = []
    for name in names:
        group = users[users["segment"] == name]
        if group.empty:
            continue
        rows.append(
            {
                "key": name,
                "users": len(group),
                "share": len(group) / len(users),
                "orders": int(group["frequency"].sum()),
                "order_share": float(group["frequency"].sum() / orders_total) if orders_total else None,
                "revenue_share": float(group["monetary"].sum() / revenue) if revenue > 0 else None,
                "recency": float(group["recency"].median()) if group["recency"].notna().any() else None,
                "later": later.get(name),
            }
        )
    return {"rules": rules, "horizon_days": horizon, "backtest_p": p_value, "rows": rows}, users
