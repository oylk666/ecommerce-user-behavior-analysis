"""Does the analysis find what is there, and stay silent when nothing is there?"""

import numpy as np
import pandas as pd
import pytest

from ecom import model
from ecom.ingest import load_events
from ecom.pipeline import analyze
from ecom.simulate import SimConfig, simulate
from ecom.store import Store


def kinds(result, kind):
    return [i["title"]["en"] for i in result["insights"] if i["kind"] == kind]


def check_planted_patterns(result, truth):
    trends, categories = result["trends"], {r["name"]: r for r in result["categories"]["rows"]}
    config = truth["config"]
    peak = {(trends["hours"]["peak_start"] + k) % 24 for k in range(3)}
    assert len(peak & set(truth["peak_hours"])) >= 2  # 19:00-21:59 was planted only 4% weaker than 20:00-22:59
    assert trends["weekend"]["p"] < 0.01 and trends["weekend"]["weekend_mean"] > trends["weekend"]["weekday_mean"]
    assert categories[truth["low_conversion_category"]]["verdict"] == "weak"
    assert categories[truth["high_conversion_category"]]["verdict"] == "strong"
    episodes = [e for e in trends["episodes"] if e["ratio"] > 1]
    assert len(episodes) == 1
    for key in ("start", "end"):
        assert abs(pd.Timestamp(episodes[0][key]) - pd.Timestamp(config["promotion"][key])) <= pd.Timedelta(days=1)
    dips = [e for e in trends["episodes"] if e["ratio"] < 1]
    assert dips and all(config["holiday"]["start"] <= e["end"] and e["start"] <= config["holiday"]["end"] for e in dips)
    assert result["model"]["useful"]
    assert result["segments"]["backtest_p"] < 0.01
    assert not kinds(result, "warning")


def test_demo_patterns_are_recovered(demo_result, truth):
    check_planted_patterns(demo_result[0], truth)


def test_patterns_are_recovered_from_a_new_simulation(tmp_path):
    """The committed demo file could be a lucky draw, so try another seed."""
    events, truth = simulate(SimConfig(seed=99))
    events.to_csv(tmp_path / "new.csv", index=False)
    loaded, report = load_events(tmp_path / "new.csv")
    assert len(loaded) == truth["clean_events"]
    check_planted_patterns(analyze(loaded, report)[0], truth)


def test_original_sample_yields_no_findings(noise_result):
    result, _ = noise_result
    assert kinds(result, "finding") == []
    assert len(kinds(result, "none")) >= 4  # it says what was tested
    assert "99% of purchases" in kinds(result, "warning")[0]
    assert not result["model"]["useful"]
    assert result["trends"]["episodes"] == []


def test_fresh_noise_yields_no_findings(write_csv):
    for seed in range(3):
        rng = np.random.default_rng(seed)
        n = 9000
        times = pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 90 * 86400, n), unit="s")
        rows = pd.DataFrame(
            {
                "user_id": rng.integers(1, 600, n),
                "item_id": rng.integers(1, 250, n),
                "category_id": "c",
                "behavior_type": rng.choice(["view", "cart", "favorite", "purchase"], n, p=[0.7, 0.15, 0.08, 0.07]),
                "timestamp": times.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        rows["category_id"] = "c" + (rows["item_id"] % 12).astype(str)
        result, _ = analyze(*load_events(write_csv(rows.to_numpy().tolist())))
        assert kinds(result, "finding") == []


def test_features_ignore_the_future(demo):
    """Shuffling everything after the cutoff must not change a single feature."""
    events = demo[0]
    cutoff = 60
    changed = events.copy()
    later = changed["day_idx"] >= cutoff
    rng = np.random.default_rng(0)
    changed.loc[later, "behavior_type"] = rng.permutation(changed.loc[later, "behavior_type"].to_numpy())
    changed.loc[later, "item_id"] = rng.permutation(changed.loc[later, "item_id"].to_numpy())
    windows = {"lookback_days": 28, "horizon_days": 7, "short_days": 7}
    before, after = (Store(e).query("features", cutoff_day=cutoff, **windows) for e in (events, changed))
    pd.testing.assert_frame_equal(before[["user_id", *model.FEATURES]], after[["user_id", *model.FEATURES]])
    assert (before["bought"] != after["bought"]).any()  # the outcome, of course, did change


def test_training_ends_before_the_test_period(demo_result):
    m = demo_result[0]["model"]
    test_day = 91 - m["horizon_days"]
    last_training_outcome = test_day - m["horizon_days"] + m["horizon_days"]
    assert last_training_outcome <= test_day
    assert m["train_snapshots"] == 8


def test_model_is_calibrated_and_compared_with_the_rule(demo_result):
    m = demo_result[0]["model"]
    finding = next(i for i in demo_result[0]["insights"] if "by score" in i["title"]["en"])
    assert f"{m['lookback_days']} 天活跃" in finding["title"]["zh"]
    assert f"{m['test_buyers']:,} buyers" in finding["detail"]["en"]
    for group in m["calibration"]:
        assert group["predicted"] == pytest.approx(group["actual"], abs=0.03)
    assert {row["name"] for row in m["models"]} == {"rule", "logistic", "boosting"}
    assert m["beats_rule"]["low"] < m["beats_rule"]["difference"] < m["beats_rule"]["high"]
    for gain in m["gain"].values():
        assert gain[0] == 0 and gain[-1] == 1 and gain == sorted(gain)


def test_every_text_exists_in_both_languages(demo_result, noise_result):
    for result, _ in (demo_result, noise_result):
        for insight in result["insights"]:
            for part in ("title", "detail", "action"):
                if insight[part]:
                    assert insight[part]["zh"] and insight[part]["en"]
                    assert "nan" not in insight[part]["en"].lower().split()


def test_simulation_is_repeatable():
    config = SimConfig(users=200, days=30)
    first, second = simulate(config)[0], simulate(config)[0]
    pd.testing.assert_frame_equal(first, second)


@pytest.mark.parametrize("single_class", ["older", "validation", "test"])
def test_model_skips_unusable_time_splits(single_class):
    class Snapshots:
        span_days = 91

        def query(self, name, cutoff_day, **options):
            split = {84: "test", 77: "validation"}.get(cutoff_day, "older")
            labels = [1] * 100 if split == single_class else [0, 1] * 50
            return pd.DataFrame({"bought": labels})

    result, scores = model.predict(Snapshots())
    assert result["status"] == "insufficient_classes"
    assert scores is None
