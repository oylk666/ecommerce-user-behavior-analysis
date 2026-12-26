"""Who will buy in the next days? Trained on the past, judged on the most recent period.

The split is by time, never random: the model learns from earlier snapshots and is scored once
on the last one, exactly as it would be used. It also has to beat a simple rule that needs no
model at all. If it cannot tell buyers from non-buyers, the result says so.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from . import stats
from .store import Store

FEATURES = [
    "days_since_active",
    "active_days",
    "categories",
    "views",
    "intents",
    "purchases",
    "views_recent",
    "intents_recent",
    "open_items",
    "days_known",
]
MIN_TRAIN_BUYERS = 40
MIN_TEST_BUYERS = 15
USEFUL_AUC = 0.55  # the lower end of the interval has to pass this


def plan(span_days: int) -> dict | None:
    """Choose window lengths that fit the data; None if it is too short."""
    if span_days < 8:
        return None
    horizon = 7 if span_days >= 28 else max(1, span_days // 4)
    lookback = min(28, span_days // 3)
    return {"horizon_days": horizon, "lookback_days": lookback, "short_days": max(1, lookback // 4)}


def predict(store: Store) -> tuple[dict, pd.DataFrame | None]:
    """Return the evaluation and a score for every recently active user (or None)."""
    windows = plan(store.span_days)
    if windows is None:
        return {"status": "too_short"}, None
    horizon, lookback = windows["horizon_days"], windows["lookback_days"]

    test_day = store.span_days - horizon
    train_days = list(range(test_day - horizon, lookback - 1, -horizon))[:10]
    snapshots = {day: store.query("features", cutoff_day=day, **windows) for day in (test_day, *train_days)}
    test = snapshots[test_day]
    info = {
        **windows,
        "train_snapshots": len(train_days),
        "test_users": len(test),
        "test_buyers": int(test["bought"].sum()) if len(test) else 0,
    }
    train_buyers = sum(int(snapshots[day]["bought"].sum()) for day in train_days)
    if len(train_days) < 2 or train_buyers < MIN_TRAIN_BUYERS or info["test_buyers"] < MIN_TEST_BUYERS:
        return {"status": "too_few_buyers", **info, "train_buyers": train_buyers}, None

    train = pd.concat([snapshots[day] for day in train_days], ignore_index=True)
    # Pick the model on the newest training snapshot. The test snapshot plays no part in this.
    older = pd.concat([snapshots[day] for day in train_days[1:]], ignore_index=True)
    check = snapshots[train_days[0]]
    # Fitting needs both classes. DeLong covariance needs two observations per class.
    if (
        older["bought"].nunique() < 2
        or min(check["bought"].sum(), len(check) - check["bought"].sum()) < 2
        or len(test) - info["test_buyers"] < 2
    ):
        return {"status": "insufficient_classes", **info, "train_buyers": train_buyers}, None
    candidates = {"logistic": _logistic, "boosting": lambda: _boosting(store.settings.seed)}
    validation = {}
    for name, build in candidates.items():
        score = _fit(build(), older).predict_proba(check[FEATURES])[:, 1]
        validation[name] = stats.auc(check["bought"], score)[0][0]
    # The simpler model wins unless the complex one is clearly better.
    chosen = "boosting" if validation["boosting"] > validation["logistic"] + 0.01 else "logistic"

    actual = test["bought"].to_numpy(bool)
    results, scores = [], {}
    for name in ("rule", *candidates):
        if name == "rule":
            scores[name] = _rule(test)
        else:
            model = _fit(candidates[name](), train)
            scores[name] = model.predict_proba(test[FEATURES])[:, 1]
            if name == chosen:
                final_test_model = model
        results.append({"name": name, **_evaluate(actual, scores[name])})

    winner = next(r for r in results if r["name"] == chosen)
    importance = permutation_importance(
        final_test_model, test[FEATURES], actual, scoring="roc_auc", n_repeats=10, random_state=store.settings.seed
    )
    # Final model: learn from everything known today, then score the users active until today.
    everything = pd.concat([train, test], ignore_index=True)
    today = store.query("features", cutoff_day=store.span_days, **windows)
    today["score"] = _fit(candidates[chosen](), everything).predict_proba(today[FEATURES])[:, 1]
    evaluation = {
        "status": "ok",
        **info,
        "train_rows": len(train),
        "chosen": chosen,
        "useful": bool(winner["auc_low"] > USEFUL_AUC),
        "base_rate": float(actual.mean()),
        "models": results,
        "beats_rule": _compare(actual, scores[chosen], scores["rule"]),
        "gain": {name: _gain(actual, scores[name]) for name in ("rule", chosen)},
        "calibration": _calibration(actual, scores[chosen]),
        "importance": sorted(
            ({"feature": f, "drop": float(d)} for f, d in zip(FEATURES, importance.importances_mean, strict=True)),
            key=lambda row: -row["drop"],
        ),
        "scored_users": len(today),
    }
    return evaluation, today.drop(columns="bought").sort_values("score", ascending=False, ignore_index=True)


def _logistic():
    # Counts are very skewed; the logarithm keeps a few heavy users from dominating.
    return make_pipeline(FunctionTransformer(np.log1p), StandardScaler(), LogisticRegression(max_iter=1000))


def _boosting(seed: int):
    return HistGradientBoostingClassifier(
        learning_rate=0.05,
        max_iter=150,
        max_leaf_nodes=8,
        min_samples_leaf=40,
        l2_regularization=1.0,
        random_state=seed,
    )


def _fit(model, data: pd.DataFrame):
    return model.fit(data[FEATURES], data["bought"].astype(int))


def _rule(data: pd.DataFrame) -> np.ndarray:
    """The rule a store could use without any model: most unpaid items first, ties by latest visit."""
    return data["open_items"].to_numpy(float) * 1000 - data["days_since_active"].to_numpy(float)


def _evaluate(actual: np.ndarray, score: np.ndarray) -> dict:
    """AUC with its 95% interval, average precision, and the lift among the top 10%."""
    values, covariance = stats.auc(actual, score)
    half = stats.Z95 * np.sqrt(covariance[0, 0])
    gain = _gain(actual, score)
    return {
        "auc": values[0],
        "auc_low": max(0.0, values[0] - half),
        "auc_high": min(1.0, values[0] + half),
        "average_precision": float(average_precision_score(actual, score)),
        "top10_captured": gain[2],
        "top10_lift": gain[2] / 0.1,
    }


def _compare(actual: np.ndarray, score: np.ndarray, rule: np.ndarray) -> dict:
    """AUC of the model minus AUC of the rule, with a 95% interval for the difference."""
    values, covariance = stats.auc(actual, score, rule)
    difference = values[0] - values[1]
    half = stats.Z95 * np.sqrt(max(covariance[0, 0] + covariance[1, 1] - 2 * covariance[0, 1], 0))
    return {"difference": difference, "low": difference - half, "high": difference + half}


def _gain(actual: np.ndarray, score: np.ndarray, steps: int = 20) -> list[float]:
    """Share of all buyers found when contacting the best 0%, 5%, 10%, ... 100% of users."""
    # Users with equal scores share their buyers evenly, so the order of ties cannot matter.
    order = pd.DataFrame({"score": score, "bought": actual.astype(float)}).groupby("score")["bought"]
    table = order.agg(["size", "sum"]).sort_index(ascending=False).cumsum()
    contacted = np.concatenate([[0], table["size"].to_numpy() / len(actual)])
    found = np.concatenate([[0], table["sum"].to_numpy() / actual.sum()])
    return np.interp(np.linspace(0, 1, steps + 1), contacted, found).round(4).tolist()


def _calibration(actual: np.ndarray, score: np.ndarray, bins: int = 5) -> list[dict]:
    groups = np.array_split(np.argsort(score, kind="stable"), bins)
    return [{"predicted": float(score[g].mean()), "actual": float(actual[g].mean()), "users": len(g)} for g in groups]
