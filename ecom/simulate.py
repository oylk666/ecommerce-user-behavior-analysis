"""Simulate an e-commerce event log whose patterns are known in advance.

The original sample file is uniform random noise, so no analysis of it can find anything.
This generator plants patterns on purpose (evening peak, weekend lift, a promotion, a holiday
dip, good and bad categories) and injects dirty rows. The planted values are returned as
``truth``, so tests can check that the pipeline recovers them and invents nothing else.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Category:
    name: str
    traffic: float  # share of item views
    buy: float  # multiplier on the probability of buying
    price: float  # median price


CATEGORIES = (
    Category("女装", 0.150, 0.45, 159),  # planted: most traffic, poor conversion
    Category("手机数码", 0.120, 0.80, 1299),
    Category("美妆护肤", 0.100, 1.20, 129),
    Category("家居日用", 0.095, 1.10, 49),
    Category("食品生鲜", 0.090, 1.35, 39),
    Category("男装", 0.080, 0.95, 139),
    Category("鞋靴", 0.070, 0.85, 229),
    Category("运动户外", 0.060, 1.00, 189),
    Category("母婴", 0.055, 1.40, 89),
    Category("家用电器", 0.045, 0.75, 599),
    Category("箱包配饰", 0.040, 0.90, 119),
    Category("图书文具", 0.035, 1.30, 35),
    Category("宠物用品", 0.030, 2.10, 59),  # planted: little traffic, best conversion
    Category("汽车用品", 0.020, 1.00, 79),
    Category("珠宝钟表", 0.010, 0.60, 899),
)

# Relative traffic per hour, 0-23. Evenings peak at 20:00-22:59 on every day of the week.
WEEKDAY_HOURS = (2.2, 1.2, 0.6, 0.4, 0.3, 0.4, 0.9, 1.8, 2.8, 3.6, 4.0, 4.4,
                 5.4, 5.0, 4.2, 4.0, 4.0, 4.2, 4.8, 6.2, 8.0, 9.0, 7.2, 4.4)  # fmt: skip
WEEKEND_HOURS = (3.0, 1.8, 0.9, 0.5, 0.3, 0.3, 0.6, 1.1, 2.0, 3.4, 4.6, 5.0,
                 5.0, 5.2, 5.6, 5.8, 5.6, 5.0, 4.8, 5.8, 7.4, 8.2, 7.0, 5.0)  # fmt: skip


@dataclass(frozen=True)
class Episode:
    """A run of days on which traffic and buying differ from normal."""

    start: str
    end: str
    traffic: float
    buy: float


@dataclass(frozen=True)
class SimConfig:
    users: int = 5000
    days: int = 91
    start: str = "2024-01-01"
    seed: int = 2024
    items: int = 600
    weekend_traffic: float = 1.25
    promotion: Episode = Episode("2024-03-06", "2024-03-08", traffic=2.0, buy=1.7)
    holiday: Episode = Episode("2024-02-09", "2024-02-16", traffic=0.6, buy=0.65)
    intent_rate: float = 0.085  # chance that a viewed item goes to cart or favorites
    buy_after_cart: float = 0.27
    buy_after_favorite: float = 0.13
    buy_directly: float = 0.004  # bought from the product page, no cart or favorite
    dirty: bool = True


def _day_factors(cfg: SimConfig, dates: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    traffic = np.where(dates.day_of_week >= 5, cfg.weekend_traffic, 1.0)
    buy = np.ones(len(dates))
    for episode in (cfg.promotion, cfg.holiday):
        mask = (dates >= episode.start) & (dates <= episode.end)
        traffic = np.where(mask, traffic * episode.traffic, traffic)
        buy = np.where(mask, buy * episode.buy, buy)
    return traffic, buy


def _build_items(cfg: SimConfig, rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for index, category in enumerate(CATEGORIES):
        count = max(5, round(cfg.items * category.traffic))
        popularity = 1 / np.arange(1, count + 1) ** 0.9  # a few hits, a long tail
        prices = np.round(category.price * rng.lognormal(0, 0.45, count), 1)
        for rank in range(count):
            rows.append((index, popularity[rank] / popularity.sum(), max(prices[rank], 1.0)))
    items = pd.DataFrame(rows, columns=["category", "weight", "price"])
    items["item_id"] = 20001 + rng.permutation(len(items))
    return items


def simulate(cfg: SimConfig = SimConfig()) -> tuple[pd.DataFrame, dict]:
    """Return the event log (same columns as the CSV) and the planted truth."""
    rng = np.random.default_rng(cfg.seed)
    dates = pd.date_range(cfg.start, periods=cfg.days)
    traffic, buy = _day_factors(cfg, dates)
    items = _build_items(cfg, rng)
    # Cumulative weights: np.searchsorted(cumulative, uniform draw) picks an index quickly.
    shelves = [group["weight"].cumsum().to_numpy() for _, group in items.groupby("category")]
    weights = np.array([c.traffic for c in CATEGORIES])
    weights = weights / weights.sum()
    any_category = weights.cumsum()
    hours = np.array([WEEKDAY_HOURS, WEEKEND_HOURS]).cumsum(axis=1)
    hours /= hours[:, -1:]

    # Users differ in how often they visit, how readily they buy and how long they stay.
    existing = rng.random(cfg.users) < 0.35
    first_day = np.where(existing, 0, rng.integers(0, cfg.days, cfg.users))
    visits_per_day = rng.gamma(0.9, 0.19 / 0.9, cfg.users)
    readiness = rng.lognormal(-0.18, 0.6, cfg.users)
    one_off = ~existing & (rng.random(cfg.users) < 0.35)
    stay = np.where(one_off, 0, rng.exponential(55, cfg.users)).astype(int)
    last_day = np.minimum(first_day + stay, cfg.days - 1)
    # Three favorite categories each, drawn by traffic (Gumbel top-k = sampling without replacement).
    favorites = np.argsort(-(np.log(weights) + rng.gumbel(size=(cfg.users, len(weights)))), axis=1)[:, :3]

    day_grid = np.arange(cfg.days)
    alive = (day_grid >= first_day[:, None]) & (day_grid <= last_day[:, None])
    # New users come back often in the first days, then settle down: that bends the retention curve.
    age = np.where(existing[:, None], 999, day_grid - first_day[:, None])
    novelty = 1 + 2.2 * np.exp(-np.maximum(age, 0) / 2.5)
    visits = rng.poisson(visits_per_day[:, None] * novelty * traffic) * alive
    new_users = np.flatnonzero(~existing)
    visits[new_users, first_day[new_users]] = np.maximum(visits[new_users, first_day[new_users]], 1)

    is_weekend = (dates.day_of_week >= 5).astype(int)
    records: list[tuple[int, int, int, str, int]] = []  # user, category, shelf rank, behavior, second
    user_index, day_index = np.nonzero(visits)
    for user, day in zip(
        np.repeat(user_index, visits[user_index, day_index]),
        np.repeat(day_index, visits[user_index, day_index]),
        strict=True,
    ):
        hour = int(np.searchsorted(hours[is_weekend[day]], rng.random()))
        clock = day * 86400 + hour * 3600 + rng.integers(0, 3600)
        checkout = []
        for _ in range(rng.geometric(0.27)):
            if rng.random() < 0.55:
                category = int(favorites[user, rng.integers(3)])
            else:
                category = min(int(np.searchsorted(any_category, rng.random())), len(weights) - 1)
            shelf = shelves[category]
            item = (category, min(int(np.searchsorted(shelf, rng.random())), len(shelf) - 1))
            records.append((user, *item, "view", clock))
            clock += int(rng.lognormal(3.6, 0.8)) + 3
            chance = CATEGORIES[category].buy * buy[day] * readiness[user] ** 0.5
            if rng.random() < min(cfg.intent_rate * readiness[user], 0.6):
                to_cart = rng.random() < 0.7
                records.append((user, *item, "cart" if to_cart else "favorite", clock))
                clock += int(rng.lognormal(3.0, 0.7)) + 2
                chance *= cfg.buy_after_cart if to_cart else cfg.buy_after_favorite
            else:
                chance *= cfg.buy_directly
            if rng.random() < min(chance, 0.9):
                checkout.append(item)
        for item in checkout:
            when = rng.random()
            if when < 0.6:  # same visit
                clock += int(rng.lognormal(4.0, 0.6)) + 5
                records.append((user, *item, "purchase", clock))
                continue
            # Comes back later, looks again, then buys.
            wait = rng.uniform(0.6, 24) * 3600 if when < 0.85 else rng.uniform(1, 6) * 86400
            later = clock + int(wait)
            records.append((user, *item, "view", later))
            records.append((user, *item, "purchase", later + int(rng.lognormal(4.4, 0.6)) + 5))

    log = pd.DataFrame(records, columns=["user", "category", "rank", "behavior_type", "second"])
    log = log.sort_values(["user", "second"], kind="stable", ignore_index=True)
    # One user never does two things in the same second: push ties forward.
    step = log.groupby("user").cumcount()
    log["second"] = (log["second"] - step).groupby(log["user"]).cummax() + step
    log = log[log["second"] < cfg.days * 86400]

    lookup = items.assign(rank=items.groupby("category").cumcount()).set_index(["category", "rank"])
    detail = lookup.loc[list(zip(log["category"], log["rank"], strict=True))]
    events = pd.DataFrame(
        {
            "user_id": 100001 + log["user"].to_numpy(),
            "item_id": detail["item_id"].to_numpy(),
            "category_id": np.array([c.name for c in CATEGORIES])[log["category"].to_numpy()],
            "behavior_type": log["behavior_type"].to_numpy(),
            "timestamp": (dates[0] + pd.to_timedelta(log["second"].to_numpy(), unit="s")),
            "price": detail["price"].to_numpy(),
        }
    )
    truth = {
        "config": asdict(cfg),
        "clean_events": len(events),
        "peak_hours": [20, 21, 22],
        "low_conversion_category": "女装",
        "high_conversion_category": "宠物用品",
        "categories": [asdict(c) for c in CATEGORIES],
    }
    events["timestamp"] = events["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    if cfg.dirty:
        events, truth["dirty"] = _add_dirt(events, cfg, items, rng)
    events = events.sort_values("timestamp", kind="stable", ignore_index=True)
    return events, truth


def _add_dirt(
    events: pd.DataFrame, cfg: SimConfig, items: pd.DataFrame, rng: np.random.Generator
) -> tuple[pd.DataFrame, dict]:
    """Add the problems real logs have. Each kind hits different rows, so counts are exact."""
    events = events.reset_index(drop=True)
    n = len(events)
    plan = {
        "missing_category": round(n * 0.006),
        "duplicates": round(n * 0.004),
        "invalid_behavior": 60,
        "bad_timestamp": 40,
        "absurd_date": 15,
    }
    picked = np.split(rng.permutation(n)[: sum(plan.values())], np.cumsum(list(plan.values()))[:-1])
    rows = dict(zip(plan, picked, strict=True))

    duplicated = events.loc[rows["duplicates"]].copy()
    junk = {
        "invalid_behavior": ("behavior_type", ["click?", "unknown", "test"]),
        "bad_timestamp": ("timestamp", ["N/A", "2024-13-45 25:61:00", "null"]),
        "absurd_date": ("timestamp", ["1970-01-01 08:00:00", "2099-12-31 23:59:59"]),
    }
    extra = [duplicated]
    for kind, (column, values) in junk.items():
        bad = events.loc[rows[kind]].copy()  # extra broken rows; the originals stay
        bad[column] = rng.choice(values, len(bad))
        extra.append(bad)
    events.loc[rows["missing_category"], "category_id"] = None

    bots = []
    for bot in range(3):
        size = 700 + 100 * bot
        shelf = items.sample(size, replace=True, random_state=bot)
        begin = pd.Timestamp(cfg.start) + pd.Timedelta(days=20 + 15 * bot, hours=1)
        bots.append(
            pd.DataFrame(
                {
                    "user_id": 990001 + bot,
                    "item_id": shelf["item_id"].to_numpy(),
                    "category_id": np.array([c.name for c in CATEGORIES])[shelf["category"].to_numpy()],
                    "behavior_type": "view",
                    "timestamp": (begin + pd.to_timedelta(np.arange(size) * 25, unit="s")).strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "price": shelf["price"].to_numpy(),
                }
            )
        )
    dirt = {**plan, "bot_users": 3, "bot_events": sum(len(b) for b in bots)}
    return pd.concat([events, *extra, *bots], ignore_index=True), dirt


def write_demo(csv_path: Path, truth_path: Path, cfg: SimConfig = SimConfig()) -> pd.DataFrame:
    events, truth = simulate(cfg)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    compression = {"method": "gzip", "mtime": 0} if csv_path.suffix == ".gz" else None
    events.to_csv(csv_path, index=False, compression=compression)
    truth_path.write_text(json.dumps(truth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return events
