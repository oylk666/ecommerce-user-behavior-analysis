"""Run from repository root: PYTHONPATH=. .venv/bin/python validation/backtest.py"""

import json
from pathlib import Path

import pandas as pd

from ecom.ingest import load_events
from ecom.model import predict
from ecom.pipeline import plain
from ecom.store import Store

root = Path(__file__).resolve().parents[1] / "output" / "real"
rows = []
for end in ["2021-02-14", "2021-02-21", "2021-02-28"]:
    # Only use history known by that end date. Keep bots to check sensitivity to cohort filtering.
    x, _ = load_events(root / "events.csv", end=end, keep_bots=True)
    store = Store(x)
    try:
        m, _ = predict(store)
    finally:
        store.close()
    buyers = x.loc[
        (x.timestamp >= pd.Timestamp(end) - pd.Timedelta(days=6)) & (x.behavior_type == "purchase"), "user_id"
    ].nunique()
    row = plain(
        dict(
            end=end,
            all_buyers=buyers,
            **{k: m[k] for k in ["test_users", "test_buyers", "chosen", "models", "beats_rule"]},
        )
    )
    rows.append(row)
    print(
        end,
        buyers,
        m["test_buyers"],
        m["chosen"],
        [(a["name"], round(a["auc"], 4), a["top10_captured"]) for a in m["models"]],
        flush=True,
    )
    (root / "backtest.json").write_text(json.dumps(rows, indent=2))
