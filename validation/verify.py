"""From repository root: .venv/bin/python validation/verify.py"""

import json
from pathlib import Path

import pandas as pd
from sklearn.metrics import roc_auc_score

root = Path(__file__).resolve().parents[1] / "output" / "real"
x = pd.read_csv(root / "events.csv", dtype={"user_id": str, "category_id": str})
x["t"] = pd.to_datetime(x.event_time, format="%Y-%m-%d %H:%M:%S UTC")
u = "user_id"
k = [u, "product_id"]
b = "event_type"
print(len(x), x.t.min(), x.t.max(), x[b].value_counts(), x[u].nunique(), x.isna().sum())
print("raw purchase sessions", x.loc[x[b] == "purchase", [u, "user_session"]].drop_duplicates().shape)
x = x.drop_duplicates([*k, b, "t"]).copy()
x["day"] = x.t.dt.floor("D")
bots = set(x.groupby([u, "day"]).size().loc[lambda s: s > 300].index.get_level_values(0)) - set(
    x.loc[x[b] != "view", u]
)
x = x[~x[u].isin(bots)].sort_values([u, "t"])
x["sid"] = (x[u].ne(x[u].shift()) | (x.t.diff() > pd.Timedelta(minutes=30))).cumsum()
v = x[x[b] == "view"]
p = x[x[b] == "purchase"]
orders = p.drop_duplicates("sid")
print("day coverage", x.groupby("day").size().iloc[[0, 1, -2, -1]], x.day.nunique())
print(
    "clean purchases, source sessions, reconstructed sessions",
    len(p),
    len(p.drop_duplicates([u, "user_session"])),
    len(orders),
)
first = v.groupby(k).t.min().rename("start")
eligible = first[first <= x.t.max() - pd.Timedelta(days=7)]
follow = x[x[b] != "view"].join(eligible, on=k, how="inner")
follow = follow[(follow.t >= follow.start) & (follow.t <= follow.start + pd.Timedelta(days=7))]
paid = follow[follow[b] == "purchase"].groupby(k).t.min()
cart = follow[follow[b] == "cart"].groupby(k).t.min()
intent = cart[cart <= paid.reindex(cart.index).fillna(pd.Timestamp("2100-01-01"))]
both = len(intent.index.intersection(paid.index))
print("funnel", len(eligible), len(paid), len(intent), both, len(paid) / len(eligible))
r = json.loads((root / "result/analysis.json").read_text())
checks = {}


def check(key, val, reported):
    checks[key] = [float(val), reported, bool(abs(val - reported) < 1e-10 if key == "rule auc" else val == reported)]


for key, val in dict(
    events=len(x),
    users=x[u].nunique(),
    views=len(v),
    buyers=p[u].nunique(),
    purchases=len(p),
    sessions=x.sid.nunique(),
    orders=len(orders),
    repeat_buyers=(orders.groupby(u).size() > 1).sum(),
    revenue=int((p.price * 100).round().sum()) / 100,
    source_purchase_sessions=len(p.dropna(subset=["user_session"]).drop_duplicates([u, "user_session"])),
    missing_purchase_sessions=p.user_session.isna().sum(),
).items():
    check(key, val, r["overview"][key])
for key, val in dict(
    viewed=len(eligible), intent=len(intent), bought_after_intent=both, bought_directly=len(paid) - both
).items():
    check(key, val, r["funnel"][key])
days = x[[u, "day"]].drop_duplicates()
d0 = days.groupby(u).day.min()
for n in [1, 7, 30]:
    cohort = d0[(d0 >= x.day.min() + pd.Timedelta(days=7)) & (d0 <= x.day.max() - pd.Timedelta(days=n))]
    back = days.join(cohort.rename("first"), on=u, how="inner")
    returned = (back.day - back["first"]).dt.days.eq(n).sum()
    print("retention", n, returned, len(cohort))
    row = r["retention"]["curve"][n - 1]
    check(f"D{n} users", len(cohort), row["users"])
    check(f"D{n} rate", returned / len(cohort), row["rate"])
users = pd.read_csv(root / "result/users.csv", dtype={u: str})
check("export ids", len(set(users[u]) ^ set(x[u])), 0)
check("export rows", len(users), x[u].nunique())
check("export orders", users.orders.sum(), len(orders))
check("segment users", sum(s["users"] for s in r["segments"]["rows"]), x[u].nunique())
m = r["model"]
cut = x.day.max() - pd.Timedelta(days=6)
recent = x[(x.day < cut) & (x.day >= cut - pd.Timedelta(days=28))]
active = recent.groupby(u).day.max()
target = active.index.isin(p.loc[p.day >= cut, u])
check("all test buyers", p.loc[p.day >= cut, u].nunique(), m["all_test_buyers"])
check("model users", len(active), m["test_users"])
check("model buyers", target.sum(), m["test_buyers"])
short = recent[recent.day >= cut - pd.Timedelta(days=7)]
c = short[short[b] == "cart"].groupby(k).t.max()
q = short[short[b] == "purchase"].groupby(k).t.max()
waiting = c[c > q.reindex(c.index).fillna(pd.Timestamp("1900-01-01"))].groupby(level=0).size()
rule = waiting.reindex(active.index, fill_value=0) * 1000 - (cut - active).dt.days
check("rule auc", roc_auc_score(target, rule), m["models"][0]["auc"])
print("test", cut, "eligible buyers", target.sum(), "all buyers", p[p.day >= cut][u].nunique())
print("checks", len(checks), [k for k, v in checks.items() if not v[2]])
(root / "checks.json").write_text(json.dumps(checks, indent=2))
assert all(v[2] for v in checks.values())
