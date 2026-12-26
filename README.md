# E-commerce user behavior analysis

English | [中文](README.zh-CN.md)

This project turns a log of views, carts, favorites and purchases into findings you can check. It cleans the data, computes every metric in SQL, reports a pattern only if it passes a statistical test, predicts who will buy next, and shows it all in an interactive dashboard that also works offline.

## Validation on real retail events

[Full validation and reproduction steps](validation/README.md) · [Offline dashboard](validation/dashboard.html) · [Weekly scores](validation/backtest.json)

We processed all 885,129 events from [an electronics store](https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-electronics-store), covering 407,283 users. All 29 independent checks passed. Across three consecutive weekly holdouts, the selected model scored **0.839–0.899 ROC AUC**, beating the rule each week.

In the final week, 127 of 1,025 buyers had been active in the preceding 28 days. The highest-scoring 10% of eligible users captured 67.72% of those 127 buyers, about 8.39% of all buyers. The examples below use simulated data.

![Dashboard: of 1,000 product views, 27 end in a purchase](figures/dashboard-en.png)

**Just want to look?** Download [`docs/index.html`](docs/index.html) and open it in a browser. Nothing to install.

## Quick start

You need Python 3.11 or newer.

* **macOS:** double-click `start.command`. If macOS blocks it, run `bash start.command` in Terminal.
* **Windows:** double-click `start.bat`.
* **Or in a terminal:**

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m ecom serve               # interactive dashboard in your browser
```

The dashboard has filters for dates and categories, accepts your own CSV, and exports a table with one row per user. Uploaded files stay on your computer.

## What it answers

| Question | Method | Result on the demo data |
|---|---|---|
| How many product views become purchases? | Ordered funnel per user and item, 7-day window | 2.7% (95% interval 2.5–2.8%) |
| When do people buy? | Tests by hour and weekend, detector for unusual days | Peak at 20:00–23:00; promotion of Mar 6–8 at 2.7 times normal |
| Which categories convert well or badly? | Intervals per category, adjusted for 15 comparisons | Women's wear 45% of average, pet supplies 2.0 times |
| Do new users come back? | Day-N and weekly cohort retention | 20% the next day, 10% on day 7 |
| Which customers matter most? | RFM segments, backtested on later orders | 22% of buyers bring in 49% of revenue |
| Who will buy in the next 7 days? | Logistic regression and gradient boosting, split by time | Among recently active users, the top 10% include 41% of buyers; a simple rule finds 37% |

## Why the findings can be trusted

**Two bars for every finding.** It has to be statistically significant (p < 0.01) and large enough to matter (at least a 20% difference; 10% for weekends). Patterns that were tested and not found are listed too.

**Known patterns are found.** The demo data is simulated, and its patterns are written down in [`data/demo_truth.json`](data/demo_truth.json). The analysis recovers them:

| Planted | Found |
|---|---|
| Promotion Mar 6–8 | Mar 6–8 |
| Holiday dip Feb 9–16 | Feb 9–16 |
| Evening peak 20:00–23:00 | 20:00–23:00 |
| 25% more visits on weekends | 21% more |
| Women's wear converts worst, pet supplies best | same two categories |
| 134,423 clean rows among 137,476 | 134,423 |

**Nothing is found where nothing is.** [`data/sample_data.csv`](data/sample_data.csv), the project's first sample, is uniform random noise. On it the analysis reports no findings, warns that 99% of purchases have no earlier event for the same item, and rejects its own model (AUC 0.45).

**The model is judged fairly.** It is trained on the past, scored once on the most recent week, and compared with a rule that needs no model.

## Use your own data

```bash
python -m ecom run events.csv      # writes dashboard.html, analysis.json and users.csv to output/
```

The format is recognized automatically:

| Format | Columns |
|---|---|
| CSV with a header | `user_id`, `item_id`, `behavior_type`, `timestamp`; optional `category_id`, `price` |
| [Taobao UserBehavior](https://tianchi.aliyun.com/dataset/649) | no header; `pv`, `buy`, `cart`, `fav`; Unix time, converted to Beijing time |
| [REES46 multi-category store](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store) | `event_time`, `event_type`, `product_id`, `price`, … |

These two public datasets are not included; download them from their publishers. The importers follow the published field descriptions and are tested on small files in the same format, not on the full downloads.

| Option | Purpose |
|---|---|
| `--sample-users 0.02` | keep a random 2% of users, with all their events |
| `--start 2024-01-01 --end 2024-01-31` | restrict the period |
| `--timezone Asia/Shanghai` | convert Unix or UTC timestamps |
| `--database output/events.db` | save SQLite data to a new file (existing files are protected) |

Large files: on a 2-core machine, 5.2 million rows in Taobao format took 15 seconds with `--sample-users 0.1`, and 130 seconds with 3.3 GB of memory in full.

## Project layout

```
ecom/            the package: ingest, store, metrics, stats, segments, model, insights, server
  web/           dashboard (plain HTML, CSS and JavaScript, charts by ECharts)
sql/             every metric definition, run by the package
data/            demo data with its planted truth, and the random sample
docs/            exported dashboard, and the methods in detail (Chinese)
tests/           hand-checked examples, a second implementation, and the two controls
ecommerce_analysis.ipynb   the analysis step by step
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

70 tests check the metrics on a log small enough to count by hand, against a second implementation, and on data with and without patterns. They also check that the model never sees the future. Tested with Python 3.11 and 3.13, pandas 2.2 and 3.0.

## Limits

* The demo results show that the method works. They say nothing about real shoppers; for that, run it on a real log.
* Findings are associations. Only an experiment can show that changing something causes more sales.
* The first visit in the data is not always the first visit. Users seen in the first week count as existing users.
