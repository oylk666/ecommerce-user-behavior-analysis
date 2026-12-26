"""The statistics, checked against known values, resampling and scikit-learn."""

import numpy as np
import pytest
from sklearn.metrics import roc_auc_score

from ecom import stats


def test_wilson_matches_published_example():
    low, high = stats.wilson(15, 148)  # Newcombe (1998), method 3
    assert (round(low, 4), round(high, 4)) == (0.0624, 0.1605)
    assert stats.wilson(0, 0) is None


def test_ratio_interval_matches_resampling_of_users():
    rng = np.random.default_rng(3)
    sessions = rng.geometric(0.2, 800)
    orders = rng.binomial(sessions, rng.beta(1, 9, 800))  # users differ, so their sessions are correlated
    result = stats.ratio(orders, sessions)
    picks = rng.integers(0, 800, (4000, 800))
    draws = orders[picks].sum(axis=1) / sessions[picks].sum(axis=1)
    assert result["low"] == pytest.approx(np.quantile(draws, 0.025), rel=0.03)
    assert result["high"] == pytest.approx(np.quantile(draws, 0.975), rel=0.03)
    # Treating sessions as independent would claim more certainty than there is.
    low, high = stats.wilson(orders.sum(), sessions.sum())
    assert high - low < 0.85 * (result["high"] - result["low"])


def test_ratio_without_any_success_is_still_uncertain():
    result = stats.ratio(np.zeros(50), np.ones(50))
    assert result["value"] == result["low"] == 0
    assert 0.05 < result["high"] < 0.1


def test_ratio_difference_has_honest_p_values():
    """Without a real difference, about 5% of p-values fall below 0.05."""
    rng = np.random.default_rng(5)
    hits = 0
    for _ in range(400):
        n1, n2 = rng.geometric(0.3, 300), rng.geometric(0.3, 300)
        rate = rng.beta(2, 18, 300)
        hits += stats.ratio_difference(rng.binomial(n1, rate), n1, rng.binomial(n2, rate), n2) < 0.05
    assert 0.02 < hits / 400 < 0.09


def test_auc_and_its_error():
    rng = np.random.default_rng(0)
    actual = rng.random(700) < 0.15
    good, weak = actual * 1.1 + rng.normal(size=700), np.round(actual * 0.4 + rng.normal(size=700), 1)  # with ties
    values, covariance = stats.auc(actual, good, weak)
    assert values == pytest.approx([roc_auc_score(actual, good), roc_auc_score(actual, weak)])
    picks = [rng.integers(0, 700, 700) for _ in range(1500)]
    difference = [roc_auc_score(actual[p], good[p]) - roc_auc_score(actual[p], weak[p]) for p in picks]
    error = np.sqrt(covariance[0, 0] + covariance[1, 1] - 2 * covariance[0, 1])
    assert error == pytest.approx(np.std(difference), rel=0.1)


WEEKEND = np.array([day % 7 >= 5 for day in range(91)])


@pytest.mark.parametrize("mean", [6, 30, 400])
def test_ordinary_days_are_not_called_unusual(mean):
    rng = np.random.default_rng(mean)
    alarms = sum(bool(stats.unusual_days(rng.poisson(mean * np.where(WEEKEND, 1.3, 1)), WEEKEND)) for _ in range(300))
    assert alarms <= 3  # at most 1 in 100


def test_promotion_and_holiday_are_found_with_their_dates():
    rng = np.random.default_rng(2)
    mean = 60 * np.where(WEEKEND, 1.25, 1)
    mean[39:47] *= 0.45
    mean[65:68] *= 2.3
    holiday, promotion = stats.unusual_days(rng.poisson(mean), WEEKEND)
    assert (holiday["start"], holiday["end"]) == (39, 46)
    assert (promotion["start"], promotion["end"]) == (65, 67)
    assert holiday["ratio"] == pytest.approx(0.45, abs=0.08)
    assert promotion["ratio"] == pytest.approx(2.3, abs=0.3)


def test_short_or_empty_series_are_skipped():
    assert stats.unusual_days(np.array([5, 50, 5]), np.zeros(3, bool)) == []
    assert stats.unusual_days(np.zeros(60), np.zeros(60, bool)) == []
