"""Turn the SQL results into the numbers the dashboard shows. No plotting, no wording."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import stats
from .store import Store


def share(part: float, whole: float) -> float | None:
    return float(part / whole) if whole else None


def overview(store: Store) -> dict:
    total = _totals(store, 0, store.span_days - 1)
    by_user = store.query("sessions_by_user")
    conversion = stats.ratio(by_user["orders"], by_user["sessions"])
    repeat = stats.wilson(total["repeat_buyers"], total["buyers"])
    result = {
        **total,
        "session_conversion": conversion,
        "repeat_rate": repeat
        and {"value": total["repeat_buyers"] / total["buyers"], "low": repeat[0], "high": repeat[1]},
        "recent": None,
    }
    days = comparison_days(store)
    if days:
        last = store.span_days - 1
        now = _totals(store, last - days + 1, last)
        before = _totals(store, last - 2 * days + 1, last - days)
        keys = ("users", "sessions", "orders", "buyers", "revenue", "order_value", "conversion")
        result["recent"] = {
            "days": days,
            "change": {k: now[k] / before[k] - 1 if now[k] is not None and before[k] else None for k in keys},
        }
    return result


def comparison_days(store: Store) -> int | None:
    """Length of the recent period: whole weeks, so weekends weigh the same on both sides."""
    return next((days for days in (28, 14, 7) if store.span_days >= 2 * days), None)


def _totals(store: Store, from_day: int, to_day: int) -> dict:
    row = store.query("overview", from_day=from_day, to_day=to_day).iloc[0]
    total = {key: int(row[key] or 0) for key in row.index if key != "revenue"}
    total["revenue"] = None if pd.isna(row["revenue"]) else round(float(row["revenue"]), 2)
    total["order_value"] = share(total["revenue"], total["orders"]) if total["revenue"] else None
    total["conversion"] = share(total["orders"], total["sessions"])
    return total


def trends(store: Store) -> dict:
    dates = pd.date_range(store.first_day, periods=store.span_days)
    daily = store.query("daily").set_index("day_idx").reindex(range(store.span_days), fill_value=0)
    daily["revenue"] = daily["revenue"].round(2)
    weekend = np.asarray(dates.day_of_week >= 5)
    orders = daily["orders"].to_numpy(float)

    episodes = stats.unusual_days(orders, weekend)
    normal = np.ones(store.span_days, bool)
    for episode in episodes:
        normal[episode["start"] : episode["end"] + 1] = False
        episode["start"], episode["end"] = (dates[episode[k]].strftime("%Y-%m-%d") for k in ("start", "end"))
    sessions = daily["sessions"].to_numpy(float)
    weekend_days, week_days = sessions[weekend & normal], sessions[~weekend & normal]
    # How much orders grew if the unusual days are left out of both periods.
    growth = None
    days = comparison_days(store)
    if days and episodes:
        recent, before = np.arange(-days, 0), np.arange(-2 * days, -days)
        recent, before = (orders[span][normal[span]] for span in (recent, before))
        growth = recent.mean() / before.mean() - 1 if len(recent) and len(before) and before.mean() else None

    grid = store.query("weekday_hour").set_index(["weekday", "hour"])
    grid = grid.reindex(pd.MultiIndex.from_product([range(7), range(24)]), fill_value=0)
    calendar = np.bincount(dates.day_of_week, minlength=7)  # how many Mondays, Tuesdays, ... the data has
    per_day = np.maximum(calendar, 1)[:, None]
    by_hour = grid["orders"].groupby(level=1).sum().to_numpy()
    traffic_by_hour = grid["sessions"].groupby(level=1).sum().to_numpy()
    peak, peak_share = _busiest_hours(by_hour)
    quiet, _ = _busiest_hours(-traffic_by_hour)
    return {
        "dates": dates.strftime("%Y-%m-%d").tolist(),
        "daily": {key: daily[key].tolist() for key in ("users", "sessions", "orders", "revenue")},
        "episodes": episodes,
        "order_growth_normal_days": growth,
        "weekend": {
            "weekend_mean": float(weekend_days.mean()) if len(weekend_days) else None,
            "weekday_mean": float(week_days.mean()) if len(week_days) else None,
            "p": stats.means_differ(weekend_days, week_days),
        },
        "hours": {
            "orders": by_hour.tolist(),
            "sessions": traffic_by_hour.tolist(),
            "peak_start": peak,
            "peak_share": peak_share,
            "quiet_start": quiet,
            "p": stats.uniform_test(by_hour),
            "traffic_p": stats.uniform_test(traffic_by_hour),
        },
        "heatmap": {
            key: np.round(grid[key].to_numpy().reshape(7, 24) / per_day, 2).tolist() for key in ("sessions", "orders")
        },
    }


def _busiest_hours(counts: np.ndarray, width: int = 3) -> tuple[int, float | None]:
    """Start and share of the busiest ``width`` hours in a row; may run past midnight."""
    windows = [np.take(counts, range(h, h + width), mode="wrap").sum() for h in range(24)]
    start = int(np.argmax(windows))
    return start, share(windows[start], counts.sum())


def funnel(store: Store) -> dict:
    row = {key: int(value) for key, value in store.query("funnel").iloc[0].items()}
    by_user = store.query("journeys_by_user").groupby("user_id")[["viewed", "bought"]].sum()
    paths = store.query("purchase_paths")
    path_total = int(paths["purchases"].sum())
    times = store.query("time_to_purchase").set_index("bucket")["purchases"].reindex(range(5), fill_value=0)
    reach = store.query("reach_by_window")
    no_intent = row["viewed"] - row["intent"]
    return {
        "window_days": store.window_days,
        **row,
        "conversion": stats.ratio(by_user["bought"], by_user["viewed"]),
        "intent_rate": share(row["intent"], row["viewed"]),
        "rate_after_intent": share(row["bought_after_intent"], row["intent"]),
        "rate_without_intent": share(row["bought_directly"], no_intent),
        "paths": {r.path: int(r.purchases) for r in paths.itertuples()},
        "paths_total": path_total,
        "untraceable_share": share(int(paths.loc[paths["path"] == "nothing", "purchases"].sum()), path_total),
        "time_to_purchase": times.tolist(),
        "reach": [
            {"days": int(r.days), "viewers": int(r.viewers), "rate": share(r.buyers, r.viewers)}
            for r in reach.itertuples()
        ],
    }


def categories(store: Store) -> dict:
    journeys = store.query("journeys_by_user")
    totals = store.query("categories").set_index("category_id")
    totals["revenue"] = totals["revenue"].astype(float)
    users = pd.Index(journeys["user_id"].unique())
    everyone = journeys.groupby("user_id")[["viewed", "bought"]].sum().reindex(users)
    overall = stats.ratio(everyone["bought"], everyone["viewed"])
    all_viewed = journeys["viewed"].sum()

    # Too many categories to compare or show (Taobao has 9,439)? Keep the busiest 30.
    busiest = totals.sort_values("views", ascending=False).head(30).index
    groups = {name: g.set_index("user_id") for name, g in journeys.groupby("category_id") if name in set(busiest)}
    rows = []
    for name in busiest:
        group = groups.get(name)
        row = {
            "name": name,
            "views": int(totals.at[name, "views"]),
            "items": int(totals.at[name, "items"]),
            "purchases": int(totals.at[name, "purchases"]),
            "revenue": None if pd.isna(totals.at[name, "revenue"]) else round(float(totals.at[name, "revenue"]), 2),
            "journeys": 0,
            "traffic_share": 0.0,
            "intent_rate": None,
            "conversion": None,
            "p": 1.0,
        }
        if group is not None:
            mine = group[["viewed", "bought"]].reindex(users, fill_value=0)
            rest = everyone - mine
            row |= {
                "journeys": int(group["viewed"].sum()),
                "traffic_share": share(group["viewed"].sum(), all_viewed),
                "intent_rate": share(group["intent"].sum(), group["viewed"].sum()),
                "conversion": stats.ratio(mine["bought"], mine["viewed"]),
            }
            # With fewer than 10 expected purchases the test is not reliable: leave p at 1.
            if row["journeys"] * overall["value"] >= 10:
                row["p"] = stats.ratio_difference(mine["bought"], mine["viewed"], rest["bought"], rest["viewed"])
        rows.append(row)
    for row, adjusted in zip(rows, stats.benjamini_hochberg([r["p"] for r in rows]), strict=True):
        row["p"] = adjusted
        relative = row["conversion"]["value"] / overall["value"] - 1 if row["conversion"] and overall["value"] else 0
        clear = adjusted < store.settings.alpha and abs(relative) >= store.settings.min_effect
        row["verdict"] = ("strong" if relative > 0 else "weak") if clear else None

    items = store.query("items")
    return {
        "overall": overall,
        "count": len(totals),
        "rows": rows,
        "concentration": _concentration(items["purchases"].to_numpy(), store.settings.seed),
        "top_items": [
            {"item": str(r.item_id), "category": r.category_id, "views": int(r.views), "purchases": int(r.purchases)}
            for r in items.head(10).itertuples()
        ],
    }


def _concentration(purchases: np.ndarray, seed: int) -> dict | None:
    """Share of purchases from the best-selling 20% of items, next to what pure luck would give.

    Even when all items sell equally well, some get more orders by chance. The simulated
    baseline shows how much of the concentration is only that.
    """
    total, count = int(purchases.sum()), len(purchases)
    if total == 0 or count < 5:
        return None
    top = max(1, round(count * 0.2))
    rng = np.random.default_rng(seed)
    by_luck = [np.sort(rng.multinomial(total, np.full(count, 1 / count)))[-top:].sum() / total for _ in range(200)]
    return {
        "top_items": top,
        "share": float(np.sort(purchases)[-top:].sum() / total),
        "by_luck": float(np.mean(by_luck)),
        "by_luck_high": float(np.quantile(by_luck, 0.99)),
    }


def retention(store: Store) -> dict:
    # Weekly cohorts need at least four full weeks; shorter data gets daily ones.
    period = 7 if store.span_days >= 28 else 1
    table = store.query("cohorts", period_days=period)
    full_periods = store.span_days // period  # the last, incomplete period is left out
    table = table[table["cohort"] + table["age"] < full_periods]
    grid = table.pivot(index="cohort", columns="age", values="users") if len(table) else pd.DataFrame()
    cohorts = []
    for cohort in grid.index:
        size = int(grid.at[cohort, 0])
        ages = range(full_periods - int(cohort))
        values = [grid.at[cohort, a] if a in grid.columns and not pd.isna(grid.at[cohort, a]) else 0 for a in ages]
        start = store.first_day + pd.Timedelta(days=int(cohort) * period)
        cohorts.append(
            {"start": start.strftime("%Y-%m-%d"), "users": size, "rates": [round(v / size, 4) for v in values]}
        )

    # Users seen in the first week are mostly old users whose real first visit we cannot see.
    skip = 7 if store.span_days >= 28 else 0
    curve = []
    max_age = min(30, store.span_days - skip - 1)
    if max_age >= 1:
        for row in store.query("day_n_retention", max_age=max_age, skip_days=skip).itertuples():
            interval = stats.wilson(row.returned, row.users)
            curve.append(
                {
                    "age": int(row.age),
                    "users": int(row.users),
                    "rate": row.returned / row.users,
                    "low": interval[0],
                    "high": interval[1],
                }
            )
    return {"period_days": period, "cohorts": cohorts, "skipped_days": skip, "curve": curve}
