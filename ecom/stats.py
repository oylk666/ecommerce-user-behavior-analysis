"""The statistics behind the numbers: intervals, tests and a detector for unusual days."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

Z95 = 1.959964


def wilson(successes: float, total: float) -> tuple[float, float] | None:
    """95% interval for a share of independent users. Behaves well for small samples."""
    if total <= 0:
        return None
    share, z2 = successes / total, Z95**2
    center = (share + z2 / (2 * total)) / (1 + z2 / total)
    half = Z95 * np.sqrt(share * (1 - share) / total + z2 / (4 * total**2)) / (1 + z2 / total)
    return max(0.0, center - half), min(1.0, center + half)


def ratio(numerator: np.ndarray, denominator: np.ndarray) -> dict | None:
    """Sum(numerator) / sum(denominator) with a 95% interval; one entry per user.

    Sessions or journeys of the same user are not independent, so a plain binomial interval
    would be too narrow. The delta method treats the user as the unit instead.
    """
    x, y = np.asarray(numerator, float), np.asarray(denominator, float)
    if y.sum() <= 0:
        return None
    value = x.sum() / y.sum()
    if value in (0, 1):
        # No variation to measure, yet zero in a small group is still uncertain.
        low, high = wilson(value * (y > 0).sum(), (y > 0).sum())
        return {"value": value, "low": low, "high": high}
    influence = (x - value * y) / y.sum()
    error = np.sqrt((influence**2).sum() * len(x) / (len(x) - 1))
    return {"value": value, "low": max(0.0, value - Z95 * error), "high": min(1.0, value + Z95 * error)}


def ratio_difference(x1, y1, x2, y2) -> float:
    """p-value for two ratios being equal when the same users can appear in both."""
    x1, y1, x2, y2 = (np.asarray(v, float) for v in (x1, y1, x2, y2))
    if min(y1.sum(), y2.sum()) <= 0:
        return 1.0
    r1, r2 = x1.sum() / y1.sum(), x2.sum() / y2.sum()
    influence = (x1 - r1 * y1) / y1.sum() - (x2 - r2 * y2) / y2.sum()
    error = np.sqrt((influence**2).sum() * len(x1) / max(len(x1) - 1, 1))
    return float(2 * stats.norm.sf(abs(r1 - r2) / error)) if error > 0 else 1.0


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """Adjust p-values when many groups are compared at once."""
    return stats.false_discovery_control(p_values).tolist() if len(p_values) else []


def uniform_test(counts: np.ndarray) -> float:
    """p-value for "every cell is equally likely" (chi-square)."""
    counts = np.asarray(counts, float)
    return float(stats.chisquare(counts).pvalue) if counts.sum() > 0 else 1.0


def groups_differ(successes: np.ndarray, totals: np.ndarray) -> float:
    """p-value for "all groups have the same rate" (chi-square on a 2 x k table)."""
    k, n = np.asarray(successes, float), np.asarray(totals, float)
    k, n = k[n > 0], n[n > 0]
    if len(n) < 2 or k.sum() in (0, n.sum()):
        return 1.0
    return float(stats.chi2_contingency(np.vstack([k, n - k])).pvalue)


def means_differ(a: np.ndarray, b: np.ndarray) -> float:
    """p-value for two groups of days having the same mean (Welch's t-test)."""
    if len(a) < 3 or len(b) < 3 or (np.std(a) == 0 and np.std(b) == 0):
        return 1.0
    return float(stats.ttest_ind(a, b, equal_var=False).pvalue)


def auc(actual: np.ndarray, *scores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """AUC of each score and their covariance matrix (DeLong et al., 1988).

    The AUC is the chance that a random buyer scores higher than a random non-buyer. The
    covariance gives its interval, and lets two scores be compared on the same users.
    """
    actual = np.asarray(actual, bool)
    buyers, others = int(actual.sum()), int((~actual).sum())
    values, by_buyer, by_other = [], [], []
    for score in scores:
        score = np.asarray(score, float)
        ranks = stats.rankdata(score)
        own_buyer, own_other = stats.rankdata(score[actual]), stats.rankdata(score[~actual])
        by_buyer.append((ranks[actual] - own_buyer) / others)  # share of non-buyers each buyer beats
        by_other.append(1 - (ranks[~actual] - own_other) / buyers)
        values.append(by_buyer[-1].mean())
    covariance = np.atleast_2d(np.cov(by_buyer)) / buyers + np.atleast_2d(np.cov(by_other)) / others
    return np.array(values), covariance


def unusual_days(counts: np.ndarray, weekend: np.ndarray, threshold: float = 5.0, longest: int = 14) -> list[dict]:
    """Runs of up to ``longest`` days that are far from normal, for example a promotion or a holiday.

    1. The square-root transform gives counts the same noise level whether they are large or small.
    2. Normal = median of the days around it (31-day window) + typical weekend difference.
    3. Every run of days gets one score, its combined distance from normal in noise units. The best
       run is reported if it passes ``threshold``, then the search repeats on the days left over.

    Over a thousand runs are compared, so the threshold is higher than the usual 2 or 3. In
    simulations without any episode, at most 1 series in 100 raised a false alarm.
    """
    counts = np.asarray(counts, float)
    if len(counts) < 21 or counts.sum() == 0:
        return []
    root = 2 * np.sqrt(counts + 0.375)

    def local_median(values: np.ndarray) -> np.ndarray:
        return pd.Series(values).rolling(31, center=True, min_periods=11).median().to_numpy()

    lift = 0.0
    if weekend.any() and not weekend.all():
        rough = root - local_median(root)
        lift = np.median(rough[weekend]) - np.median(rough[~weekend])
    normal = local_median(root - lift * weekend) + lift * weekend
    residual = root - normal
    z = residual / max(1.0, 1.4826 * np.median(np.abs(residual)))
    usual = np.maximum((normal / 2) ** 2 - 0.375, 0)

    runs, free = [], np.ones(len(z), bool)
    while len(runs) < 6:
        best = (0.0, 0, 0)
        total = np.concatenate([[0.0], np.cumsum(z)])
        blocked = np.concatenate([[0], np.cumsum(~free)])
        for length in range(1, longest + 1):
            score = (total[length:] - total[:-length]) / np.sqrt(length)
            score[blocked[length:] > blocked[:-length]] = 0
            day = int(np.argmax(np.abs(score)))
            if abs(score[day]) > abs(best[0]):
                best = (float(score[day]), day, day + length)
        score, begin, end = best
        if abs(score) <= threshold or usual[begin:end].sum() <= 0:
            break
        runs.append(
            {
                "start": begin,
                "end": end - 1,
                "score": score,
                "ratio": float(counts[begin:end].sum() / usual[begin:end].sum()),
            }
        )
        free[begin:end] = False
    return sorted(runs, key=lambda run: run["start"])
